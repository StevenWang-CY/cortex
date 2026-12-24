"""Where somebody wanted to begin, and where they were last with their goal.

Both are written down. Where somebody wanted to begin in the morning is the first row then, until
they have been there or have worked for two hours. And whoever takes up a goal of another day finds
the place where the last piece of time on it was. What else they can go on with, here and on their
other Macs, is a matter of :mod:`cortex.services.handoff`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, NamedTuple

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.libs.schemas.intervention import SuggestedAction
from cortex.libs.schemas.views import PickUp
from cortex.link.shared import goal_key
from cortex.services.following.places import Place, Places, Span, place_of
from cortex.services.keeping.record import Record
from cortex.services.noticing.about import is_the_same_goal
from cortex.services.presentation.facts import Begin
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar
from cortex.storage.key_value_store import ONWARD

ENOUGH = 2 * HOUR_MS
"""Whoever has worked for so long today has begun somewhere."""
A_PIECE = 15 * MINUTE_MS
"""So long somebody has to be with one thing, and its place is where they were with their goal."""
KEPT_FOR = 28 * 24 * HOUR_MS
GOALS = 20
KEEP_EVERY = 5 * MINUTE_MS


class _At(NamedTuple):
    """A place, and when somebody chose it or was there last. Unix milliseconds."""

    place: Place
    at: int


@dataclass(frozen=True, slots=True)
class WhyNot:
    """Why nobody can be led to a page, or to a file, just now."""

    page: str | None = None
    file: str | None = None


class Onward:
    """``pieces`` tells the pieces of time with one thing between two moments, and ``piece`` the one
    they are in the middle of. ``began`` says when the day began that they are at, ``worked`` for how
    long somebody has worked on it, on any of their Macs, and ``why_not`` what stands in the way of
    opening something."""

    def __init__(
        self,
        store: Store,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        places: Places,
        goal: Callable[[], str],
        pieces: Callable[[int, int], Sequence[Span]],
        piece: Callable[[], Span | None],
        began: Callable[[], int],
        worked: Callable[[], int],
        why_not: Callable[[], WhyNot],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._places = places
        self._goal = goal
        self._pieces = pieces
        self._piece = piece
        self._began = began
        self._worked = worked
        self._why_not = why_not
        self._record = Record(store, ONWARD, self._to_json)
        self._chosen: _At | None = None
        """Where they want to begin on another day."""
        self._goals: dict[str, _At] = {}
        """For each goal where somebody was last with it. The latest is the last one."""
        self._written_at = 0

    async def load(self) -> None:
        kept = await self._record.read()
        if chosen := kept.get("chosen"):
            self._chosen = _At(place_of(chosen["place"]), chosen["at"])
        self._goals = {
            name: _At(place_of(there["place"]), there["at"])
            for name, there in kept.get("goals", {}).items()
        }

    # -- questions ---------------------------------------------------------

    def rows(self, now: int, *, only_chosen: bool = False) -> tuple[PickUp, ...]:
        """The most important first. ``only_chosen`` leaves out what nobody has asked for."""

        why_not = self._why_not()
        return tuple(
            PickUp(
                id=there.place.id, title=there.place.title, detail=detail, href=there.place.url or None,
                note=why_not.page if there.place.url else why_not.file,
            )
            for there, detail in self._own(now)
            if there is self._chosen or not only_chosen
        )  # fmt: skip

    def begin(self) -> Begin | None:
        """Where tomorrow could begin, for a day that is over."""

        place = self._places.last(self._pieces)
        chosen = self._chosen
        if chosen is not None and (place is None or place.is_the_same(chosen.place)):
            return Begin(chosen.place.id, chosen.place.title, chosen=True)
        return None if place is None else Begin(place.id, place.title)

    # -- presses -----------------------------------------------------------

    async def tomorrow(self, names: Iterable[str]) -> None:
        """Begin there. Whatever was chosen before does not count any more."""

        place = self._places.last(self._pieces)
        if place is not None and place.id in names:
            self._chosen = _At(place, self._clock.unix_ms())
            await self._record.write()

    async def take(self, names: Iterable[str]) -> list[SuggestedAction]:
        """What leads to the rows with these names, as long as they are still what was shown."""

        now = self._clock.unix_ms()
        own = {there.place.id: there for there, _ in self._own(now)}
        steps = []
        for name in dict.fromkeys(names):
            if name in own:
                steps += [step] if (step := own[name].place.step) is not None else []
                self._is_there(own[name].place, now)
                await self._record.write()
        return steps

    # -- what happens ------------------------------------------------------

    def saw(self) -> bool:
        """Somebody is with something. Says whether that is worth writing down now."""

        now, place = self._clock.unix_ms(), self._places.now
        news = place is not None and self._is_there(place, now)
        goal, piece = goal_key(self._goal()), self._piece()
        if goal and piece is not None and piece.end_ms - piece.start_ms >= A_PIECE:
            if (there := self._places.within(piece)) is not None:
                before = self._goals.pop(goal, None)
                self._goals[goal] = _At(there, now)
                news = news or before is None or not 0 <= now - self._written_at < KEEP_EVERY
        return news

    async def keep(self) -> None:
        """Write down where they were last."""

        self._goals = dict([*self._goals.items()][-GOALS:])
        self._written_at = self._clock.unix_ms()
        await self._record.write()

    async def tidy(self) -> None:
        """Let go of where they were too long ago. Comes once a day, when it is sure which day
        that is."""

        since = self._clock.unix_ms() - KEPT_FOR
        kept = {name: there for name, there in self._goals.items() if there.at >= since}
        if len(kept) < len(self._goals):
            self._goals = kept
            await self._record.write()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while everything is erased, and then know nothing of it."""

        async with self._record.held():
            yield
            self._chosen, self._goals = None, {}

    async def forget_between(self, first: int, until: int) -> None:
        """Know nothing of where they were between these two moments. Raises if the disk cannot be
        written."""

        if self._chosen is not None and first <= self._chosen.at < until:
            self._chosen = None
        self._goals = {
            name: there for name, there in self._goals.items() if not first <= there.at < until
        }
        await self._record.surely()

    # -- inside ------------------------------------------------------------

    def _own(self, now: int) -> list[tuple[_At, str]]:
        """The rows that come from here, each with what is said about it."""

        rows: list[tuple[_At, str]] = []
        chosen, there = self._chosen, self._goals.get(self._on_the_goal())
        if chosen is not None and self._is_past(chosen) and self._worked() < ENOUGH:
            rows.append((chosen, "where you wanted to begin"))
        if there is not None and self._is_past(there):
            if not rows or not there.place.is_the_same(rows[0][0].place):
                when = self._calendar().which_day(there.at, now)
                rows.append((there, f"where you left it {when}"))
        here = self._places.now
        return [row for row in rows if here is None or not here.is_the_same(row[0].place)]

    def _on_the_goal(self) -> str:
        """The name under which it is known where they were last with the goal of today. They may
        call it a little different now."""

        goal = self._goal()
        if (name := goal_key(goal)) in self._goals:
            return name
        return next((name for name in reversed(self._goals) if is_the_same_goal(goal, name)), "")

    def _is_past(self, there: _At) -> bool:
        """It was on an earlier day."""

        return there.at < self._began()

    def _is_there(self, place: Place, now: int) -> bool:
        """They are where a row leads to, or on their way. Says whether there was such a row."""

        def leads_there(row: _At | None) -> bool:
            return row is not None and self._is_past(row) and place.is_the_same(row.place)

        chosen, goal = leads_there(self._chosen), self._on_the_goal()
        if chosen:
            self._chosen = None
        if left := leads_there(self._goals.get(goal)):
            self._goals[goal] = _At(place, now)
        return chosen or left

    def _to_json(self) -> dict[str, Any]:
        def told(there: _At) -> dict[str, Any]:
            return {"place": there.place.to_json(), "at": there.at}

        return {
            "chosen": None if self._chosen is None else told(self._chosen),
            "goals": {name: told(there) for name, there in self._goals.items()},
        }


__all__ = ["Onward", "WhyNot"]
