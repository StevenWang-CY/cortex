"""The only two ways in which a request gets out.

*   **Shown first.** Somebody sees it, word for word, and it goes once if they say so. The words
    are kept here until they are confirmed, thrown away or too old, and exactly these go.
*   **Without being read,** if somebody has said "Go ahead" to such a one
    (:mod:`~cortex.services.llm_engine.standing`). Then Cortex is more careful than they would be.
    Nothing goes if anything in it looked like a secret, however well that was taken out, while the
    screen is seen by others, or while Cortex is paused. That is asked again right before it leaves.

What may be in it is decided in :mod:`~cortex.services.llm_engine.cleaning`, for both.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final, Protocol

from cortex.application.clock import SYSTEM_CLOCK, BoundedDeadline, Clock
from cortex.libs.config.settings import TERMS, LLMConfig
from cortex.libs.llm.providers import route
from cortex.libs.llm.wire import KeyAnswer
from cortex.libs.ports.spending import MICROS
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import (
    CONTEXT_SEND_CONFIRMATION,
    ContextPreviewRequest,
    ContextPreviewResponse,
    ProviderRetentionDisclosure,
)
from cortex.services.llm_engine.cleaning import clean
from cortex.services.llm_engine.client import (
    AFTER_SEND,
    FOR_A_CARD,
    TRANSPORT_DISABLED,
    TRANSPORT_READY,
    PlannerError,
)
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.llm_engine.request import costs_at_most
from cortex.services.llm_engine.standing import Ahead

logger = logging.getLogger(__name__)

_LONGEST: Final = 24_000
"""Letters. More than that nobody reads before they send it."""
_AT_ONCE: Final = 16
"""So many requests can wait to be confirmed. The oldest is forgotten for a newer one."""


class ExternalContextDisabledError(PlannerError):
    """Nothing can be sent now. ``reason`` is one of the ``TRANSPORT_`` states."""


class PreviewAuthorizationError(PlannerError):
    """Nobody has said yes to these words: they were not shown, are too old or were not confirmed,
    and nobody has said that such words may go without that."""


class ExternalPlanner(Protocol):
    """Whoever sends a request, and makes a plan of the answer."""

    @property
    def model(self) -> str: ...

    @property
    def state(self) -> str: ...

    @property
    def key_answer(self) -> KeyAnswer | None: ...

    def forget_key_answer(self) -> None: ...

    async def write_plan(
        self, outbound: Outbound, *, within: float, unless: Callable[[], str] | None = None
    ) -> InterventionPlan:
        """``unless`` belongs to words that nobody has read. Right before they leave it is asked
        why they must not."""

    async def does_the_key_work(self) -> KeyAnswer: ...

    def reload_credentials(self) -> bool: ...

    def break_off(self) -> None:
        """Whatever of that is on its way."""

    async def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class _Shown:
    deadline: BoundedDeadline
    outbound: Outbound = field(repr=False)


class PrivacyAwarePlanner:
    """Lets a request out after somebody has read it, or has said "Go ahead" to such a one.

    ``inner`` sends it. There is none as long as nobody has agreed to the terms that hold now.
    Without ``ahead`` nobody can have said that.
    """

    def __init__(
        self, config: LLMConfig, inner: ExternalPlanner | None, *, clock: Clock | None = None,
        ahead: Ahead | None = None,
    ) -> None:  # fmt: skip
        self._config = config
        self._inner = inner if config.privacy.external_transport_enabled else None
        self._clock = clock or SYSTEM_CLOCK
        self._ahead = ahead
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
        return sum(not shown.deadline.expired(self._clock) for shown in self._pending.values())

    # -- asking --------------------------------------------------------------

    async def write_plan(
        self, facts: Facts, context: TaskContext, *, within: float = FOR_A_CARD
    ) -> InterventionPlan:
        """Ask without showing it first, if somebody has said "Go ahead" and it is one of those.

        To switch Claude on is no such permission: it allows Claude to be asked, and no more. And
        whoever asks here is not the person. So nobody looks for a key either, because macOS may
        ask them for a password then.
        """

        inner = self._inner
        if inner is None:
            raise ExternalContextDisabledError(TRANSPORT_DISABLED)
        ahead, config = self._ahead, self._config
        standing = ahead.standing() if ahead is not None else None
        if ahead is None or standing is None:
            raise PreviewAuthorizationError("context_preview_required")
        if why := ahead.why_not(standing, config):
            raise PreviewAuthorizationError(why)
        if inner.state != TRANSPORT_READY:
            raise ExternalContextDisabledError(inner.state)
        cleaned = clean(context, standing.kinds, facts=facts)
        if cleaned.redaction_count:
            raise PreviewAuthorizationError("held_a_secret")
        if len(cleaned.outbound.words) > _LONGEST:
            raise PreviewAuthorizationError("too_long")
        return await inner.write_plan(
            cleaned.outbound, within=within, unless=lambda: ahead.why_not(standing, config)
        )

    def break_off(self) -> None:
        """What nobody has read is not to go any more, also if it is on its way."""

        if self._inner is not None:
            self._inner.break_off()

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
        if len(words) > _LONGEST:
            raise ValueError("redacted outbound prompt exceeds the hard privacy bound")
        name, lasts = f"ctx_{secrets.token_urlsafe(32)}", self._config.privacy.preview_ttl_seconds
        deadline, way = BoundedDeadline.after(self._clock, lasts * 1000), route(self._config)
        while len(self._pending) >= _AT_ONCE:
            self._pending.popitem(last=False)
        self._pending[name] = _Shown(deadline, cleaned.outbound)
        # What can no longer be sent is not kept either.
        asyncio.get_running_loop().call_later(lasts, self._pending.pop, name, None)
        return ContextPreviewResponse.from_clock(
            self._clock,
            preview_id=name,
            request_digest=_digest(TERMS, way.receiver, way.model_there, words),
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
            outbound_utf8_bytes=len(words.encode()),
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

    @property
    def key_answer(self) -> KeyAnswer | None:
        """What the provider has said to it last, asked about it or about something else."""

        return None if self._inner is None else self._inner.key_answer

    def forget_key_answer(self) -> None:
        """What was said to the key before this one says nothing about this one."""

        if self._inner is not None:
            self._inner.forget_key_answer()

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
        verified_on=way.provider.read_on,
    )


def _digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


__all__ = [
    "ExternalContextDisabledError", "ExternalPlanner", "PreviewAuthorizationError",
    "PrivacyAwarePlanner", "provider_retention_disclosure",
]  # fmt: skip
