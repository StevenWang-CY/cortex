"""When something is offered, and what.

Somebody who is at their Mac is looked after every ten seconds. If something has
happened that is worth saying, and nothing speaks against it at that moment, it goes onto
the card. If something does, it is asked every second whether it still does, and no program
is asked for that. Whoever is away, has paused Cortex or wants no suggestions is not looked
after: then nobody is asked for anything.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import NoReturn, Protocol

from cortex.application.clock import Clock
from cortex.application.pace import look_again, next_look, wait_until
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.intervention_transaction import ActionManifest
from cortex.libs.schemas.leetcode import LeetCodeContext
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.context_engine import Told
from cortex.services.intervention_engine.manifest import build_action_manifest
from cortex.services.noticing import Noticed, Noticing, as_plan, look_at
from cortex.services.noticing.look import PRESENT
from cortex.services.suggesting.breaks import Breaks
from cortex.services.suggesting.card import Card, Suggestion
from cortex.services.suggesting.gate import Gate

logger = logging.getLogger(__name__)

LOOK = 10.0
"""Seconds between two looks at somebody who is there."""
REST = 30.0
"""Seconds until it is asked again whether anybody has come back."""
SOON = 1.0
"""Seconds until it is asked again whether something may be said now."""


class Programs(Protocol):
    async def look(self, goal: str, *, anew: bool = False) -> Told:
        """What the program in front has in front of it. With ``anew`` nothing counts that it
        has said before."""

    def rest(self) -> None:
        """Nobody looks any more. Forget what they said."""


class Writer(Protocol):
    async def better(self, noticed: Noticed, context: TaskContext) -> InterventionPlan | None:
        """A better plan for what was noticed, or ``None``, also after any failure."""


class Drawn(Protocol):
    """What the draw of a study says about something that was noticed."""

    @property
    def speak(self) -> bool: ...
    async def shown(self, suggestion: str) -> None: ...
    async def not_shown(self, why: str) -> None: ...


class Study(Protocol):
    """Decides by chance whether to speak, for those who take part in a study."""

    async def draw(self, noticed: Noticed, context: TaskContext) -> Drawn: ...


class Suggestions:
    """The only one who offers anything.

    ``wanted`` says whether there may be suggestions at all, and ``idle`` for how long
    nobody has touched this Mac, or ``None`` if nobody can be there.
    """

    def __init__(
        self,
        *,
        clock: Clock,
        wanted: Callable[[], bool],
        idle: Callable[[], float | None],
        goal: Callable[[], str],
        programs: Programs,
        attempt: Callable[[TaskContext], LeetCodeContext | None],
        gate: Gate,
        card: Card,
        consent: ConsentPolicy,
        breaks: Breaks,
        writer: Writer | None = None,
        study: Study | None = None,
    ) -> None:
        self._clock = clock
        self._wanted = wanted
        self._idle = idle
        self._goal = goal
        self._programs = programs
        self._attempt = attempt
        self._gate = gate
        self._card = card
        self._consent = consent
        self._breaks = breaks
        self._writer = writer
        self._study = study
        self._noticing = Noticing()
        self._noticed: Noticed | None = None
        self._break_due = False

    # -- time --------------------------------------------------------------

    async def run(self) -> NoReturn:
        clock = asyncio.get_running_loop().time
        while True:
            pause = LOOK
            try:
                pause = await self.look()
            except Exception:
                logger.exception("A look failed")
            again = next_look(pause, clock())
            while self.waits and next_look(SOON, clock()) < again:
                await look_again(SOON)
                try:
                    await self.say()
                except Exception:
                    logger.exception("Something could not be said")
            await wait_until(again)

    @property
    def waits(self) -> bool:
        """There is something to say, and any moment now it may be said."""

        something = self._break_due or self._noticed is not None
        return (
            something and self._wanted() and not self._card.taken and not self._gate.is_for_long
        )

    # -- looking -----------------------------------------------------------

    async def look(self) -> float:
        """Look once, and say what there is to say. Returns after how many seconds it is worth
        looking again."""

        idle = self._idle() if self._wanted() else None
        if idle is None or idle >= PRESENT:
            self._noticed, self._break_due = None, False
            self._programs.rest()
            return REST
        await self._see(idle)
        await self.say()
        return LOOK

    async def _see(self, idle: float, *, anew: bool = False) -> Told:
        """Take in what is in front of them at this moment."""

        goal = self._goal()
        told = await self._programs.look(goal, anew=anew)
        seen = look_at(
            told.context, at=self._now(), idle=idle, goal=goal, attempt=self._attempt(told.context)
        )
        # Both see every look, also while there is something else on the card.
        self._noticed, self._break_due = self._noticing.look(seen), self._breaks.see(seen)
        return told

    # -- saying it ---------------------------------------------------------

    async def say(self) -> None:
        """Say what there is to say, if nothing speaks against it at this moment."""

        if self._card.taken:
            return
        if self._break_due:
            if self._closed(asked_for=True) is None:
                await self._offer_a_break()
        elif self._noticed is not None and self._closed() is None:
            await self._offer()

    async def _offer_a_break(self) -> None:
        worked = self._breaks.worked
        if await self._card.offer_break(worked, lambda: self._ask("break", True)) is None:
            self._breaks.offered()
        self._break_due = False

    async def _offer(self) -> None:
        # It may have waited, and a browser is not asked at every look. Nobody is told what
        # is no longer so.
        idle = self._idle()
        told = await self._see(idle, anew=True) if idle is not None else None
        noticed, self._noticed = self._noticed, None
        if told is None or noticed is None:
            return
        drawn = await self._study.draw(noticed, told.context) if self._study else None
        if drawn is not None and not drawn.speak:
            # It counts as said, so that the next one is as far away as after the others.
            await self._gate.speak(noticed.rule)
            self._noticing.shown(noticed, self._now())
            return
        plan, manifest = await self._write(noticed, told.context)
        why = "there is nothing to press" if not manifest.action_count else None
        if why is None:
            suggestion = Suggestion(noticed.rule, manifest, plan, told.named_by)
            why = await self._card.offer(suggestion, lambda: self._ask(noticed.rule))
        if why is None:
            self._noticing.shown(noticed, self._now())
            if drawn is not None:
                await drawn.shown(manifest.intervention_id)
        else:
            logger.info("Nothing was said about %s: %s", noticed.rule, why)
            if drawn is not None:
                await drawn.not_shown(why)

    async def _write(
        self, noticed: Noticed, context: TaskContext
    ) -> tuple[InterventionPlan, ActionManifest]:
        """The better plan if there is one with something to press, else that of the rule.

        The reasons are always those of the rule. They are what it went by, and nobody
        can write that better.
        """

        rule = as_plan(noticed)
        better = await self._writer.better(noticed, context) if self._writer else None
        if better is not None:
            better.causal_explanation = rule.causal_explanation
            manifest = self._what_can_be_done(better)
            if manifest.action_count:
                return better, manifest
        return rule, self._what_can_be_done(rule)

    async def _ask(self, kind: str, asked_for: bool = False) -> str | None:
        """The last question. Writing may have taken a while, and a pause that was pressed
        meanwhile holds."""

        if not self._wanted():
            return "no suggestions are wanted"
        return await self._gate.speak(kind, asked_for=asked_for)

    def _closed(self, *, asked_for: bool = False) -> str | None:
        if not self._wanted():
            return "no suggestions are wanted"
        return self._gate.closed(asked_for=asked_for)

    def _what_can_be_done(self, plan: InterventionPlan) -> ActionManifest:
        return build_action_manifest(plan, consent_policy=self._consent, clock=self._clock)

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["LOOK", "REST", "Suggestions"]
