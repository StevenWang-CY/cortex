"""Where somebody has been in the last hours, so that they can begin there tomorrow.

A file in the editor is a place, and so is a page whose address the browser has told. They are kept
in memory only, and for three hours. Most of what somebody has in front of them is none: a tab says
which site it shows and no more, and a program says nothing.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any, Protocol

from pydantic import ValidationError

from cortex.application.clock import Clock
from cortex.libs.schemas.context import FileInFront, InFront, TabInfo
from cortex.libs.schemas.intervention import SuggestedAction
from cortex.services.estimate.fronts import ABSENCE
from cortex.services.keeping.rows import Page
from cortex.services.presentation.words import HOUR_MS

LATELY = 3 * HOUR_MS
STAYED = 30_000
"""Milliseconds. Whatever was in front for less somebody has only passed by."""
_LONGEST = 160


@dataclass(frozen=True, slots=True)
class Place:
    """A file or a page, and how to get there again."""

    name: str
    """'parser.py', or the title of a page."""
    path: str = ""
    """Within its repository, or as the editor calls it if it is in none."""
    repository: str = ""
    line: int = 1
    url: str = ""

    @property
    def title(self) -> str:
        return f"{self.name}, line {self.line}" if self.path else self.name

    @property
    def id(self) -> str:
        """Names exactly what is shown. After a change it is another row."""

        shown = "\n".join((self.title, self.repository, self.path, self.url))
        return hashlib.sha256(shown.encode()).hexdigest()[:16]

    @property
    def step(self) -> SuggestedAction | None:
        """To go there, or ``None`` if nobody can be led there."""

        action: dict[str, Any]
        if self.url:
            action = {"action_type": "open_url", "target": self.url}
        elif self.repository:
            where = {"repository": self.repository, "path": self.path, "line": self.line}
            action = {"action_type": "open_workspace_file", "target": self.path, "metadata": where}
        else:
            action = {"action_type": "resume_last_active_file", "target": f"{self.path}:{self.line}"}
        try:
            return SuggestedAction.model_validate({**action, "label": self.title[:_LONGEST]})
        except ValidationError:
            return None

    def is_the_same(self, other: Place) -> bool:
        """Whether it is this file or page, at whatever line."""

        return (self.repository, self.path, self.url) == (other.repository, other.path, other.url)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


class Span(Protocol):
    """A stretch of time in Unix milliseconds."""

    @property
    def start_ms(self) -> int: ...
    @property
    def end_ms(self) -> int: ...


@dataclass(slots=True)
class _Visit:
    start: int
    end: int
    shown: FileInFront | TabInfo
    line: int = 1

    @property
    def name(self) -> tuple[str, str]:
        shown = self.shown
        return ("", shown.page) if isinstance(shown, TabInfo) else (shown.repository, shown.path)


class Places:
    """``known`` finds the page of a tab among those whose address a browser has told."""

    def __init__(self, clock: Clock, known: Callable[[TabInfo], Page | None]) -> None:
        self._clock = clock
        self._known = known
        self._visits: list[_Visit] = []
        self._there = False
        """The last of them is in front now."""

    # -- what happens ------------------------------------------------------

    def turn(self, word: InFront | None) -> None:
        """This is in front from now on. ``None`` is something nobody can be led back to."""

        now, shown = self._clock.unix_ms(), None if word is None else word.file or word.tab
        self.here()
        self._there = shown is not None
        if shown is None:
            return
        visit = _Visit(now, now, shown)
        if self._visits and self._visits[-1].name == visit.name and self._visits[-1].end == now:
            return
        before = next((one for one in reversed(self._visits) if one.name == visit.name), None)
        visit.line = before.line if before is not None else 1
        since = now - LATELY
        self._visits = [*(one for one in self._visits if since < one.end <= now), visit]

    def here(self) -> None:
        """Somebody is still with what is in front. Whoever finds it there in the morning has only
        just come to it."""

        if self._is_with_the_last():
            self._visits[-1].end = max(self._visits[-1].end, self._clock.unix_ms())
        elif self._there:
            now, last = self._clock.unix_ms(), self._visits[-1]
            self._visits.append(_Visit(now, now, last.shown, last.line))

    def reads(self, path: str, line: int) -> None:
        """This line is in the middle of the window. ``path`` is the whole one."""

        shown = self._visits[-1].shown if self._there else None
        if isinstance(shown, FileInFront) and f"/{path}".endswith(f"/{shown.path.lstrip('/')}"):
            self._visits[-1].line = line

    def forget(self) -> None:
        self._visits.clear()
        self._there = False

    # -- questions ---------------------------------------------------------

    @property
    def now(self) -> Place | None:
        """Where they are, if that is a place and they have stayed."""

        if not self._is_with_the_last() or self._stayed(self._visits[-1:]) < STAYED:
            return None
        return self._place(self._visits[-1])

    def last(self, pieces: Callable[[int, int], Iterable[Span]]) -> Place | None:
        """Where the longest piece of the last three hours was, or else where they were last.
        ``pieces`` tells the pieces of time with one thing between two moments."""

        there = self._stays()
        if not there:
            return None
        until = there[-1].end
        spans = pieces(until - LATELY, until + 1)
        longest = max(spans, key=lambda span: span.end_ms - span.start_ms, default=None)
        within = None if longest is None else self.within(longest)
        if within is not None:
            return within
        return next((place for v in reversed(there) if (place := self._place(v)) is not None), None)

    def within(self, piece: Span) -> Place | None:
        """Where they were in this time with one thing: at the last file, and a page is it only if
        there was no file."""

        there = [v for v in self._stays() if v.end > piece.start_ms and v.start < piece.end_ms]
        files = [visit for visit in there if isinstance(visit.shown, FileInFront)]
        for visit in (*reversed(files), *reversed(there)):
            if (place := self._place(visit)) is not None:
                return place
        return None

    # -- inside ------------------------------------------------------------

    def _is_with_the_last(self) -> bool:
        """It is in front, and somebody was there a few minutes ago."""

        return self._there and self._clock.unix_ms() - self._visits[-1].end < ABSENCE * 1000

    def _stays(self) -> list[_Visit]:
        """Without whatever somebody has only passed by."""

        return [visit for visit in self._visits if self._stayed(self._at(visit)) >= STAYED]

    def _at(self, visit: _Visit) -> Sequence[_Visit]:
        return [one for one in self._visits if one.name == visit.name]

    @staticmethod
    def _stayed(visits: Iterable[_Visit]) -> int:
        return sum(visit.end - visit.start for visit in visits)

    def _place(self, visit: _Visit) -> Place | None:
        shown = visit.shown
        if isinstance(shown, FileInFront):
            name = shown.path.replace("\\", "/").rsplit("/", 1)[-1]
            line = self._at(visit)[-1].line
            place = Place(name, shown.path, shown.repository, max(1, line))
        elif (page := self._known(shown)) is not None:
            place = Place(page.title, url=page.url)
        else:
            return None
        return place if place.step is not None else None


def place_of(kept: dict[str, Any]) -> Place:
    return replace(Place(""), **kept)


__all__ = ["LATELY", "Place", "Places", "place_of"]
