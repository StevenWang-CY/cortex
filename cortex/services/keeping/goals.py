"""What the person works on today, and what they have worked on before.

A goal is a line in their own words. It holds until they change it, and at the latest
until the day is over: nobody is told in the morning what they wanted yesterday. Their
former goals are offered again, the latest first.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.utils.atomic_write import atomic_write_json
from cortex.link.shared import goal_key
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import Calendar

logger = logging.getLogger(__name__)

FILE = "goals.json"
"""In the folder for settings, where every version has kept them."""
MOST = 50
LONGEST = 200
"""Characters. A goal is a line, not a page."""


@dataclass(frozen=True, slots=True)
class Goal:
    title: str
    since: int
    """Since when it is the goal, or when it was last. Unix milliseconds."""


class Goals:
    """Keeps them in one file. ``changed`` is called when there is another goal."""

    def __init__(
        self,
        path: Path,
        clock: Clock,
        calendar: Callable[[], Calendar],
        changed: Callable[[], None],
    ) -> None:
        self._path = path
        self._clock = clock
        self._calendar = calendar
        self._changed = changed
        kept = _read(path)
        self._former = _former(kept)
        self._current = _current(kept)

    @property
    def current(self) -> Goal | None:
        """The goal of today, if there is one."""

        if self._current is None:
            return None
        calendar = self._calendar()
        today = day_of(self._clock.unix_ms(), calendar)
        return self._current if day_of(self._current.since, calendar) == today else None

    @property
    def title(self) -> str:
        """The same in one word: the empty one if there is none."""

        goal = self.current
        return goal.title if goal else ""

    def recent(self) -> list[str]:
        """Titles, the latest first."""

        return [goal.title for goal in self._former]

    def set(self, title: str) -> None:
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
            others = [goal for goal in self._former if goal_key(goal.title) != goal_key(title)]
            self._former = [Goal(title, now), *others][:MOST]
        self._keep()
        if self._current != before:
            self._changed()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Once everything else is erased, erase these too."""

        yield
        self._current, self._former = None, []
        self._path.unlink(missing_ok=True)
        self._changed()

    def _keep(self) -> None:
        kept: dict[str, Any] = {
            "version": 1,
            "goals": [{"title": g.title, "last_used_at": _written(g.since)} for g in self._former],
            "current": None,
        }
        if self._current is not None:
            kept["current"] = {
                "title": self._current.title, "since": _written(self._current.since)
            }  # fmt: skip
        try:
            atomic_write_json(self._path, kept)
        except OSError as error:
            logger.warning("The goals could not be written down: %s", error)


def _read(path: Path) -> Mapping[str, Any]:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        logger.warning("The goals cannot be read: %s", error)
        return {}
    return kept if isinstance(kept, dict) else {}


def _former(kept: Mapping[str, Any]) -> list[Goal]:
    entries = kept.get("goals")
    read = [_goal(entry, "last_used_at") for entry in entries] if isinstance(entries, list) else []
    goals = sorted((goal for goal in read if goal), key=lambda goal: goal.since, reverse=True)
    return goals[:MOST]


def _current(kept: Mapping[str, Any]) -> Goal | None:
    return _goal(kept.get("current"), "since")


def _goal(entry: object, when: str) -> Goal | None:
    """One goal, or nothing if this is none. Nobody but Cortex writes this file, but
    several versions of it have."""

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


__all__ = ["FILE", "Goal", "Goals"]
