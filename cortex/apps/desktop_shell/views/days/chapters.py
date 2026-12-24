"""What a day was made of: times at the left, goals beside them, and under each what happened."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

from PySide6.QtCore import QPointF, QSize
from PySide6.QtGui import QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QLabel

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import HAIR
from cortex.apps.desktop_shell.theme.palette import Ink, ground_of, palette_of
from cortex.apps.desktop_shell.theme.typeface import Face, face
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.typeset import Block, natural_width, typeset
from cortex.apps.desktop_shell.views.days.drawing import NAME_AND_LINE
from cortex.apps.desktop_shell.views.days.story import Chapter, Moment, Stay

_TIME: Final = face("row")
_SAID: Final = face("body")
_AT: Final = face("hour")
_RULE: Final = 1
_AIR: Final = 11
_DASH: Final = "–"
_AROUND_DASH: Final = 5
_AFTER_AT: Final = 10
_WIDEST: Final = 440
"""A line longer than this makes the eye lose its place."""
_RING: Final = 3.2
"""As in the timetable of a window."""
_BEFORE: Final = 12
"""How far before the words the ring stands."""


@dataclass(frozen=True, slots=True)
class Measure:
    """Where the columns stand. All chapters of a day have the same."""

    dash: float
    """Where the beginnings end, so that figures stand under figures. With "am" and "pm" there
    is no such place, and each beginning has its own."""
    words: float
    """The goal, and everything under it."""
    at: float
    """How wide the times of the moments are."""

    @classmethod
    def of(cls, chapters: Sequence[Chapter]) -> Measure:
        stays = [stay for chapter in chapters for stay in chapter.stays]
        figures = all(stay.start.replace(":", "").isdecimal() for stay in stays)
        dash = max((natural_width(stay.start, _TIME) for stay in stays), default=0.0) if figures else 0.0
        times = max((
            max(dash, natural_width(stay.start, _TIME)) + natural_width(stay.end, _TIME) for stay in stays
        ), default=0.0) + natural_width(_DASH, _TIME) + 2 * _AROUND_DASH
        at = max((natural_width(one.at, _AT) for stay in stays for one in stay.moments), default=0.0)
        # Where the lines of the list begin, unless the times need more.
        return cls(dash, max(NAME_AND_LINE, math.ceil(times) + 2 * _BEFORE), at)


class Chapters(Group):
    """What stays the same is not touched when a report comes once more."""

    def __init__(self) -> None:
        super().__init__("What the day was made of")
        self._column = Column(self)
        self._told: tuple[Chapter, ...] = ()
        self.parts: list[Part] = []
        self.hide()

    def tell(self, chapters: tuple[Chapter, ...]) -> None:
        if chapters == self._told:
            return
        self._told, measure = chapters, Measure.of(chapters)
        wanted = [(chapter, measure, index == 0) for index, chapter in enumerate(chapters)]
        kept = {part.shows: part for part in self.parts}
        self.parts = [kept.pop(one) if one in kept else Part(*one) for one in wanted]
        for gone in kept.values():
            gone.hide()
            gone.deleteLater()
        self._column.set_parts(self.parts)
        present(self, bool(chapters))


@dataclass(frozen=True, slots=True)
class _Words:
    """Some words at their place."""

    block: Block
    x: float
    y: float
    ink: Ink


@dataclass(slots=True)
class _Setting:
    """A chapter at one width: all its words, the middle of each ring, and how high it is."""

    words: list[_Words] = field(default_factory=list)
    rings: list[QPointF] = field(default_factory=list)
    height: int = 0


class Part(QLabel):
    """One chapter. A label underneath, so that macOS reads it out."""

    def __init__(self, chapter: Chapter, measure: Measure, first: bool) -> None:
        super().__init__()
        self.shows: Final = (chapter, measure, first)
        self._chapter, self._measure, self._first = chapter, measure, first
        self.setAccessibleName(chapter.spoken)

    # -- layout -------------------------------------------------------------

    def _set_at(self, width: int) -> _Setting:
        """Every stay begins on a line of its own. The goal stands beside the first of them."""

        found, y = _Setting(), _RULE + _AIR
        beside = _TIME.baseline - _SAID.baseline
        for index, stay in enumerate(self._chapter.stays):
            found.words += self._times(stay, y)
            below = y
            if index == 0:
                title = self._title(width, y if self._chapter.goal else y + beside)
                found.words.append(title)
                below += max(_TIME.line, title.block.height)
            for moment in stay.moments:
                # Small words that stand on one line with a time have its baseline.
                below += HAIR if below > y else beside
                below = self._add(found, moment, width, below)
            y = max(y + _TIME.line, below + HAIR if stay.moments else below)
        found.height = y + _AIR
        return found

    def _times(self, stay: Stay, y: int) -> list[_Words]:
        start, dash, end = typeset(stay.start, _TIME), typeset(_DASH, _TIME), typeset(stay.end, _TIME)
        at = max(self._measure.dash, start.width)
        return [
            _Words(start, at - start.width, y, "ink"),
            _Words(dash, at + _AROUND_DASH, y, "ink_3"),
            _Words(end, at + dash.width + 2 * _AROUND_DASH, y, "ink"),
        ]

    def _title(self, width: int, y: int) -> _Words:
        words, chapter = self._measure.words, self._chapter
        if chapter.goal:
            return _Words(self._broken(chapter.goal, _TIME, width), words, y, "ink")
        return _Words(self._broken(chapter.note, _SAID, width), words, y, "ink_3")

    def _add(self, found: _Setting, moment: Moment, width: int, y: int) -> int:
        """Put a moment at this height, and say where the next one may stand."""

        words, aside = self._measure.words, 0.0
        if moment.at:
            at, aside = typeset(moment.at, _AT), self._measure.at + _AFTER_AT
            x = words + self._measure.at - at.width
            found.words.append(_Words(at, x, y + _SAID.baseline - _AT.baseline, "ink_3"))
        text = self._broken(moment.text, _SAID, width, aside)
        found.words.append(_Words(text, words + aside, y, "ink_2"))
        if moment.spoke:
            found.rings.append(QPointF(words - _BEFORE, y + _SAID.line / 2))
        return y + text.height

    def _broken(self, text: str, how: Face, width: int, aside: float = 0.0) -> Block:
        room = min(_WIDEST, width - self._measure.words) - aside
        return typeset(text, how, max(1.0, room))

    @called_by_qt
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    @called_by_qt
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._set_at(width).height

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        width = math.ceil(self._measure.words) + _WIDEST
        return QSize(width, self.heightForWidth(width))

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(math.ceil(self._measure.words) + 8 * _TIME.size, _RULE + 2 * _AIR + _TIME.line)

    # -- drawing ------------------------------------------------------------

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, setting = palette_of(self), self._set_at(self.width())
        with QPainter(self) as painter:
            painter.fillRect(0, 0, self.width(), _RULE, palette.rule if self._first else palette.rule_2)
            for one in setting.words:
                one.block.draw(painter, one.x, one.y, palette.of(one.ink))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(palette.ink, _RING * 0.42))
            painter.setBrush(ground_of(self))
            for middle in setting.rings:
                painter.drawEllipse(middle, _RING, _RING)


__all__ = ["Chapters", "Measure", "Part"]
