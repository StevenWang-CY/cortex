"""What the Macs of one person tell each other, and what becomes of that here.

This is all there is that leaves this Mac, field by field:

==================  ==========================================================================
a pause             its kind, since when, until when
the quiet week      the hours, as somebody has drawn them
the two limits      how often in an hour, how much money in a day
the goal            in the person's own words, and those from before
a stay              from when to when somebody was at this Mac
that Cortex spoke   when, and never why: a reason could give away how somebody was
a session           from when to when, and its goal
money               how much, in which hour
this Mac            its name, what kind of Mac it is, which Cortex runs on it
==================  ==========================================================================

A stay and a session go only while the person shares their day, and a goal only while they share
their goals. What was while that was off is not told later, to nobody: not when it is on again, and not
in another link. The same holds for what other Macs have told this one in a link before. A pause, the
week and the limits are always shared. A permission never is. This Cortex has no button that takes one
back, but if another Mac has, that counts here too.

What comes from another Mac goes through the owners here, like a press. Nothing of it is sent
back: of whatever can only be one thing at a time, a goal or a limit, it is written down what was
last the same here and there. So it can be told who has changed it since. If both have, the later of
two goals counts, for a goal says when it was named. Of a limit and of the week those of the others
count, because they have agreed on it already.

A process may end between any two lines. So everything is told or taken in a way that can be done
twice, and at each beginning it is seen to that nothing is missing.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal, NoReturn

from cortex.application.clock import Clock
from cortex.libs.ports.spending import MICROS
from cortex.libs.ports.store import Store
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.settings import MOST_AN_HOUR
from cortex.link.driver import Opened, PauseOver, Shut, Told
from cortex.link.limits import SPOKE
from cortex.link.outcome import Changed, FloorMoved
from cortex.link.service import Ended, LinkService
from cortex.link.shared import (
    DAY_MS,
    INTERRUPTIONS,
    KEEP_MS,
    MONEY,
    OWN_DAYS_MS,
    MacInfo,
    Pause,
    Shared,
    Written,
    goal_key,
)
from cortex.link.stamps import Stamp
from cortex.link.strokes import joined
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.keeping.day import Day
from cortex.services.keeping.goals import Goal, Goals
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.record import Record
from cortex.services.keeping.sessions import Sessions
from cortex.services.keeping.settings import Settings
from cortex.services.keeping.week import week_of
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)

Switch = Literal["day", "goals", "workspace"]
"""What somebody can have told to their other Macs, or not. The page has one switch for each."""
_NOT_WRITTEN = (Shut, StorageError)
_LOOKS_BACK_MS: Final = 7 * DAY_MS
_AGAIN_AFTER: Final = 10.0
"""Seconds until something is tried once more that could not be done just now."""
_IN_VAIN_AFTER: Final = 15.0
"""Seconds. Whoever is let in hears within one of them what holds there, if all is well."""


class OnAllMacs:
    """A pause, wherever it was made. It stands between :class:`Quiet` and the link."""

    def __init__(self, link: LinkService) -> None:
        self._link = link

    @property
    def belongs(self) -> bool:
        return self._link.belongs

    @property
    def is_open(self) -> bool:
        return self._link.is_open

    @property
    def link(self) -> str:
        return self._link.mac if self._link.belongs else ""

    def held(self) -> Pause | None:
        held = self._link.held()
        if held is None:
            return None
        elsewhere = held.by not in ("", self._link.mac)
        by = (self._link.called(held.by) or "another Mac") if elsewhere else ""
        return Pause(held.kind, held.since, held.until, by)

    async def pause(self, pause: Pause, left: int | None) -> bool:
        if pause.by and not self._link.brought:
            return False  # Which of them has that name is not known here yet.
        by = self._made_on(pause)
        # It has this name whenever it is told, and whoever tells it. A process that ended before it
        # could write down that they know tells it again, and in another link each of them brings
        # what holds there. It is one pause all the same.
        made = Pause(pause.kind, pause.since, pause.until, by)
        return await _done(self._link.pause(f"{by}/{pause.since}", made, left=left))

    def _made_on(self, pause: Pause) -> str:
        """On this one, unless a Mac is called what the pause says."""

        there = {mac.name: mac.id for mac in self._link.status().macs[1:]}
        return there.get(pause.by, self._link.mac)

    async def resume(self) -> bool:
        return await _done(self._link.resume())


async def _done(telling: Awaitable[object]) -> bool:
    try:
        await telling
    except _NOT_WRITTEN as error:
        logger.warning("The other Macs do not hear of a press yet: %s", type(error).__name__)
        return False
    return True


@dataclass(frozen=True, slots=True)
class _Register:
    """Something that can only be one thing at a time. ``mine`` is what stands here, as JSON has it.

    ``take`` puts the word of another Mac in its place, and ``keep`` writes it down and says whether
    that worked. ``give`` tells the others what is handed to it, and returns the date of that. Somebody
    may choose anew in the middle of it: so whatever is noted down is what was taken or given, and not
    what stands here by then.
    """

    mine: Callable[[], Any]
    theirs: Callable[[Shared], Written[Any] | None]
    take: Callable[[Written[Any]], object]
    keep: Callable[[], Awaitable[bool]]
    give: Callable[[Any], Awaitable[Stamp | None]]
    goes_out: Callable[[], bool] = lambda: True
    chosen_at: Callable[[], int] = lambda: 0
    """When somebody has chosen what stands here, if anybody knows. Unix milliseconds."""


class Sharing:
    """``step_back`` hears that this Mac may not speak any more, ``chosen`` that a setting is
    another one now, ``erase_between`` what is to go from here, and ``changed``
    that something is to be drawn anew."""

    def __init__(
        self,
        link: LinkService,
        clock: Clock,
        store: Store,
        *,
        settings: Settings,
        quiet: Quiet,
        goals: Goals,
        day: Day,
        sessions: Sessions,
        consent: ConsentLadder,
        app: str,
        chosen: Callable[[], Awaitable[object]],
        step_back: Callable[[], Awaitable[object]],
        withdrawn: Callable[[], object],
        erase_between: Callable[[int, int], Awaitable[object]],
        changed: Callable[[], None],
        note: Callable[[str], None],
    ) -> None:
        self._link = link
        self._clock = clock
        self._settings, self._quiet, self._goals = settings, quiet, goals
        self._day, self._sessions, self._consent = day, sessions, consent
        self._app = app
        self._chosen = chosen
        self._step_back = step_back
        self._withdrawn = withdrawn
        self._erase_between = erase_between
        self._changed = changed
        self._note = note

        self._record = Record(store, "shared", self._to_json)
        self._shares = {"day": True, "goals": True, "workspace": False}
        self._since = 0
        """What was before this moment of the days is not told. Unix milliseconds."""
        self._goals_since = 0
        """The same for goals: neither those that were said before, nor what sessions were for."""
        self._speaks_apart = False
        self._of = ""
        """Under which name of this Mac the rest was written down. In another link it has another."""
        self._same: dict[str, tuple[Stamp | None, Any]] = {}
        """Of each register when what stands there was written, and what stood here then."""
        self._known: set[str] = set()
        """Withdrawals from before this Mac was in the link. They mean nothing here."""
        self._erased = 0
        """Everything before this moment was erased on all Macs, and here too."""
        self._forgotten: list[tuple[int, int]] = []
        """The same of these stretches of time."""
        self._changed_here: dict[str, str] = {}
        """Which of somebody's choices here linking has replaced, and with that of which Mac, until
        they have read it."""

        self._comes = False
        """This Mac is just coming into the link."""
        self._waits_since: float | None = None
        """It has come, and the others have told nothing yet. On the clock of the event loop."""
        self._waiting = Shared()
        """What happened here and is not in the log yet."""
        self._look_back = False
        """An earlier process may have ended before it could tell everything."""
        self._due = asyncio.Event()
        self._turn = asyncio.Lock()
        self._registers = {
            "goal": _Register(
                self._my_goal, lambda s: s.goal, self._take_goal, goals.keep, self._give_goal,
                self._tells_its_goal, self._named_at,
            ),
            "week": _Register(
                self._my_week, lambda s: s.week, self._take_week, self._keep_settings, self._give_week
            ),
            INTERRUPTIONS: _Register(
                self._an_hour, lambda s: s.limits.get(INTERRUPTIONS), self._take_an_hour,
                self._keep_settings, lambda units: link.limit({INTERRUPTIONS: units}),
            ),
            MONEY: _Register(
                self._a_day, lambda s: s.limits.get(MONEY), self._take_a_day,
                self._keep_settings, lambda micros: link.limit({MONEY: micros}),
            ),
        }  # fmt: skip

    # -- what somebody has chosen ----------------------------------------------

    async def load(self) -> None:
        kept = await self._record.read()
        self._shares |= kept.get("shares", {})
        self._since, self._goals_since = kept.get("since", 0), kept.get("goals since", 0)
        self._speaks_apart = kept.get("speaks apart", False)
        self._of = kept.get("of", "")
        self._same = {
            name: (at and Stamp.from_json(at), mine)
            for name, (at, mine) in kept.get("same", {}).items()
        }
        self._known = set(kept.get("known", ()))
        self._erased = kept.get("erased", 0)
        self._forgotten = joined((first, until) for first, until in kept.get("forgotten", ()))
        self._changed_here = dict(kept.get("changed here", {}))
        self._set_manner()

    def shares(self, what: Switch) -> bool:
        return self._shares[what]

    @property
    def speaks_apart(self) -> bool:
        return self._speaks_apart

    async def choose(self, what: Switch, on: bool) -> None:
        """Share this from now on, or no longer. What the others have stays with them."""

        if self._shares[what] is on:
            return
        self._shares[what] = on
        if what == "day" and on:
            self._since = self._clock.unix_ms()
        if what == "goals" and on:
            self._goals_since = self._clock.unix_ms()
        self._changed()
        await self._record.write()

    async def speak_apart(self, on: bool) -> None:
        self._speaks_apart = on
        self._set_manner()
        await self._record.write()

    def _set_manner(self) -> None:
        self._link.set_manner(
            speaks=self._settings.now.suggestions, speaks_apart=self._speaks_apart
        )

    # -- what there is to say about it -----------------------------------------

    @property
    def changed_here(self) -> Mapping[str, str]:
        """Limits and the week, by their names in the link, that are not as somebody had chosen them
        here, because these Macs were linked. And whose they are now."""

        return self._changed_here

    async def has_read(self) -> None:
        """Somebody knows that now."""

        if self._changed_here:
            self._changed_here = {}
            self._changed()
            await self._record.write()

    @property
    def waits_in_vain(self) -> bool:
        """This Mac was let in, and the others tell nothing. It cannot see why."""

        since, now = self._waits_since, asyncio.get_running_loop().time()
        return since is not None and now - since >= _IN_VAIN_AFTER

    # -- what happens here -----------------------------------------------------

    def look(self) -> None:
        """Something of this may be another now: the goal, the week, a limit, a switch."""

        self._set_manner()
        self._due.set()

    def stayed(self, start: int, end: int) -> None:
        self._tell(lambda mac: Shared(stretches={(mac, start): end}), self._tells_of(start))

    def spoke(self) -> None:
        """Cortex said something that takes nothing from the limit."""

        at = self._link.begins(self._clock.unix_ms())
        self._tell(lambda mac: Shared(marks={(mac, at): SPOKE}), True)

    def session_over(self, report: SessionReport) -> None:
        told = self._of_a_session(report)
        self._tell(lambda _: Shared(sessions=told), self._tells_of(_ms(report.start_time)))

    @asynccontextmanager
    async def holds_still(self) -> AsyncIterator[None]:
        """Nothing is told or taken over meanwhile. What is being erased here would otherwise come
        back from the others, who still have it."""

        async with self._turn:
            yield

    async def erase_everywhere(self) -> None:
        """Everything is to go on all Macs, and this still holds still. From here on that happens in
        any case: if Cortex ends before it is erased here, too, the next start sees to that, as if
        another Mac had asked for it. Raises ``StorageError``, and then nothing has gone."""

        self._waiting = Shared()
        await self._link.forget_everything()

    async def has_erased(self) -> None:
        """And here it is done."""

        await self._is_erased(max(self._link.state.cleared.values(), default=0))

    async def _is_erased(self, since: int) -> None:
        self._erased = since
        # Nobody else erases this record, and the last goal stands in it.
        self._same.pop("goal", None)
        await self._record.write()

    async def forget(self, first: int, until: int) -> int:
        """Whatever was between these two moments is to go on all Macs, and this still holds still.
        From here on that happens in any case. Returns the end of it, which for a day that goes on is
        now. Raises ``StorageError``, and then nothing has gone."""

        self._waiting = self._waiting.heeding(Shared(forgotten={(first, until): 0}))
        if self._link.begins(first) >= until:
            return until  # They have heard of it from an earlier process.
        end = await self._link.forget(first, until)
        await self._forget_the_goal(first, end)
        return end

    async def has_forgotten(self, first: int, until: int) -> None:
        """And here it is done."""

        # In the link it is known for that long that it was asked for.
        since = self._clock.unix_ms() - OWN_DAYS_MS - DAY_MS
        done = joined([*self._forgotten, (first, until)])
        self._forgotten = [stretch for stretch in done if stretch[1] >= since]
        await self._record.write()

    async def _forget_the_goal(self, first: int, until: int) -> None:
        """The last one stands in this record as well. The one that holds goes on from the end of what
        is forgotten, and if it was nobody else's business it is not from then on either."""

        goal, (at, mine) = self._goals.said_last, self._same.get("goal", (None, None))
        if goal is not None and first <= goal.since < until and self._is_private(goal.title):
            self._goals_since = max(self._goals_since, until + 1)
        if mine is not None and first <= mine[1] < until:
            self._same["goal"] = at, None
        await self._record.write()

    def _tells_of(self, start: int) -> bool:
        return self._shares["day"] and start >= self._since

    def _tell(self, change: Callable[[str], Shared], may: bool) -> None:
        if may and self._link.belongs:
            self._waiting = self._waiting.merge(change(self._link.mac))
            self._due.set()

    # -- what the others say ---------------------------------------------------

    async def hear(self, news: Told | Ended) -> None:
        match news:
            case FloorMoved(holder=holder) if holder != self._link.mac:
                await self._step_back()
            case Changed() | Opened() | Ended():
                self._look_back |= isinstance(news, Opened)
                await self._quiet.look()
                self._due.set()
            case PauseOver():
                await self._quiet.look()
        self._changed()

    async def run(self) -> NoReturn:
        """See to it that both sides know the same, whenever something may be new."""

        while True:
            await self._due.wait()
            self._due.clear()
            try:
                await self.settle()
            except Exception as error:
                logger.warning("The other Macs hear the rest later: %s", type(error).__name__)
                asyncio.get_running_loop().call_later(_AGAIN_AFTER, self._due.set)

    async def settle(self) -> None:
        """Take in what is new there, and tell what is new here. Raises if some of it has to be done
        once more."""

        async with self._turn:
            await self._settle()

    async def _settle(self) -> None:
        if not self._link.is_open:
            if self._of and not self._link.has_one:
                await self._begin_anew("")
            elif self._of == self._link.mac:
                # Its keys are out of reach. What is to be erased is known all the same.
                await self._forget_what_was_erased()
            return
        if self._of != self._link.mac:
            await self._begin_anew(self._link.mac)
        self._comes = not self._link.brought
        if self._comes:
            # Whoever comes into a link reads first what holds there. It is all there once this
            # Mac can read its own name, which was written last.
            if not self._link.is_first and self._link.mac not in self._link.state.macs:
                self._wait_for_them()
                return
            await self._bring()
        if self._waits_since is not None:
            self._waits_since = None
            self._changed()
        await self._forget_what_was_erased()
        await self._take_withdrawals()
        await self._learn_goals(self._link.state)
        for name, register in self._registers.items():
            await self._sync(name, register)
        await self._give_the_rest()

    def _wait_for_them(self) -> None:
        loop = asyncio.get_running_loop()
        if self._waits_since is None:
            self._waits_since = loop.time()
            loop.call_later(_IN_VAIN_AFTER + 0.01, self._due.set)
        elif self.waits_in_vain:
            self._changed()

    async def close(self) -> None:
        """Cortex ends. What was over a moment ago is still to be told."""

        try:
            await self.settle()
        except Exception as error:
            logger.warning("The other Macs hear the rest later: %s", type(error).__name__)

    async def _begin_anew(self, mac: str) -> None:
        self._of, self._same = mac, {}
        self._known.clear()
        self._forgotten.clear()
        self._erased, self._waiting, self._waits_since = 0, Shared(), None
        await self._record.write()

    # -- one thing at a time ---------------------------------------------------

    async def _sync(self, name: str, register: _Register) -> None:
        theirs, mine = register.theirs(self._link.state), register.mine()
        before, was_mine = self._same.get(name, (None, None))
        if theirs is not None and theirs.at != before:
            later = mine != was_mine and register.chosen_at() > theirs.at.wall_ms
            await (self._give(name) if later and register.goes_out() else self._take(name, theirs))
        elif name in self._same and mine == was_mine:
            return
        elif register.goes_out():
            await self._give(name)
        else:
            # What is changed while it does not go out is not told later either.
            self._same[name] = before, mine
        await self._record.write()

    async def _take(self, name: str, theirs: Written[Any]) -> None:
        """Raises ``StorageError`` if it could not be written down. Then it is taken once more: the
        next start would find the old one here, and take that for a new choice."""

        register, chosen = self._registers[name], self._settings.now
        register.take(theirs)
        taken = register.mine()
        if self._settings.now != chosen and self._came_along(theirs.at):
            self._changed_here[name] = theirs.at.mac
        kept = await register.keep()
        if self._settings.now != chosen:
            # The windows here show it, too.
            await self._chosen()
        if not kept:
            raise StorageError("what another Mac has chosen is not on the disk")
        self._same[name] = theirs.at, taken

    def _came_along(self, at: Stamp) -> bool:
        """It was written before these two were linked: this Mac is just coming, or that one was. It
        says its own name last, once it has brought everything."""

        name = self._link.state.macs.get(at.mac)
        return self._comes or name is None or name.at.mac != at.mac or at < name.at

    async def _give(self, name: str) -> None:
        register = self._registers[name]
        mine = register.mine()
        self._same[name] = await register.give(mine), mine

    async def _keep_settings(self) -> bool:
        await self._settings.write_down()
        return self._settings.written

    async def _tell_all(
        self, made: Callable[[Stamp], Shared],
        dated: Callable[[Shared, Stamp], Stamp] = lambda _, now: now,
    ) -> Stamp:  # fmt: skip
        """Returns the date under which it stands in the log. That is now, or what ``dated`` makes of it."""

        dates: list[Stamp] = []

        def change(state: Shared, stamp: Callable[[], Stamp]) -> Shared:
            dates.append(dated(state, stamp()))
            return made(dates[-1])

        await self._link.share(change)
        return dates[-1]

    def _my_goal(self) -> Any:
        goal = self._goals.said_last
        return None if goal is None else [goal.title, goal.since, self._is_private(goal.title)]

    def _named_at(self) -> int:
        goal = self._goals.said_last
        return goal.since if goal is not None else 0

    def _tells_its_goal(self) -> bool:
        goal = self._goals.said_last
        return self._shares["goals"] and (goal is None or not self._is_private(goal.title))

    def _is_private(self, title: str) -> bool:
        """It was said last while goals were not shared."""

        key = goal_key(title)
        said = [goal.since for goal in self._goals.former if goal_key(goal.title) == key]
        return max(said, default=self._goals_since) < self._goals_since

    def _take_goal(self, theirs: Written[str | None]) -> None:
        title = theirs.value
        self._goals.take(Goal(title, theirs.at.wall_ms) if title else None)

    async def _give_goal(self, mine: Any) -> Stamp | None:
        if mine is None:
            if self._link.state.goal is None:
                return None
            return await self._tell_all(lambda at: Shared(goal=Written(None, at)))
        title, said = _whole(mine[0]), mine[1]

        def dated(state: Shared, now: Stamp) -> Stamp:
            # Perhaps it could not be told when it was said, because the disk was full or nobody could
            # get at the keys. What they have named elsewhere since is later.
            then = Stamp(said, 0, now.mac)
            return then if then < now and (state.goal is None or state.goal.at < then) else now

        return await self._tell_all(
            lambda at: Shared(goal=Written(title, at), goals={(goal_key(title), at.wall_ms): title}),
            dated,
        )

    def _my_week(self) -> Any:
        hours = self._settings.now.quiet_hours
        return {str(day): [list(span) for span in spans] for day, spans in hours.items() if spans}

    def _take_week(self, theirs: Written[Any]) -> None:
        self._settings.take({"quiet_hours": week_of(dict(theirs.value))})

    async def _give_week(self, mine: Any) -> Stamp | None:
        if not mine and self._link.state.week is None:
            return None
        week = {day: tuple((start, end) for start, end in spans) for day, spans in mine.items()}
        return await self._tell_all(lambda at: Shared(week=Written(week, at)))

    def _an_hour(self) -> int:
        return min(self._settings.now.suggestions_an_hour or MOST_AN_HOUR, MOST_AN_HOUR)

    def _take_an_hour(self, theirs: Written[int | None]) -> None:
        units = MOST_AN_HOUR if theirs.value is None else theirs.value
        self._settings.take({"suggestions_an_hour": max(1, min(units, MOST_AN_HOUR))})

    def _a_day(self) -> int | None:
        dollars = self._settings.now.dollars_a_day
        return None if dollars is None else round(dollars * MICROS)

    def _take_a_day(self, theirs: Written[int | None]) -> None:
        dollars = None if theirs.value is None else theirs.value / MICROS
        self._settings.take({"dollars_a_day": dollars})

    # -- everything else -------------------------------------------------------

    async def _learn_goals(self, state: Shared) -> None:
        await self._goals.learn(Goal(title, at) for (_, at), title in state.goals.items())

    async def _take_withdrawals(self) -> None:
        """Whatever was allowed here before one of them is not allowed any more."""

        news = False
        for scope, name in self._link.state.revoked:
            if name not in self._known:
                news |= await self._consent.apply_remote_revocation(scope, name)
        if news:
            self._withdrawn()

    async def _forget_what_was_erased(self) -> None:
        since = max(self._link.state.cleared.values(), default=0)
        if since > self._erased:
            await self._erase_between(0, since)
            await self._is_erased(since)
            if self._link.state.cleared.get(self._link.mac) == since:
                self._note("Everything was erased. Cortex had ended in the middle of it.")
            else:
                self._note("Everything from before was erased, as on another of your Macs.")
        asked = self._link.state.forgotten
        for first, until in joined(stretch for stretch in asked if not self._is_forgotten(*stretch)):
            await self._forget_the_goal(first, until)
            # Of a day that went on it is what had happened by then. If the clock of this Mac is ahead,
            # that bears later dates here.
            went_on = [self._link.shown_here(at) for (_, end), at in asked.items() if at <= end == until]
            await self._erase_between(first, max([until, *went_on]))
            await self.has_forgotten(first, until)
            self._note("One day was erased, as on another of your Macs.")

    def _is_forgotten(self, first: int, until: int) -> bool:
        return any(since <= first and until <= end for since, end in self._forgotten)

    async def _give_the_rest(self) -> None:
        """What has happened here, and what an earlier process could not tell any more."""

        info = self._link.state.macs.get(self._link.mac)
        if info is not None and info.value.app != self._app:
            now = MacInfo(info.value.name, info.value.model, self._app)
            mac = self._link.mac
            await self._link.share(lambda _, stamp: Shared(macs={mac: Written(now, stamp())}))
        if self._look_back:
            self._look_back = False
            try:
                found = await self._not_told_yet()
            except BaseException:
                self._look_back = True
                raise
            # Not in one line with the await: what has happened since would be lost.
            self._waiting = self._waiting.merge(found)
        waiting, self._waiting = self._waiting, Shared()
        if waiting:
            try:
                await self._link.share(lambda *_: waiting)
            except BaseException:
                self._waiting = waiting.merge(self._waiting)
                raise

    async def _not_told_yet(self) -> Shared:
        """Of the last days."""

        if not self._shares["day"]:
            return Shared()
        mac, state = self._link.mac, self._link.state
        since = max(self._since, self._clock.unix_ms() - _LOOKS_BACK_MS)
        stays = {
            (mac, start): end
            for page in self._day.pages().values()
            for start, end in page.stays
            if start >= since and end >= self._erased and state.stretches.get((mac, start), 0) < end
        }
        found = Shared(stretches=stays)
        for report in await self._sessions.ended_since(since):
            told = self._of_a_session(report)
            if told.keys().isdisjoint(state.sessions) and _ms(report.end_time) >= self._erased:
                found = found.merge(Shared(sessions=told))
        return found

    # -- the first time --------------------------------------------------------

    async def _bring(self) -> None:
        """Tell what was known here before this Mac was linked, and go by what holds there.

        Of two limits the stricter one holds, and of two goals the one that was said last. The week
        of the others goes before that of this Mac, if they have any. Names come last, after
        everything that holds: its own, and in a new link that of the Mac that waits for it, to know
        when it has read everything.
        """

        link, mac, state = self._link, self._link.mac, self._link.state
        self._known |= {name for _, name in state.revoked}
        self._erased, self._forgotten = max(state.cleared.values(), default=0), joined(state.forgotten)
        await self._record.write()
        await self._agree_on_limits(state)
        if state.week is None:
            await self._give("week")

        now, goal = self._clock.unix_ms(), self._goals.current
        change = Shared(spent=link.limits.spent_here())
        if goal is not None and self._tells_its_goal():
            # With the date on which it was said: what they name elsewhere at this moment is later.
            said: Written[str | None] = Written(_whole(goal.title), Stamp(goal.since, 0, mac))
            change = change.merge(Shared(goal=said))
        if self._shares["goals"]:
            change = change.merge(
                Shared(
                    goals={
                        (goal_key(goal.title), goal.since): _whole(goal.title)
                        for goal in self._goals.former if goal.since >= self._goals_since
                    }
                )
            )  # fmt: skip
        if self._shares["day"]:
            since = max(self._since, now - KEEP_MS)
            change = change.merge(self._of_a_link_before(since))
            for page in (await self._day.all()).values():
                change = change.merge(
                    Shared(
                        stretches={(mac, s): e for s, e in page.stays if s >= since},
                        marks={(mac, at): SPOKE for at in page.marks if at >= since},
                    )
                )
            for report in await self._sessions.ended_since(since):
                change = change.merge(Shared(sessions=self._of_a_session(report)))
        if change:
            await link.share(lambda *_: change)
        names = {mac: await link.find_out_its_name()}
        names |= {other: MacInfo(name) for other, name in link.let_in_here().items()}
        await link.share(
            lambda _, stamp: Shared(macs={mac: Written(info, stamp()) for mac, info in names.items()})
        )
        await link.has_brought()
        # A pause from another of these Macs may hold here since before, and now there is a name to it.
        await self._quiet.look()

    def _of_a_link_before(self, since: int) -> Shared:
        """What others have told this Mac there, as far as it tells such things itself."""

        past = self._link.past
        return Shared(
            sessions={
                name: self._with_its_goal(session, session.get("goal"))
                for name, session in past.sessions.items() if _began(session) >= since
            },
            stretches={key: end for key, end in past.stretches.items() if key[1] >= since},
            marks={key: what for key, what in past.marks.items() if key[1] >= since},
            macs=past.macs,
        )  # fmt: skip

    async def _agree_on_limits(self, state: Shared) -> None:
        for name in (INTERRUPTIONS, MONEY):
            register, theirs = self._registers[name], state.limits.get(name)
            if theirs is None or _stricter(register.mine(), theirs.value):
                await self._give(name)
            else:
                await self._take(name, theirs)

    def _of_a_session(self, report: SessionReport) -> dict[str, dict[str, Any]]:
        told = {"started_at": _ms(report.start_time), "ended_at": _ms(report.end_time)}
        name = f"{self._link.mac}-{report.session_id}"
        return {name: self._with_its_goal(told, report.goal_title)}

    def _with_its_goal(self, session: Mapping[str, Any], goal: object) -> dict[str, Any]:
        """Or without it, if that is nobody else's business."""

        told = {name: value for name, value in session.items() if name != "goal"}
        if not (isinstance(goal, str) and goal and self._shares["goals"]):
            return told
        if _began(session) < self._goals_since or self._is_private(goal):
            return told
        return {**told, "goal": _whole(goal)}

    def _to_json(self) -> dict[str, Any]:
        return {
            "shares": self._shares, "since": self._since, "goals since": self._goals_since,
            "speaks apart": self._speaks_apart, "of": self._of,
            "same": {name: [at and at.to_json(), mine] for name, (at, mine) in self._same.items()},
            "known": sorted(self._known), "erased": self._erased,
            "forgotten": self._forgotten, "changed here": self._changed_here,
        }  # fmt: skip


def _stricter(mine: int | None, theirs: int | None) -> bool:
    return mine is not None and (theirs is None or mine < theirs)


def _whole(text: str) -> str:
    """Without half a character, left over where something was cut: the others could not read it."""

    return text.encode("utf-8", "replace").decode("utf-8")


def _began(session: Mapping[str, Any]) -> int:
    began = session.get("started_at")
    return began if isinstance(began, int) else 0


def _ms(moment: datetime) -> int:
    return round(moment.timestamp() * 1000)


__all__ = ["OnAllMacs", "Sharing", "Switch"]
