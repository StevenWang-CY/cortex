"""Claude's words for something that was noticed, if they come with something to do.

Claude does not decide when to speak, and nobody waits for it for long. Whatever it
does not answer, or answers in a form that cannot be used, the rule says itself.

One suggestion is one request. While Claude writes, somebody may begin to type again, so that
the card has to wait. What came back waits with it, and Claude is not asked a second time. Nor is
it by somebody who wants to know the same before the answer is there: they wait for it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from cortex.application.clock import Clock
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.services.intervention_engine.planner import OpenTab, prepare_plan
from cortex.services.llm_engine.client import FOR_A_CARD, PlannerError
from cortex.services.llm_engine.facts import Facts
from cortex.services.noticing import Noticed

logger = logging.getLogger(__name__)

PATIENCE = FOR_A_CARD
FRESH = 10 * 60
"""Seconds in which an answer is still about what somebody has in front of them. After that the
rule says itself what it has noticed."""
AGAIN = 4 * 60 * 60
"""Seconds until Claude is asked about the same thing once more."""


class Planner(Protocol):
    async def write_plan(self, facts: Facts, context: TaskContext) -> InterventionPlan:
        """Raises if there is none, for whatever reason."""


@dataclass(frozen=True, slots=True)
class _Asked:
    at: float
    plan: InterventionPlan | None
    """``None`` if nothing came of it that can be shown."""


class ClaudeWriter:
    """Asks for a better plan. ``planner`` is asked for anew each time, because it is
    another one after a change in the settings."""

    def __init__(
        self, planner: Callable[[], Planner], clock: Clock, *, patience: float = PATIENCE
    ) -> None:
        self._planner = planner
        self._clock = clock
        self._patience = patience
        self._asked: dict[tuple[str, str], _Asked] = {}
        self._turn = asyncio.Lock()

    async def better(self, noticed: Noticed, context: TaskContext) -> InterventionPlan | None:
        async with self._turn:
            return await self._better(noticed, context)

    async def _better(self, noticed: Noticed, context: TaskContext) -> InterventionPlan | None:
        now = self._clock.continuous_ns() / 1e9
        self._asked = {what: asked for what, asked in self._asked.items() if now - asked.at < AGAIN}
        what = noticed.rule, noticed.about
        if (known := self._asked.get(what)) is not None:
            fits = known.plan is not None and now - known.at < FRESH and _is_there(known.plan, context)
            return _anew(known.plan) if known.plan is not None and fits else None
        facts = Facts(noticed.headline, noticed.summary, noticed.reasons, noticed.rule)
        plan: InterventionPlan | None = None
        try:
            async with asyncio.timeout(self._patience):
                plan = await self._planner().write_plan(facts, context)
        except Exception as error:
            logger.info("The rule speaks for itself: %s", error or type(error).__name__)
            if isinstance(error, PlannerError) and not error.went:
                return None
        plan = plan and as_shown(plan, context, noticed.rule)
        self._asked[what] = _Asked(now, plan)
        return plan and _anew(plan)

    def has_asked(self, rule: str, about: str) -> bool:
        """Claude knows already, and has written nothing better than what is on the card."""

        return (rule, about) in self._asked

    def forget(self) -> None:
        """What was asked, and what came back."""

        self._asked.clear()


def as_shown(plan: InterventionPlan, context: TaskContext, rule: str) -> InterventionPlan | None:
    """What Claude wrote, as a card can show it. ``context`` is what it was told of.

    It names a tab by its place in the list it was given. Only the browser can say which one that
    is.
    """

    tabs = context.browser_context.all_tabs if context.browser_context else []
    checked, _ = prepare_plan(
        plan, tabs=[OpenTab(tab.tab_id, tab.page, tab.title, tab.url) for tab in tabs]
    )
    if not checked.is_valid:
        logger.info("What Claude wrote cannot be shown: %s", "; ".join(checked.errors))
        return None
    plan.metadata = {"source": "claude", "rule": rule}
    return plan


def _is_there(plan: InterventionPlan, context: TaskContext) -> bool:
    """Whether the tab it goes to, if it goes to one, is still open."""

    tabs = context.browser_context.all_tabs if context.browser_context else []
    wanted = {step.metadata.get("page") for step in plan.suggested_actions} - {None}
    return wanted <= {tab.page for tab in tabs}


def _anew(plan: InterventionPlan) -> InterventionPlan:
    """The same as a suggestion of its own. What was written down of the last one is over."""

    return InterventionPlan.model_validate(plan.model_dump(exclude={"intervention_id"}))


__all__ = ["AGAIN", "FRESH", "ClaudeWriter", "as_shown"]
