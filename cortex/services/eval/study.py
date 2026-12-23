"""The randomised study, for researchers who switch it on.

A decision point is something that was noticed and that nothing spoke against saying.
Chance decides whether it is said. Either way the same is looked at when the window
after it closes: how many errors are left, and what the journal says became of the
suggestion if there was one. In ordinary use there is no study, and whatever is noticed
is said.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import NoReturn
from uuid import UUID, uuid4

from countermand.coordinator import State

from cortex.application.clock import Clock, utc_datetime
from cortex.application.pace import next_look, wait_until
from cortex.libs.config.settings import EvalConfig
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention_transaction import InterventionTransaction
from cortex.libs.schemas.policy import (
    REWARD_VERSION,
    PolicyContextSnapshot,
    PolicyDeliveryRecord,
    policy_payload_sha256,
)
from cortex.services.eval.helpfulness import what_became_of
from cortex.services.eval.policy_repository import PolicyRepository
from cortex.services.eval.research_policy import (
    RESEARCH_POLICY_NAME,
    RESEARCH_POLICY_VERSION,
    ResearchPolicySettings,
    ResearchRandomizedPolicy,
)
from cortex.services.noticing import Noticed

logger = logging.getLogger(__name__)

Journal = Callable[[str], Awaitable[InterventionTransaction | None]]
Context = Callable[[], Awaitable[TaskContext | None]]

LOOK = 60.0
"""Seconds. A timer stands still while the Mac sleeps, so nobody waits for one for long."""


class RandomisedStudy:
    """Draws, writes the draw down, and comes back when its window closes."""

    def __init__(
        self,
        repository: PolicyRepository,
        settings: ResearchPolicySettings,
        *,
        clock: Clock,
        window_seconds: int,
        journal: Journal,
        context: Context,
        session: Callable[[], str],
    ) -> None:
        self._repository = repository
        self._clock = clock
        self._window_seconds = window_seconds
        self._journal = journal
        self._context = context
        self._session = session
        self._policy = ResearchRandomizedPolicy(settings, clock=clock)
        self._one_at_a_time = asyncio.Lock()
        self._news = asyncio.Event()

    async def start(self) -> None:
        """Go on where this epoch had stopped. Another epoch begins anew."""

        await self._repository.assert_integrity()
        policy = self._policy
        kept = await self._repository.load_policy_state(policy.policy_name, policy.policy_version)
        if kept is not None and policy.belongs(kept):
            self._policy = ResearchRandomizedPolicy(
                policy.settings, clock=self._clock, state=kept
            )

    async def draw(self, noticed: Noticed, context: TaskContext) -> Drawn:
        """Nothing may be said on a decision that is not written down."""

        async with self._one_at_a_time:
            decision, state = self._policy.draw(
                uuid4(), session=self._session(), context=self._snapshot(noticed, context)
            )
            await self._repository.record_decision(
                decision, reward_window_seconds=self._window_seconds, policy_state=state
            )
        self._news.set()
        drawn = Drawn(
            decision.decision_id, decision.selected_arm == "suggest_only", self._repository, self._clock
        )
        if not drawn.speak:
            await drawn.mark("not_applicable", "selected_no_action")
        return drawn

    async def run(self) -> NoReturn:
        """Come back when a window closes. While none is open, nobody has to look."""

        clock = asyncio.get_running_loop().time
        while True:
            self._news.clear()
            closes: int | None = None
            try:
                await self.finish_what_is_due()
                closes = await self._repository.next_close()
            except Exception:
                logger.exception("What came of a draw could not be written down")
            if closes is None:
                await self._news.wait()
                continue
            left = max(0, closes - self._clock.unix_ms()) / 1000
            await wait_until(min(next_look(LOOK, clock()), clock() + left + 0.01), self._news)

    async def finish_what_is_due(self) -> None:
        for name in await self._repository.due_decision_ids():
            await self._repository.finalize(name, final_snapshot=await self._afterwards(name))

    async def _afterwards(self, name: UUID) -> dict[str, object] | None:
        """What is left when the window closes, or ``None`` if nobody is there to say."""

        context = await self._context()
        if context is None:
            return None
        suggestion = await self._repository.shown_as(name)
        transaction = await self._journal(suggestion) if suggestion else None
        return {
            "boot_id": str(self._clock.boot_id),
            "error_count": context.total_errors,
            "outcome": _so_far(transaction) if transaction else None,
        }

    def _snapshot(self, noticed: Noticed, context: TaskContext) -> PolicyContextSnapshot:
        return PolicyContextSnapshot(
            rule=noticed.rule,
            tab_count=context.browser_context.tab_count if context.browser_context else 0,
            error_count=context.total_errors,
            hour_utc=utc_datetime(self._clock).hour,
        )


@dataclass(frozen=True, slots=True)
class Drawn:
    """One draw, and where to say what was done with it."""

    decision: UUID
    speak: bool
    repository: PolicyRepository
    clock: Clock

    async def shown(self, suggestion: str) -> None:
        await self.mark("delivered", "shown", suggestion)

    async def not_shown(self, why: str) -> None:
        await self.mark("not_delivered", why)

    async def mark(self, status: str, reason: str, suggestion: str | None = None) -> None:
        await self.repository.mark_delivery(
            PolicyDeliveryRecord.model_validate(
                {
                    "decision_id": self.decision,
                    "status": status,
                    "delivered_at_unix_ms": self.clock.unix_ms() if suggestion else None,
                    "intervention_id": suggestion,
                    "reason": reason[:160],
                }
            )
        )


def _so_far(transaction: InterventionTransaction) -> str | None:
    """What became of it until now. What was done can still be undone, and counts."""

    if transaction.stage is State.APPLIED:
        return "done"
    return what_became_of(transaction)


def build_study(
    config: EvalConfig,
    repository: PolicyRepository,
    *,
    clock: Clock,
    journal: Journal,
    context: Context,
    session: Callable[[], str],
) -> RandomisedStudy | None:
    """The study the settings describe, or ``None`` in ordinary use."""

    if config.policy != "research_randomized":
        return None
    research, window = config.research, config.outcome.reward_window_seconds
    specification = research.mrt_specification(
        policy_name=RESEARCH_POLICY_NAME,
        policy_version=RESEARCH_POLICY_VERSION,
        reward_version=REWARD_VERSION,
        proximal_window_seconds=window,
    )
    settings = ResearchPolicySettings(
        study_id=research.study_id,
        study_epoch=research.study_epoch,
        consent_version=research.consent_version,
        seed_hex=research.seed_hex,
        specification_sha256=policy_payload_sha256(specification.model_dump(mode="json")),
    )
    return RandomisedStudy(
        repository,
        settings,
        clock=clock,
        window_seconds=window,
        journal=journal,
        context=context,
        session=session,
    )


__all__ = ["Drawn", "RandomisedStudy", "build_study"]
