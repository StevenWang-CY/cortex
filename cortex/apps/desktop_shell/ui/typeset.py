"""Words set in lines, drawn from the outlines of their letters.

Qt has macOS draw small letters as pictures, and macOS makes those a quarter
bolder than they are designed. Large letters it draws from their outlines. Left
to them, a title is heavier than the headline above it, and both are heavier than
the same words in the browser. Outlines have one weight at every size, by day and
by night. Lines stand as far apart as the design says, not as the font would like.
And large letters begin on the edge itself: the room that a font leaves before each letter is
nothing to see at the size of a text, and makes a headline stand beside everything below it.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Final, cast

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGlyphRun,
    QPainter,
    QPainterPath,
    QTextCharFormat,
    QTextLayout,
    QTextLine,
    QTextOption,
)

from cortex.apps.desktop_shell.theme.typeface import Face, han
from cortex.apps.desktop_shell.ui.letters import letter
from cortex.apps.desktop_shell.ui.phrases import (
    HAN,
    JOINER,
    held_together,
    with_keys_together,
    word_starts,
)

_ENDLESS: Final = 1_000_000.0
_MOST_EVEN: Final = 6
"""More lines than this are a paragraph, and nobody evens out a paragraph."""
_LEAST_LAST: Final = 1 / 3
"""Of the longest line, so much at least is the last one. Less of it would hang alone."""
_LARGE: Final = 24
"""Letters of so many pixels, and larger ones, stand on the edge."""
_SENTENCE: Final = re.compile(r"[.!?…][”’\"')]*\s+|[。！？][」』”]*")
"""The end of one, with what is between it and the next."""


@dataclass(frozen=True, slots=True)
class Block:
    """Words that have been set and only need to be drawn."""

    width: float
    height: int
    """Of the lines. The tails of the last one may hang below."""
    tail: int
    """How far they do."""
    lines: tuple[str, ...]
    ends: tuple[float, ...]
    """How far each line reaches."""
    cut: bool
    """There was no room for all of it; the last line ends in three dots."""
    pulled: float
    """How far the first line was pulled to the left, so that it begins on the edge."""
    _face: Face
    letters: tuple[tuple[QPainterPath, QPointF], ...]
    """Each by itself, and where it stands: Qt takes ten times as long for a line that is
    one single shape. The shapes belong to ``letters``, however many blocks have them."""
    _pictures: tuple[QGlyphRun, ...]
    """What has no outline: emoji. The system draws those."""

    def draw(
        self, painter: QPainter, x: float, y: float, colour: QColor, *,
        halo: QColor | None = None, underlined: bool = False,
    ) -> None:
        """Put the top left corner at a point. A halo keeps lines behind the words away."""

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(x, y)
        if halo is not None:
            pen = painter.pen()
            pen.setColor(halo)
            pen.setWidthF(5)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            for shape, at in self.letters:
                painter.translate(at)
                painter.strokePath(shape, pen)
                painter.translate(-at)
        for shape, at in self.letters:
            painter.translate(at)
            painter.fillPath(shape, colour)
            painter.translate(-at)
        painter.setPen(colour)
        for run in self._pictures:
            painter.drawGlyphRun(QPointF(0, 0), run)
        if underlined:
            for index, end in enumerate(self.ends):
                painter.fillRect(
                    QRectF(0, index * self._face.line + self._face.baseline + 3, end, 1), colour
                )
        painter.restore()


@lru_cache(maxsize=512)
def typeset(
    text: str, face: Face, width: float | None = None, *, most: int = 0, even: bool = False
) -> Block:
    """Set ``text`` in lines no longer than ``width``.

    ``most`` lines, if given; the rest gives way to three dots. The first of two lines ends
    with its sentence, if both are long enough then. ``even`` lines are about equally long, as in a
    headline, and end between two words in every language. So are the others, if a word or two would
    hang alone in the last one.
    """

    text = with_keys_together(_clean(text))
    if even:
        text = held_together(text)
    room = _ENDLESS if width is None else max(1.0, width)
    setting = _Setting(text, face)
    lines = setting.lines(room)
    cut = False
    if most and len(lines) > most:
        text, cut = _shorten(text, lines[most - 1], room, face, most)
        setting = _Setting(text, face)
        lines = setting.lines(room)
    elif len(lines) > 1:
        lines = setting.well_broken(len(lines), room, even=even)
    return setting.block(lines, cut=cut)


def natural_width(text: str, face: Face) -> float:
    """How wide their place has to be so that nothing makes the words break."""

    whole = typeset(text, face)
    return whole.width + whole.pulled


class _Setting:
    """One text on its way into lines."""

    def __init__(self, text: str, face: Face) -> None:
        self._text = text
        self._face = face
        self._layout = QTextLayout(text.replace("\n", "\u2028"), face.font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self._layout.setTextOption(option)
        if formats := han_in(text, face):
            self._layout.setFormats(formats)

    def lines(self, room: float, together: int | None = None) -> list[QTextLine]:
        """Break the text. ``together`` is where a new line has to begin at the latest.
        The lines of an earlier call are gone."""

        found: list[QTextLine] = []
        self._layout.beginLayout()
        while (line := self._layout.createLine()).isValid():
            line.setLineWidth(room)
            if together is not None and line.textStart() < together < _end(line):
                line.setLineWidth(max(1.0, _across(line, together) + 0.5))
            top = len(found) * self._face.line + self._face.baseline - line.ascent()
            line.setPosition(QPointF(0, top))
            found.append(line)
        self._layout.endLayout()
        return found

    def well_broken(self, count: int, room: float, *, even: bool) -> list[QTextLine]:
        """So many lines, as few as there can be, and none that begins or ends at a bad place."""

        flows = "\n" not in self._text
        if flows and count == 2 and (place := self.sentence(room)) is not None:
            return self.lines(room, together=place)
        lines = self.lines(room)
        if flows and count <= _MOST_EVEN and (even or self.hangs(lines)):
            return self.lines(self.narrowest(room, count))
        if (place := self.last_words(lines)) is None:
            return lines
        lines = self.lines(room, together=place)
        return lines if len(lines) == count else self.lines(room)

    def whole_letters(self, count: int) -> int:
        """No more than so many units, and no letter without its accent."""

        return self._layout.previousCursorPosition(count + 1)

    def narrowest(self, room: float, count: int) -> float:
        """The least width that still makes this many lines."""

        low, high = max(line.naturalTextWidth() for line in self.lines(room)) / 2, room
        while high - low > 1:
            middle = (low + high) / 2
            if len(self.lines(middle)) > count:
                low = middle
            else:
                high = middle
        return high

    def hangs(self, lines: list[QTextLine]) -> bool:
        """The last line is so short that it belongs to nothing. In Chinese and Japanese, where a
        line may end after any letter, a word is enough."""

        *_, longest = sorted(line.naturalTextWidth() for line in lines)
        return not HAN.search(self._text) and lines[-1].naturalTextWidth() < _LEAST_LAST * longest

    def sentence(self, room: float) -> int | None:
        """Where to break so that the first of two lines ends with a sentence. Of several places it
        is the one that makes them most alike, and there is none if one would hang alone."""

        found: list[tuple[float, int]] = []
        for end in _SENTENCE.finditer(self._text):
            place = _units(self._text[: end.end()])
            lines = self.lines(room, together=place)
            if len(lines) == 2 and lines[1].textStart() == place:
                short, long = sorted(line.naturalTextWidth() for line in lines)
                found.append((short / long, place))
        alike, best = max(found, default=(0.0, 0))
        return best if alike >= _LEAST_LAST else None

    def last_words(self, lines: list[QTextLine]) -> int | None:
        """Where to break so that the last line has two words, if it has only one: in a paragraph,
        and in Chinese and Japanese, where a word is enough and a single letter is not.
        """

        before, last = lines[-2], lines[-1]
        said = _slice(self._text, before.textStart(), _end(before)).rstrip()
        alone = _slice(self._text, last.textStart(), _end(last)).strip()
        if HAN.search(alone):
            if JOINER in self._text or sum(letter.isalnum() for letter in alone) > 1:
                return None
            starts = [at for at in word_starts(said + alone) if 0 < at < len(said)]
            return before.textStart() + _units(said[: max(starts)]) if starts else None
        if " " in alone or said.count(" ") < 2:
            return None
        return before.textStart() + _units(said[: said.rindex(" ") + 1])

    def block(self, lines: list[QTextLine], *, cut: bool) -> Block:
        letters: list[tuple[QPainterPath, QPointF]] = []
        pictures: list[QGlyphRun] = []
        for run in self._layout.glyphRuns():
            font = run.rawFont()
            family = font.familyName()
            for glyph, at in zip(run.glyphIndexes(), run.positions(), strict=True):
                shape = letter(self._face, family, font, glyph)
                if not shape.isEmpty():
                    letters.append((shape, at))
                elif not font.boundingRect(glyph).isEmpty():
                    pictures.append(run)
                    break
        pulled: dict[float, float] = {}
        if self._face.size >= _LARGE and not pictures:
            for shape, at in letters:
                pulled[at.y()] = min(pulled.get(at.y(), _ENDLESS), at.x() + shape.boundingRect().left())
            letters = [(shape, at - QPointF(pulled[at.y()], 0)) for shape, at in letters]
        ends = tuple(line.naturalTextWidth() - pulled.get(line.y() + line.ascent(), 0.0) for line in lines)
        height = max(1, len(lines)) * self._face.line
        boxes = [shape.boundingRect().translated(at) for shape, at in letters]
        return Block(
            # An "f" at the end leans out of its place.
            width=max(0.0, *ends, *(box.right() for box in boxes)) if ends else 0.0,
            height=height,
            tail=max(0, math.ceil(max((box.bottom() for box in boxes), default=0.0) - height)),
            lines=tuple(
                _slice(self._text, line.textStart(), _end(line)).replace(JOINER, "").strip()
                for line in lines
            ),
            ends=ends, cut=cut, pulled=next(iter(pulled.values()), 0.0), _face=self._face,
            letters=tuple(letters), _pictures=tuple(pictures),
        )


def _shorten(text: str, last: QTextLine, room: float, face: Face, most: int) -> tuple[str, bool]:
    """As much of the text as finds room in ``most`` lines, with three dots at the end.

    ``last`` is the last line there is room for. What follows it goes on without its
    line breaks, and then all of it may fit. Also says whether something is missing.
    """

    start = last.textStart()
    whole = _slice(text, 0, start) + " ".join(_slice(text, start, _units(text)).split())

    def fits(text: str) -> bool:
        return len(_Setting(text, face).lines(room)) <= most

    def kept(count: int) -> str:
        return _slice(whole, 0, count).rstrip(f" ,;:{JOINER}")

    if fits(whole):
        return whole, False
    low, high = 0, _units(whole)
    while high - low > 1:
        middle = (low + high) // 2
        if fits(f"{kept(middle)}…"):
            low = middle
        else:
            high = middle
    words = kept(_Setting(whole, face).whole_letters(low))
    before, space, _ = words.rpartition(" ")
    if most > 1 and space and _units(before) > start and whole[len(words) :][:1].strip():
        words = before.rstrip(" ,;:")
    return f"{words}…", True


def han_in(text: str, face: Face, *, typing: bool = False) -> list[QTextLayout.FormatRange]:
    """Where a text in the voice has Chinese or Japanese, and the font for it.

    The system's own face has letters for them, and the system chooses them well.
    """

    formats: list[QTextLayout.FormatRange] = []
    if face.kind != "voice":
        return formats
    for match in HAN.finditer(text):
        part = QTextLayout.FormatRange()
        part.start = _units(text[: match.start()])
        part.length = _units(match.group())
        look = QTextCharFormat()
        look.setFont(han(face, typing=typing))
        part.format = look
        formats.append(part)
    return formats


def _clean(text: str) -> str:
    """Without what nobody sees and everybody counts differently.

    That is half an emoji, where a program has cut a title after so many units, and the
    mark that some files begin with.
    """

    whole = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")
    return whole.replace("\r\n", "\n").replace("\ufeff", "")


# Qt counts a text in units of sixteen bits. An emoji is two of them.


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _slice(text: str, start: int, end: int) -> str:
    return text.encode("utf-16-le")[2 * start : 2 * end].decode("utf-16-le", "ignore")


def _end(line: QTextLine) -> int:
    return line.textStart() + line.textLength()


def _across(line: QTextLine, position: int) -> float:
    across, _ = cast("tuple[float, int]", line.cursorToX(position))
    return across
