"""Claude's words for something that was noticed, if they come with something to do.

Claude does not decide when to speak, and nobody waits for it for long. Whatever it
does not answer, or answers in a form that cannot be used, the rule says itself. And
where the rule knows the exact place somebody was at, nobody is asked at all.

One suggestion is one request. While Claude writes, somebody may begin to type again, so that
the card has to wait. What came back waits with it, and Claude is not asked a second time. Nor is
it by somebody who wants to know the same before the answer is there: they wait for it.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol

from cortex.application.clock import Clock
from cortex.libs.schemas.context import EditorContext, TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.services.llm_engine.client import CLAUDE_IS_OFF, PlannerError
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.llm_engine.plan_draft import what_it_does
from cortex.services.noticing import Noticed

logger = logging.getLogger(__name__)

FRESH = 10 * 60
"""Seconds in which an answer is still about what somebody has in front of them. After that the
rule says itself what it has noticed."""
AGAIN = 4 * 60 * 60
"""Seconds until Claude is asked about the same thing once more."""


class Claude(Protocol):
    def prepare(self, facts: Facts, editor: EditorContext | None) -> Outbound: ...
    async def send_unread(self, outbound: Outbound) -> InterventionPlan:
        """Raises if there is no plan, for whatever reason."""


@dataclass(frozen=True, slots=True)
class Written:
    """What came of it. That took a while, and something else may be so by now."""

    request: str = ""
    """Its name in the list of what went. Empty if nothing did."""
    plan: InterventionPlan | None = None
    """``None`` if there is nothing better than what the rule says."""


class ClaudeWriter:
    def __init__(self, claude: Claude, clock: Clock) -> None:
        self._claude = claude
        self._clock = clock
        self._asked: dict[tuple[str, str], tuple[float, Written]] = {}
        """When, and what came of it."""
        self._turn = asyncio.Lock()

    async def better(self, noticed: Noticed, context: TaskContext) -> Written | None:
        """``None`` if nobody is to be asked."""

        facts = facts_of(noticed)
        if facts is None:
            return None
        async with self._turn:
            return await self._better(noticed, facts, context)

    async def _better(self, noticed: Noticed, facts: Facts, context: TaskContext) -> Written | None:
        now, what = self._clock.continuous_ns() / 1e9, (noticed.rule, noticed.about)
        self._asked = {name: kept for name, kept in self._asked.items() if now - kept[0] < AGAIN}
        if (known := self._asked.get(what)) is not None:
            asked, written = known
            plan = written.plan if now - asked < FRESH else None
            return Written(written.request, plan and _anew(plan))
        request, plan = self._claude.prepare(facts, context.editor_context), None
        try:
            plan = signed(await self._claude.send_unread(request), facts)
        except Exception as error:
            logger.info("The rule speaks for itself: %s", error or type(error).__name__)
            if isinstance(error, PlannerError) and not error.went:
                return None if error.reason in (CLAUDE_IS_OFF, "not_allowed") else Written()
        written = Written(request.name, plan)
        self._asked[what] = now, written
        return Written(request.name, plan and _anew(plan))

    def forget(self) -> None:
        """What was asked, and what came back."""

        self._asked.clear()


def facts_of(noticed: Noticed) -> Facts | None:
    """What Claude could be asked about it, if there is anything."""

    question = noticed.question
    if question is None:
        return None
    does = what_it_does(noticed.step)
    return Facts(
        noticed.headline, question.text, f"{does[0].lower()}{does[1:]}", noticed.rule, noticed.reasons,
        question.file, question.line,
    )  # fmt: skip


def signed(plan: InterventionPlan, facts: Facts) -> InterventionPlan:
    """As a card shows it: with who wrote it, and with the reasons for which Cortex speaks. Those are
    what the rule went by, and nobody can write that better."""

    return plan.model_copy(update={
        "causal_explanation": " ".join(facts.reasons),
        "metadata": {"source": "claude", "rule": facts.rule},
    })  # fmt: skip


def _anew(plan: InterventionPlan) -> InterventionPlan:
    """The same as a suggestion of its own. What was written down of the last one is over."""

    return InterventionPlan.model_validate(plan.model_dump(exclude={"intervention_id"}))


__all__ = ["AGAIN", "FRESH", "ClaudeWriter", "Written", "facts_of", "signed"]
