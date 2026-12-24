"""What the person works on today, and what they have worked on before.

A goal is a line in their own words. It holds until they change it, and at the latest
until the day is over: nobody is told in the morning what they wanted yesterday. Their
former goals are offered again, the latest first. Of a person with several Macs it does not
matter at which of them they said it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.link.shared import goal_key
from cortex.services.keeping.record import Record
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import Calendar
from cortex.storage.database import StorageError
from cortex.storage.key_value_store import GOALS

MOST = 50
LONGEST = 200
"""Characters. A goal is a line, not a page."""


@dataclass(frozen=True, slots=True)
class Goal:
    title: str
    since: int
    """Since when it is the goal, or when it was last. Unix milliseconds."""


class Goals:
    """``changed`` is called when there is another goal, and it is on the disk by then. If it could
    not be written, :attr:`written` says so to whoever is told."""

    def __init__(
        self,
        store: Store,
        clock: Clock,
        calendar: Callable[[], Calendar],
        changed: Callable[[], None],
    ) -> None:
        self._record = Record(store, GOALS, self._to_json)
        self._clock = clock
        self._calendar = calendar
        self._changed = changed
        self._former: list[Goal] = []
        self._current: Goal | None = None
        self._told: tuple[Goal | None, tuple[Goal, ...]] = None, ()
        """The one that holds now and the former ones, as everybody else knows them."""

    async def load(self) -> None:
        """Take up what was written down, by this version or an earlier one."""

        kept = await self._record.read()
        self._former, self._current = _former(kept), _goal(kept.get("current"), "since")
        self._told = self._current, tuple(self._former)

    @property
    def current(self) -> Goal | None:
        """The goal of today, if there is one."""

        # Taken once: the app asks from a thread of its own, and in between it may be erased.
        goal, _ = self._told
        if goal is None:
            return None
        calendar = self._calendar()
        today = day_of(self._clock.unix_ms(), calendar)
        return goal if day_of(goal.since, calendar) == today else None

    @property
    def title(self) -> str:
        """The same in one word: the empty one if there is none."""

        goal = self.current
        return goal.title if goal else ""

    @property
    def written(self) -> bool:
        """Whether it still holds after a restart."""

        return self._record.written

    @property
    def said_last(self) -> Goal | None:
        """What they have said, whatever day that was, also while it is not on the disk yet. Nothing if
        they have said that they have none."""

        return self._current

    @property
    def former(self) -> tuple[Goal, ...]:
        """The latest first, with the one that holds now."""

        _, former = self._told
        return former

    def recent(self) -> list[str]:
        """Titles, the latest first."""

        return [goal.title for goal in self.former]

    async def set(self, title: str) -> None:
        """Take this as the goal. An empty one means that there is none any more."""

        title = " ".join(title.split())[:LONGEST].rstrip()
        now, before = self._clock.unix_ms(), self.current
        if not title:
            self._current = None
        elif before is not None and goal_key(before.title) == goal_key(title):
            # The same one, perhaps spelled better. It was begun when it was begun.
            self._current = Goal(title, before.since)
        else:
            self._current = Goal(title, now)
        if title:
            self._offer([Goal(title, now)])
        await self.keep()

    def take(self, goal: Goal | None) -> None:
        """What they have said at another Mac, and when. ``None``: that they have none. Whoever
        calls this has it written down."""

        self._current = goal
        self._offer([goal] if goal else [])

    async def learn(self, goals: Iterable[Goal]) -> None:
        """What they have worked on before, at another Mac."""

        before = self._former
        self._offer(goals)
        if self._former != before:
            await self.keep()

    async def keep(self) -> bool:
        """Write them down, and have everybody know them then. Says whether the first worked."""

        written = await self._record.write()
        self._tell()
        return written

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while everything is erased, and then know nothing of them."""

        async with self._record.held():
            yield
            self._current, self._former = None, []
        self._tell()

    async def forget_before(self, moment: int) -> None:
        """Erase those that were said last before a moment. Raises if the disk cannot be written."""

        self._former = [goal for goal in self._former if goal.since >= moment]
        if self._current is not None and self._current.since < moment:
            self._current = None
        if not await self.keep():
            raise StorageError("the goals are still on the disk")

    def _tell(self) -> None:
        before, self._told = self._told, (self._current, tuple(self._former))
        if self._told != before:
            self._changed()

    def _offer(self, goals: Iterable[Goal]) -> None:
        """Have these among the former ones, each of them once, as it was said last."""

        latest: dict[str, Goal] = {}
        for goal in sorted([*goals, *self._former], key=lambda goal: goal.since, reverse=True):
            latest.setdefault(goal_key(goal.title), goal)
        self._former = [*latest.values()][:MOST]

    def _to_json(self) -> dict[str, Any]:
        now = self._current
        return {
            "goals": [{"title": g.title, "last_used_at": _written(g.since)} for g in self._former],
            "current": None if now is None else {"title": now.title, "since": _written(now.since)},
        }


def _former(kept: Mapping[str, Any]) -> list[Goal]:
    entries = kept.get("goals")
    read = [_goal(entry, "last_used_at") for entry in entries] if isinstance(entries, list) else []
    goals = sorted((goal for goal in read if goal), key=lambda goal: goal.since, reverse=True)
    return goals[:MOST]


def _goal(entry: object, when: str) -> Goal | None:
    """One goal, or nothing if this is none. Nobody but Cortex writes them down, but several
    versions of it have."""

    if not isinstance(entry, dict):
        return None
    title = " ".join(str(entry.get("title") or "").split())[:LONGEST]
    try:
        since = datetime.fromisoformat(str(entry.get(when)))
    except ValueError:
        return None
    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    return Goal(title, int(since.timestamp() * 1000)) if title else None


def _written(unix_ms: int) -> str:
    return datetime.fromtimestamp(unix_ms / 1000, UTC).isoformat()


__all__ = ["Goal", "Goals"]
