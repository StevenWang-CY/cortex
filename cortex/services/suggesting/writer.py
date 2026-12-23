"""Claude's words for something that was noticed, if they come with something to do.

Claude does not decide when to speak, and nobody waits for it for long. Whatever it
does not answer, or answers in a form that cannot be used, the rule says itself.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Protocol

from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.services.intervention_engine.planner import OpenTab, prepare_plan
from cortex.services.llm_engine.client import FOR_A_CARD
from cortex.services.llm_engine.facts import Facts
from cortex.services.noticing import Noticed

logger = logging.getLogger(__name__)

PATIENCE = FOR_A_CARD


class Planner(Protocol):
    async def write_plan(self, facts: Facts, context: TaskContext) -> InterventionPlan:
        """Raises if there is none, for whatever reason."""


class ClaudeWriter:
    """Asks for a better plan. ``planner`` is asked for anew each time, because it is
    another one after a change in the settings."""

    def __init__(self, planner: Callable[[], Planner], *, patience: float = PATIENCE) -> None:
        self._planner = planner
        self._patience = patience

    async def better(self, noticed: Noticed, context: TaskContext) -> InterventionPlan | None:
        facts = Facts(noticed.headline, noticed.summary, noticed.reasons)
        try:
            async with asyncio.timeout(self._patience):
                plan = await self._planner().write_plan(facts, context)
        except Exception as error:
            logger.info("The rule speaks for itself: %s", error or type(error).__name__)
            return None
        # Claude names a tab by its place in the list it was given. Only the browser can
        # say which one that is.
        tabs = context.browser_context.all_tabs if context.browser_context else []
        checked, _ = prepare_plan(
            plan, tabs=[OpenTab(tab.tab_id, tab.page, tab.title, tab.url) for tab in tabs]
        )
        if not checked.is_valid:
            logger.info("What Claude wrote cannot be shown: %s", "; ".join(checked.errors))
            return None
        plan.metadata = {"source": "claude", "rule": noticed.rule}
        return plan
