"""When Cortex says something, and what.

Every ten seconds somebody looks at whoever is at this Mac. The rules of
:mod:`cortex.services.noticing` and the :mod:`~cortex.services.suggesting.breaks` say what there is
to say. It goes onto the card once

1. its reason is not silent, and nothing was said about just this within the last four hours
   (:mod:`cortex.services.eval.helpfulness`),
2. nothing speaks against it: a pause, a quiet hour, a card a while ago, a call, others who see the
   screen (:mod:`~cortex.services.suggesting.gate`),
3. they are not in the middle of a line (:mod:`~cortex.services.suggesting.moment`), and
4. it is still so when the programs are asked once more.

Until then it waits, and what is no longer so is not said. While something waits, it is asked again
every few seconds whether it may be said, and no program is asked for that.

The looks also tell what somebody is with and what is hard going for them. So they go on while
no suggestions are wanted, as long as that is. Whoever is away or has paused Cortex is not looked
after, and nobody is asked for anything.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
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
from cortex.services.suggesting.moment import AT_REST, Good, Moment
from cortex.services.suggesting.writer import Written, facts_of
from cortex.storage.database import StorageError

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
_WAITED: Mapping[str, str] = {
    "hands at rest": "until your hands rested", "a step was over": "until you had finished a step",
}


class Programs(Protocol):
    async def learn(self) -> None:
        """Find out what kind of program is in front, if nobody knows that yet."""

    async def look(self, goal: str, *, anew: bool = False) -> Told:
        """What the program in front has in front of it. With ``anew`` nothing counts that it
        has said before."""

    def rest(self) -> None:
        """Nobody looks any more. Forget what they said."""


class Estimated(Protocol):
    """Knows what somebody is with."""

    @property
    def on(self) -> bool:
        """It is to be told what the looks see."""

    def look(self, idle: float | None) -> None:
        """Nobody has touched this Mac for so many seconds, or nobody can be there. Comes first
        at every look."""

    def saw(self, look: Look, hard: Sequence[HardGoing]) -> None: ...

    def going(self) -> Going:
        """How deep they are in something, and whether they have said that it is hard going."""


class Writer(Protocol):
    async def better(self, noticed: Noticed, context: TaskContext) -> Written | None:
        """What came of the question whether somebody knows better what helps, or ``None`` if nobody
        was to be asked."""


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

    @property
    def is_about_the_task(self) -> bool:
        return self.noticed is not None and self.noticed.rule in _THE_TASK


class Suggestions:
    """The only one who offers anything.

    ``wanted`` says whether there may be suggestions at all, and ``off`` which rules are not to
    speak. ``idle`` says for how long nobody has touched this Mac, or ``None`` if nobody can be
    there, and ``hands`` for how long they have rested and said nothing. ``watches`` says that they
    are in the middle of a film: that is no work, and nobody needs a break from it. ``spoken`` knows
    what was said before. ``looked`` is called after each look at somebody who is there.
    """

    def __init__(
        self,
        *,
        clock: Clock,
        calendar: Callable[[], Calendar],
        wanted: Callable[[], bool],
        off: Callable[[], Collection[str]],
        idle: Callable[[], float | None],
        hands: Callable[[], float],
        watches: Callable[[], bool],
        goal: Callable[[], str],
        programs: Programs,
        attempt: Callable[[TaskContext], LeetCodeContext | None],
        following: Estimated,
        moment: Moment,
        gate: Gate,
        card: Card,
        consent: ConsentPolicy,
        spoken: Helpfulness,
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
        self._watches = watches
        self._goal = goal
        self._programs = programs
        self._attempt = attempt
        self._following = following
        self._moment = moment
        self._gate = gate
        self._card = card
        self._consent = consent
        self._spoken = spoken
        self._breaks = breaks
        self._looked = looked
        self._writer = writer
        self._study = study
        self._noticing = Noticing(
            off=off, may_say=lambda noticed: spoken.may_say(noticed.rule, noticed.about)
        )
        self._going = Going()
        self._waiting: tuple[_Waiting, ...] = ()
        """What there is to say, the most important first."""
        self._soon: float | None = None
        """In so many seconds it may be said. ``None``: not before the next look."""

    def forget(self) -> None:
        """Everything was erased. Nobody speaks of what was noticed before."""

        self._noticing.forget()
        self._moment.forget()
        self._waiting, self._going = (), Going()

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
        if self._card.taken:
            self._gate.is_shown()
        if idle is not None:
            await self._programs.learn()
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
        lately = self._breaks.lately()
        self._going = replace(
            self._following.going(), failed=self._moment.failed,
            worked=lately.worked / 1000, rested=lately.rested / 1000,
        )  # fmt: skip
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
        due = await self._breaks.due(deep=self._going.deep)
        if self._breaks.asked_for:
            return due
        return due and self._spoken.may_say(BREAK) and not self._watches()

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
        if self._waiting and self._wanted():
            try:
                await self._say_now()
            except StorageError as error:
                # It waits on. Nobody is offered what the next Cortex would know nothing of.
                logger.warning("Nothing is said that cannot be written down: %s", error)

    async def _say_now(self) -> None:
        if self._card.taken:
            self._wait_from_now(*self._waiting)
            return
        soon: list[float] = []
        for waiting in self._waiting:
            a_break = waiting.noticed is None
            asked_for = a_break and self._breaks.asked_for
            if (closed := self._gate.closed(asked_for=asked_for)) is not None:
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
            elif waiting.is_about_the_task:
                # A step may be over at any time.
                soon.append(SOON)
            else:
                soon.append(max(SOON, AT_REST - self._hands()))
        self._soon = min(soon, default=None)

    def _is_good(self, waiting: _Waiting) -> Good | None:
        return self._moment.good(hands=self._hands(), the_task=waiting.is_about_the_task)

    def _how(self, waiting: _Waiting, good: Good) -> How:
        waited = round(self._now() - waiting.since)
        return How(waited, good, deep=self._going.deep, hard=self._going.hard)

    async def _offer_a_break(self, how: How) -> None:
        worked, asked_for = self._breaks.lately().worked, self._breaks.asked_for

        async def ask() -> str | None:
            why = await self._ask(asked_for=asked_for)
            if why is None:
                await self._breaks.offered()
            return why

        if await self._card.offer_break(worked, ask, asked_for=asked_for, how=how) is None:
            self._waiting = tuple(w for w in self._waiting if w.noticed is not None)

    async def _still(self, waiting: _Waiting) -> tuple[Told, Noticed] | None:
        """Nobody is told what is no longer so. A browser is not asked at every look, and in a pause it
        is not asked at all."""

        idle = self._idle() if self._wanted() else None
        told = await self._see(idle, anew=True) if idle is not None else None
        noticed = next((w.noticed for w in self._waiting if w.name == waiting.name), None)
        return None if told is None or noticed is None else (told, noticed)

    async def _offer(self, waiting: _Waiting, how: How) -> None:
        if (seen := await self._still(waiting)) is None:
            return
        told, noticed = seen
        drawn = await self._study.draw(noticed, told.context) if self._study else None
        if drawn is not None and not drawn.speak:
            # It counts as said, so that the next one is as far away as after the others.
            await self._gate.speak()
            await self._spoken.left_unsaid(noticed.rule, noticed.about)
            return
        written = await self._writer.better(noticed, told.context) if self._writer else None
        if written is not None:
            # That took some seconds, and the lid may have been closed meanwhile.
            if (seen := await self._still(waiting)) is None:
                if drawn is not None:
                    await drawn.not_shown("it was no longer so")
                return
            told, noticed = seen
        plan, manifest = self._which(noticed, written)
        why = "there is nothing to press" if not manifest.action_count else None
        if why is None:
            suggestion = Suggestion(
                noticed.rule, manifest, plan, told.named_by,
                about=noticed.about, over_it=noticed.rule == "adrift",
                why_now=(*noticed.why_now, *_waited(how)), how=how,
                facts=facts_of(noticed), asked=written.request if written is not None else "",
            )  # fmt: skip
            why = await self._card.offer(suggestion, self._ask)
        if why is None:
            if drawn is not None:
                await drawn.shown(manifest.intervention_id)
        else:
            logger.info("Nothing was said about %s: %s", noticed.rule, why)
            if drawn is not None:
                await drawn.not_shown(why)

    def _which(
        self, noticed: Noticed, written: Written | None
    ) -> tuple[InterventionPlan, ActionManifest]:
        """The better plan if there is one with something to press, else that of the rule."""

        if written is not None and written.plan is not None:
            manifest = self._what_can_be_done(written.plan)
            if manifest.action_count:
                return written.plan, manifest
        rule = as_plan(noticed)
        return rule, self._what_can_be_done(rule)

    async def _ask(self, *, asked_for: bool = False) -> str | None:
        """The last question. Writing may have taken a while, and a pause that was pressed
        meanwhile holds."""

        if not self._wanted():
            return "no suggestions are wanted"
        return await self._gate.speak(asked_for=asked_for)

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
    if how.waited < LONG_WAIT:
        return ()
    return (f"Cortex waited {duration(how.waited * 1000)} {_WAITED[how.moment]}.",)


__all__ = ["LOOK", "REST", "Suggestions"]
