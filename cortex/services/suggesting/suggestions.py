"""When something is offered, and what.

Somebody who is at their Mac is looked after every ten seconds. What has happened that is worth
saying waits for a good moment: it goes onto the card once nothing speaks against it and they
are not in the middle of something. Whether that is so is asked every second, and no program is
asked for it. What is no longer so by then is not said.

The looks also tell what somebody is with and what is hard going for them. So they go on while
no suggestions are wanted, as long as that is. Whoever is away or has paused Cortex is not looked
after, and nobody is asked for anything.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, replace
from typing import NoReturn, Protocol

from cortex.application.clock import Clock
from cortex.application.pace import next_look, wait_until
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.intervention_transaction import ActionManifest
from cortex.libs.schemas.leetcode import LeetCodeContext
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.context_engine import Told
from cortex.services.eval.helpfulness import BREAK, Helpfulness, How
from cortex.services.intervention_engine.manifest import build_action_manifest
from cortex.services.noticing import Going, HardGoing, Look, Noticed, Noticing, as_plan, look_at
from cortex.services.noticing.look import PRESENT
from cortex.services.presentation.words import Calendar, duration
from cortex.services.suggesting.breaks import Breaks
from cortex.services.suggesting.card import Card, Suggestion
from cortex.services.suggesting.gate import Gate
from cortex.services.suggesting.moment import Good, Moment

logger = logging.getLogger(__name__)

LOOK = 10.0
"""Seconds between two looks at somebody who is there."""
REST = 30.0
"""Seconds until it is asked again whether anybody has come back."""
SOON = 1.0
"""Seconds until it is asked again whether something may be said now."""
LONG_WAIT = 120
"""Seconds. Whoever asks why is told of a wait from then on."""
_THE_TASK = ("same error", "hard problem")
"""What is about the thing they are at. It helps while they are still at it."""


class Programs(Protocol):
    async def look(self, goal: str, *, anew: bool = False) -> Told:
        """What the program in front has in front of it. With ``anew`` nothing counts that it
        has said before."""

    def rest(self) -> None:
        """Nobody looks any more. Forget what they said."""


class Following(Protocol):
    """Knows what somebody is with, and tells the moment what they have finished."""

    @property
    def on(self) -> bool:
        """It is to be told what the looks see."""

    def look(self, idle: float | None) -> None:
        """Nobody has touched this Mac for so many seconds, or nobody can be there. Comes first
        at every look."""

    def front(self) -> None:
        """Something else may be in front now."""

    def saw(self, look: Look, hard: Sequence[HardGoing]) -> None: ...

    def going(self) -> Going:
        """How it goes for them. How long they have worked is not its to say."""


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


@dataclass(frozen=True, slots=True)
class _Waiting:
    """There is something to say."""

    since: float
    noticed: Noticed | None
    """``None`` is a break."""

    @property
    def name(self) -> tuple[str, str]:
        return _name(self.noticed)


class Suggestions:
    """The only one who offers anything.

    ``wanted`` says whether there may be suggestions at all, and ``off`` which rules are not to
    speak. ``idle`` says for how long nobody has touched this Mac, or ``None`` if nobody can be
    there, and ``hands`` the same without the pointer. ``looked`` is called after each look at
    somebody who is there.
    """

    def __init__(
        self,
        *,
        clock: Clock,
        calendar: Callable[[], Calendar],
        wanted: Callable[[], bool],
        off: Callable[[], Collection[str]],
        idle: Callable[[], float | None],
        hands: Callable[[], float | None],
        goal: Callable[[], str],
        programs: Programs,
        attempt: Callable[[TaskContext], LeetCodeContext | None],
        following: Following,
        moment: Moment,
        gate: Gate,
        card: Card,
        consent: ConsentPolicy,
        said: Helpfulness,
        breaks: Breaks,
        looked: Callable[[], Awaitable[None]],
        writer: Writer | None = None,
        study: Study | None = None,
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._wanted = wanted
        self._idle = idle
        self._hands = hands
        self._goal = goal
        self._programs = programs
        self._attempt = attempt
        self._following = following
        self._moment = moment
        self._gate = gate
        self._card = card
        self._consent = consent
        self._said = said
        self._breaks = breaks
        self._looked = looked
        self._writer = writer
        self._study = study
        self._noticing = Noticing(
            off=off, may_say=lambda noticed: said.may_say(noticed.rule, noticed.about)
        )
        self._going = Going()
        self._waiting: tuple[_Waiting, ...] = ()
        """What there is to say, the most important first."""
        self._soon: float | None = None
        """In so many seconds it may be said. ``None``: not before the next look."""

    @property
    def has_something_to_say(self) -> bool:
        """It waits for a good moment, and for nothing else."""

        if self._card.taken:
            return False
        closed = [self._gate.closed(a_break=one.noticed is None) for one in self._waiting]
        return any(one is None or not one.held for one in closed)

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
            while self._soon is not None:
                at = next_look(SOON, clock() + max(0.0, self._soon - SOON))
                if at >= again:
                    break
                await wait_until(at)
                try:
                    await self.say()
                except Exception:
                    logger.exception("Something could not be said")
            await wait_until(again)

    # -- looking -----------------------------------------------------------

    async def look(self) -> float:
        """Look once, and say what there is to say. Returns after how many seconds it is worth
        looking again."""

        # In a pause this Mac is asked for nothing that says anything about the person.
        idle = self._idle() if self._wanted() or self._following.on else None
        self._soon = None
        self._following.look(idle)
        if idle is None or idle >= PRESENT:
            self._waiting = ()
            self._programs.rest()
            return REST
        if not self._wanted():
            self._waiting = ()
        await self._see(idle)
        await self.say()
        await self._looked()
        return LOOK

    async def _see(self, idle: float, *, anew: bool = False) -> Told:
        """Take in what is in front of them at this moment."""

        goal = self._goal()
        told = await self._programs.look(goal, anew=anew)
        self._going = replace(self._following.going(), worked=self._breaks.worked() / 1000)
        seen = look_at(
            told.context, at=self._now(), idle=idle, goal=goal,
            attempt=self._attempt(told.context), going=self._going, time=self._time,
        )  # fmt: skip
        # The rules see every look, also while there is something else on the card.
        noticed = self._noticing.look(seen)
        self._following.saw(seen, self._noticing.hard)
        if self._wanted():
            due = seen.working and await self._is_break_due()
            self._wait_with([*([None] if due else []), *([noticed] if noticed else [])])
        return told

    async def _is_break_due(self) -> bool:
        due = await self._breaks.due(deep=self._going.deep, hard=self._going.hard)
        return due and (self._breaks.asked_for or self._said.may_say(BREAK))

    def _wait_with(self, found: Sequence[Noticed | None]) -> None:
        """This is there to be said now. What was there at the last look waits since then."""

        since = {waiting.name: waiting.since for waiting in self._waiting}
        self._waiting = tuple(
            _Waiting(since.get(_name(noticed), self._now()), noticed) for noticed in found
        )

    def _wait_from_now(self, *these: _Waiting) -> None:
        """Whoever waits for a good moment begins with that when Cortex may speak at all. So nothing
        comes in the very second in which a quiet hour is over."""

        now = self._now()
        self._waiting = tuple(
            replace(waiting, since=now) if waiting in these else waiting for waiting in self._waiting
        )

    # -- saying it ---------------------------------------------------------

    async def say(self) -> None:
        """Say what there is to say, if nothing speaks against it and this is a good moment."""

        self._soon = None
        if not self._waiting or not self._wanted():
            return
        if self._card.taken:
            self._wait_from_now(*self._waiting)
            return
        self._following.front()
        soon: list[float] = []
        for waiting in self._waiting:
            a_break = waiting.noticed is None
            asked_for = a_break and self._breaks.asked_for
            if (closed := self._gate.closed(asked_for=asked_for, a_break=a_break)) is not None:
                soon += [] if closed.soon is None else [closed.soon]
                if closed.held:
                    self._wait_from_now(waiting)
            elif asked_for:
                await self._offer_a_break(How())
                return
            elif (good := self._is_good(waiting)) is not None:
                how = self._how(waiting, good)
                await (self._offer_a_break(how) if a_break else self._offer(waiting, how))
                return
            else:
                soon.append(SOON)
        self._soon = min(soon, default=None)

    def _is_good(self, waiting: _Waiting) -> Good | None:
        hands = self._hands()
        about_the_task = waiting.noticed is not None and waiting.noticed.rule in _THE_TASK
        return self._moment.good(
            self._now(),
            "the task" if about_the_task else "the rest",
            waits_since=waiting.since,
            hands=float("inf") if hands is None else hands,
            hard=self._going.hard,
        )

    def _how(self, waiting: _Waiting, good: Good) -> How:
        waited = round(self._now() - waiting.since)
        return How(waited, good, deep=self._going.deep, hard=self._going.hard)

    async def _offer_a_break(self, how: How) -> None:
        worked, asked_for = self._breaks.worked(), self._breaks.asked_for
        why = await self._card.offer_break(
            worked, lambda: self._ask(BREAK, asked_for), asked_for=asked_for, how=how
        )
        if why is None:
            await self._breaks.offered()
            self._waiting = tuple(w for w in self._waiting if w.noticed is not None)

    async def _offer(self, waiting: _Waiting, how: How) -> None:
        # A browser is not asked at every look. Nobody is told what is no longer so.
        idle = self._idle()
        told = await self._see(idle, anew=True) if idle is not None else None
        noticed = next((w.noticed for w in self._waiting if w.name == waiting.name), None)
        if told is None or noticed is None:
            return
        drawn = await self._study.draw(noticed, told.context) if self._study else None
        if drawn is not None and not drawn.speak:
            # It counts as said, so that the next one is as far away as after the others.
            await self._gate.speak(noticed.rule)
            await self._said.left_unsaid(noticed.rule, noticed.about)
            return
        plan, manifest = await self._write(noticed, told.context)
        why = "there is nothing to press" if not manifest.action_count else None
        if why is None:
            suggestion = Suggestion(
                noticed.rule, manifest, plan, told.named_by,
                about=noticed.about, why_now=(*noticed.why_now, *_waited(how)), how=how,
            )  # fmt: skip
            why = await self._card.offer(suggestion, lambda: self._ask(noticed.rule))
        if why is None:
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
        return await self._gate.speak(kind, asked_for=asked_for, a_break=kind == BREAK)

    def _what_can_be_done(self, plan: InterventionPlan) -> ActionManifest:
        return build_action_manifest(plan, consent_policy=self._consent, clock=self._clock)

    def _time(self, at: float) -> str:
        """A moment on the clock of the looks, as somebody reads it on the wall."""

        ago = round(1000 * (self._now() - at))
        return self._calendar().clock(self._clock.unix_ms() - ago)

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


def _name(noticed: Noticed | None) -> tuple[str, str]:
    return (BREAK, "") if noticed is None else (noticed.rule, noticed.about)


def _waited(how: How) -> tuple[str, ...]:
    long = how.waited >= LONG_WAIT
    return (f"It waited {duration(how.waited * 1000)} for a good moment.",) if long else ()


__all__ = ["LOOK", "REST", "Suggestions"]
