"""Shows a request to the person before it goes, and lets it go once if they say so.

What may be in it is decided in :mod:`~cortex.services.llm_engine.cleaning`. The words that are
shown are kept here until they are confirmed, thrown away or too old, and exactly these go.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Final, Protocol

from cortex.application.clock import SYSTEM_CLOCK, BoundedDeadline, Clock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import route
from cortex.libs.llm.wire import KeyAnswer
from cortex.libs.ports.spending import MICROS
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import (
    CONTEXT_DISCLOSURE_REVISION,
    CONTEXT_SEND_CONFIRMATION,
    ContextPreviewRequest,
    ContextPreviewResponse,
    ContextPrivacyStatusResponse,
    ProviderRetentionDisclosure,
)
from cortex.services.llm_engine.catalogue import CONTEXT_FIELD_CATALOG, ContextFieldPolicy
from cortex.services.llm_engine.cleaning import clean
from cortex.services.llm_engine.client import (
    AFTER_SEND,
    FOR_A_CARD,
    TRANSPORT_CREDENTIALS_MISSING,
    TRANSPORT_DISABLED,
    TRANSPORT_READY,
    PlannerError,
)
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.llm_engine.request import costs_at_most

logger = logging.getLogger(__name__)

_LONGEST: Final = 24_000
"""Letters. More than that nobody reads before they send it."""
_LARGEST: Final = 4 * _LONGEST
"""Bytes."""
_AT_ONCE: Final = 16
"""So many requests can wait to be confirmed. The oldest is forgotten for a newer one."""


class ExternalContextDisabledError(PlannerError):
    """Nothing can be sent now. ``reason`` is one of the ``TRANSPORT_`` states."""


class PreviewAuthorizationError(PlannerError):
    """What somebody wants to send is not there, is too old, or was not confirmed."""


class ExternalPlanner(Protocol):
    """Whoever sends a request, and makes a plan of the answer."""

    @property
    def model(self) -> str: ...

    @property
    def state(self) -> str: ...

    async def write_plan(self, outbound: Outbound, *, within: float) -> InterventionPlan: ...

    async def does_the_key_work(self) -> KeyAnswer: ...

    def reload_credentials(self) -> bool: ...

    async def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class _Shown:
    deadline: BoundedDeadline
    outbound: Outbound = field(repr=False)


class PrivacyAwarePlanner:
    """Lets a request out only after somebody has read it and said yes.

    ``inner`` sends it. There is none as long as nobody has agreed to the terms that hold now.
    """

    def __init__(
        self, config: LLMConfig, inner: ExternalPlanner | None, *, clock: Clock | None = None
    ) -> None:
        self._config = config
        self._inner = inner if config.privacy.external_transport_enabled else None
        self._clock = clock or SYSTEM_CLOCK
        self._pending: OrderedDict[str, _Shown] = OrderedDict()
        self._last: OrderedDict[str, str] = OrderedDict()
        """What was shown last, by what it was about. Only a hash of the words."""

    @property
    def config(self) -> LLMConfig:
        return self._config

    @property
    def transport_state(self) -> str:
        """``ready``, or in a word why nothing can be sent. It is as old as the last look for a
        key. :meth:`look_again` looks for one now."""

        return TRANSPORT_DISABLED if self._inner is None else self._inner.state

    async def look_again(self) -> str:
        """The state, after another look if there was no key and no sign-in the last time."""

        if self._inner is not None and self._inner.state != TRANSPORT_READY:
            await asyncio.to_thread(self._inner.reload_credentials)
        return self.transport_state

    @property
    def pending_preview_count(self) -> int:
        self._forget_old_ones()
        return len(self._pending)

    def privacy_status(self) -> ContextPrivacyStatusResponse:
        return ContextPrivacyStatusResponse.from_clock(
            self._clock,
            planner_mode=self._config.privacy.planner_mode,
            network_allowed_by_configuration=self.transport_state == TRANSPORT_READY,
            pending_previews=self.pending_preview_count,
            provider=self._config.provider,
            retention=provider_retention_disclosure(self._config),
            transport_state=self.transport_state,
        )

    # -- asking --------------------------------------------------------------

    async def write_plan(
        self, facts: Facts, context: TaskContext, *, within: float = FOR_A_CARD
    ) -> InterventionPlan:
        """Refuses, because nobody has read what would be sent.

        Switching Claude on allows it to be asked, and no more. It is no permission to
        send whatever will be on the screen later (ADR 0004). Whoever asks here is not
        the person, so the rule has to speak for itself.
        """

        await self._require_transport()
        raise PreviewAuthorizationError("context_preview_required")

    async def preview_external_request(
        self, request: ContextPreviewRequest, *, facts: Facts | None = None, about: str = ""
    ) -> ContextPreviewResponse:
        """Prepare a request and show it. Nothing is sent.

        ``about`` names what it is about, such as a suggestion. Whoever has seen a request about
        the same before is told whether these are the same words.
        """

        inner = await self._require_transport()
        cleaned = clean(
            request.task_context, request.selection, facts=facts, note=request.extra_context
        )
        words = cleaned.outbound.words
        size = len(words.encode("utf-8"))
        if len(words) > _LONGEST or size > _LARGEST:
            raise ValueError("redacted outbound prompt exceeds the hard privacy bound")
        name = f"ctx_{secrets.token_urlsafe(32)}"
        deadline = BoundedDeadline.after(
            self._clock, self._config.privacy.preview_ttl_seconds * 1000
        )
        way = route(self._config)
        self._forget_old_ones()
        while len(self._pending) >= _AT_ONCE:
            self._pending.popitem(last=False)
        self._pending[name] = _Shown(deadline, cleaned.outbound)
        return ContextPreviewResponse.from_clock(
            self._clock,
            preview_id=name,
            request_digest=_digest(
                CONTEXT_DISCLOSURE_REVISION, way.receiver, way.model_there, words
            ),
            expires_at_unix_ms=deadline.expires_at_unix_ms,
            provider=self._config.provider,
            model=inner.model,
            retention=provider_retention_disclosure(self._config),
            selection=request.selection,
            outbound_context=cleaned.outbound.context,
            outbound_user_prompt=words,
            field_disclosures=list(cleaned.disclosures),
            redaction_count=cleaned.redaction_count,
            omitted_field_count=sum(one.disposition == "omitted" for one in cleaned.disclosures),
            outbound_utf8_bytes=size,
            same_words_as_before=self._are_the_last(about, words),
            costs_at_most_usd=costs_at_most(self._config, words) / MICROS,
        )

    async def confirm_external_request(
        self, preview_id: str, confirmation: str
    ) -> InterventionPlan:
        """Send exactly what was shown, once.

        The name is used up by every attempt, also by one with a wrong phrase. Otherwise
        whoever has got hold of it could go on trying.
        """

        inner = await self._require_transport()
        shown = self._pending.pop(preview_id, None)
        if shown is None:
            raise PreviewAuthorizationError("context_preview_missing_or_replayed")
        if confirmation != CONTEXT_SEND_CONFIRMATION:
            raise PreviewAuthorizationError("context_preview_confirmation_invalid")
        if shown.deadline.expired(self._clock):
            raise PreviewAuthorizationError("context_preview_expired")
        return await inner.write_plan(shown.outbound, within=AFTER_SEND)

    async def cancel_preview(self, preview_id: str) -> bool:
        """Forget it. Returns whether it was still there; of the two, sending and
        cancelling, only one can find it."""

        return self._pending.pop(preview_id, None) is not None

    def clear_previews(self) -> None:
        """Nothing that was shown can be sent any more, and nobody remembers what it was."""

        self._pending.clear()
        self._last.clear()

    # -- the key -------------------------------------------------------------

    def reload_credentials(self) -> bool:
        """Use the key that was saved a moment ago. Returns whether Claude can be asked."""

        return self._inner is not None and self._inner.reload_credentials()

    async def does_the_key_work(self) -> KeyAnswer:
        """Ask the provider once. Nothing of the person's goes along."""

        return "unknown" if self._inner is None else await self._inner.does_the_key_work()

    async def close(self) -> None:
        """Nobody asks this one any more. What is on its way is broken off."""

        self.clear_previews()
        if self._inner is not None:
            await self._inner.close()

    # -- between them ----------------------------------------------------------

    async def _require_transport(self) -> ExternalPlanner:
        state = await self.look_again()
        if self._inner is None or state != TRANSPORT_READY:
            raise ExternalContextDisabledError(state)
        return self._inner

    def _forget_old_ones(self) -> None:
        for name in [n for n, kept in self._pending.items() if kept.deadline.expired(self._clock)]:
            del self._pending[name]

    def _are_the_last(self, about: str, words: str) -> bool:
        now = _digest(words)
        before = self._last.pop(about, None)
        self._last[about] = now
        while len(self._last) > _AT_ONCE:
            self._last.popitem(last=False)
        return now == before


def provider_retention_disclosure(config: LLMConfig) -> ProviderRetentionDisclosure:
    """Who would get a request, and how long they keep it, as far as they say so themselves.

    What the person has agreed with them nobody can see from here, so it is never taken for
    granted, also if a setting says something about it.
    """

    way = route(config)
    says = way.provider.keeps
    if config.privacy.provider_retention_mode == "zero_data_retention_contract":
        says += " Your settings say that nothing is kept by agreement. Cortex can’t check that."
    return ProviderRetentionDisclosure(
        provider=config.provider,
        destination=way.receiver,
        configured_mode=config.privacy.provider_retention_mode,
        summary=says,
        documentation_url=way.provider.rules,
        verified_on="2026-12-24",
        account_contract_must_be_verified=True,
        zero_retention_asserted_by_cortex=False,
    )


def _digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


__all__ = [
    "CONTEXT_FIELD_CATALOG", "TRANSPORT_CREDENTIALS_MISSING", "TRANSPORT_DISABLED",
    "TRANSPORT_READY", "ContextFieldPolicy", "ExternalContextDisabledError", "ExternalPlanner",
    "PreviewAuthorizationError", "PrivacyAwarePlanner", "provider_retention_disclosure",
]  # fmt: skip
