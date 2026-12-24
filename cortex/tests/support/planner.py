"""Whoever would send a request to Claude, played. Nothing goes anywhere."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Self

from cortex.libs.schemas.intervention import InterventionPlan
from cortex.services.llm_engine.client import READY, PlannerError
from cortex.services.llm_engine.facts import Outbound

Answer = Callable[[Outbound], InterventionPlan]


class PlayedPlanner:
    """It writes what a test tells it to, or raises that, as soon as it ``may_answer``. Without an
    ``answer`` it may not. To whoever makes a planner it says that this is one."""

    def __init__(self, answer: Answer | Exception | None = None, *, state: str = READY) -> None:
        self.answer = answer
        self.state = state
        self.may_answer = asyncio.Event()
        if answer is not None:
            self.may_answer.set()
        self.says_about_the_key = ""
        self.sent: list[Outbound] = []
        self.left_alone = self.broken_off = self.closed = 0
        self.heard: Callable[[str], object] = lambda came: None

    def __call__(self, *_: object, heard: Callable[[str], object], **__: object) -> Self:
        self.heard = heard
        return self

    def reload_credentials(self) -> bool:
        return self.state == READY

    async def ask_about_the_key(self) -> str:
        return self.says_about_the_key

    async def write_plan(
        self, outbound: Outbound, *, within: float, unless: Callable[[], str] | None = None
    ) -> InterventionPlan:
        self.sent.append(outbound)
        try:
            async with asyncio.timeout(within):
                await self.may_answer.wait()
        except TimeoutError:
            raise PlannerError("out_of_time", went=True) from None
        except asyncio.CancelledError:
            self.left_alone += 1
            raise
        if isinstance(self.answer, Exception):
            raise self.answer
        assert self.answer is not None
        return self.answer(outbound)

    def break_off(self) -> None:
        self.broken_off += 1

    async def close(self) -> None:
        self.closed += 1


__all__ = ["PlayedPlanner"]
