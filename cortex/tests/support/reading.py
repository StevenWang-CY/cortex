"""Read a window the way a person does: from the picture.

Every word a part shows is drawn by ``Block.draw``. While the window is drawn,
the places are written down, and then the picture is compared with the letters
that should be there. What a part believes to show does not count. Words under
another part, words in the colour of their ground and words that reach out of the
window are not read.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from cortex.apps.desktop_shell.ui.layer import Layer
from cortex.apps.desktop_shell.ui.typeset import Block

_AIR = 4
"""Room around the letters in their own picture: some lean out of their place."""
_OVERLAP = 60
"""How much of a page is still there after scrolling on. No line is higher."""
_ENOUGH = 60
"""So many pixels of ink make a judgement. At the edge of a page only a sliver may show."""
_ENDLESS = 1_000_000


@dataclass(frozen=True, slots=True)
class Read:
    """Some words of one part, as they stand in the picture."""

    part: QWidget
    words: str
    box: QRect
    """Around their ink, in the part."""
    whole: bool
    """All of it can be brought into view."""
    clear: float
    """How much of what is seen there is explained by these letters. 1: nothing else is."""
    contrast: float
    """Of the letters against what is directly around them. 0: they never were there."""


@dataclass(frozen=True, slots=True)
class _Note:
    part: QWidget
    block: Block
    at: QPointF
    how: dict[str, Any]


class _Painting(QObject):
    """Which widget is being painted."""

    part: QWidget

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() is QEvent.Type.Paint and isinstance(watched, QWidget):
            self.part = watched
        return False


@contextmanager
def _noting() -> Iterator[list[_Note]]:
    """Everything that is written while this runs, also into pictures that are kept."""

    notes: list[_Note] = []
    running = QApplication.instance()
    assert running is not None
    painting, draw, kept = _Painting(), Block.draw, Layer.picture

    def note(block: Block, painter: QPainter, x: float, y: float, colour: QColor, **how: Any) -> None:
        notes.append(_Note(painting.part, block, painter.worldTransform().map(QPointF(x, y)), how))
        draw(block, painter, x, y, colour, **how)

    def afresh(layer: Layer) -> Any:
        layer.forget()
        return kept(layer)

    blocks: Any = Block
    layers: Any = Layer
    running.installEventFilter(painting)
    blocks.draw, layers.picture = note, afresh
    try:
        yield notes
    finally:
        blocks.draw, layers.picture = draw, kept
        running.removeEventFilter(painting)


def read(root: QWidget) -> list[Read]:
    """All words in a window. What is too long for it is scrolled through, as a person would."""

    bars = [area.verticalScrollBar() for area in root.findChildren(QScrollArea) if area.isVisibleTo(root)]
    before = [bar.value() for bar in bars]
    found: dict[_Key, Read] = {}
    step = 0
    while True:
        for bar in bars:
            bar.setValue(step * max(20, bar.pageStep() - _OVERLAP))
        for key, seen in _look(root).items():
            found[key] = _both(found[key], seen) if key in found else seen
        if all(bar.value() == bar.maximum() for bar in bars):
            break
        step += 1
    for bar, value in zip(bars, before, strict=True):
        bar.setValue(value)
    return list(found.values())


def _both(one: Read, other: Read) -> Read:
    """The same words at two moments. At each only a piece may be there, and that has to be clear."""

    if not one.contrast or not other.contrast:
        return one if one.contrast else other
    return replace(
        other, clear=min(one.clear, other.clear), contrast=min(one.contrast, other.contrast)
    )


_Key = tuple[int, float, float, tuple[str, ...]]
"""The part, the place in it, and the words. A list that draws only the rows in sight has
others at the same place after it was scrolled."""


def _look(root: QWidget) -> dict[_Key, Read]:
    with _noting() as notes:
        image = root.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    shown = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)[:, :, :3]
    return {
        (id(note.part), note.at.x(), note.at.y(), note.block.lines): _judge(note, root, shown.astype(float))
        for note in notes if note.block.letters
    }


def _judge(note: _Note, root: QWidget, shown: np.ndarray) -> Read:
    """Compare one block with the picture of the window, as far as it is there now."""

    part, block = note.part, note.block
    left, top = int(np.floor(note.at.x())) - _AIR, int(np.floor(note.at.y())) - _AIR
    letters = _alone(note, left, top)
    rows, columns = np.nonzero(letters > 0.3)
    box = QRect(
        QPoint(left + int(columns.min()), top + int(rows.min())),
        QPoint(left + int(columns.max()), top + int(rows.max())),
    )
    at = part.mapTo(root, QPoint(0, 0))
    now, ever = _rooms_of(part, root)
    whole = ever.adjusted(-1, -1, 1, 1).contains(box.translated(at))
    clear, contrast = 0.0, 0.0
    high, wide = letters.shape
    # The outermost pixels are the edge of a sheet, and words that scroll go across it.
    there = QRect(at + QPoint(left, top), QSize(wide, high)) & now & root.rect().adjusted(1, 1, -1, -1)
    x, y = there.left() - at.x() - left, there.top() - at.y() - top
    piece = letters[max(0, y) : max(0, y + there.height()), max(0, x) : max(0, x + there.width())]
    if piece.sum() >= min(_ENOUGH, letters.sum() / 2):
        clear, contrast = _compare(
            piece, shown[there.top() : there.bottom() + 1, there.left() : there.right() + 1]
        )
    return Read(part, " ".join(block.lines), box, whole, clear, contrast)


def _alone(note: _Note, left: int, top: int) -> np.ndarray:
    """How much of each pixel the letters cover, from 0 to 1, drawn by themselves.

    Without emoji: the system draws those, in colours of their own.
    """

    block = replace(note.block, _pictures=())
    image = QImage(
        int(block.width) + 2 * _AIR + 2, block.height + block.tail + 2 * _AIR + 2, QImage.Format.Format_RGB32
    )
    image.fill(Qt.GlobalColor.white)
    how = {key: value for key, value in note.how.items() if key != "halo"}
    with QPainter(image) as painter:
        block.draw(painter, note.at.x() - left, note.at.y() - top, QColor("black"), **how)
    green = np.frombuffer(image.constBits(), np.uint32).reshape(image.height(), image.width()) >> 8 & 0xFF
    return 1 - green.astype(float) / 255


def _rooms_of(part: QWidget, root: QWidget) -> tuple[QRect, QRect]:
    """The piece of the window in which this part can be seen now, and at some time.

    What lies above or below the edge of a page can be brought there. What lies beside
    it cannot.
    """

    now = part.rect().translated(part.mapTo(root, QPoint(0, 0)))
    ever, at, scrolls = QRect(now), part, False
    while at is not root and (above := at.parentWidget()) is not None:
        scrolls = scrolls or isinstance(above.parentWidget(), QScrollArea)
        piece = above.rect().translated(above.mapTo(root, QPoint(0, 0)))
        now = now & piece
        ever = ever & (piece.adjusted(0, -_ENDLESS, 0, _ENDLESS) if scrolls else piece)
        at = above
    return now, ever


def _compare(letters: np.ndarray, shown: np.ndarray) -> tuple[float, float]:
    """The ground and the ink that explain best what is seen, and how well they do.

    Each pixel should be so much ink and so much ground as the letters cover of it.
    Only letters and what touches them are looked at: a line may run behind words.
    """

    ink = letters > 0.05
    near = ink.copy()
    for axis in (0, 1):
        for step in (-1, 1):
            near |= np.roll(ink, step, axis)
    covered, colours = letters[near], shown[near]
    middle, usual = covered.mean(), colours.mean(axis=0)
    spread = float(((covered - middle) ** 2).mean())
    slope = ((covered - middle)[:, None] * (colours - usual)).mean(axis=0) / max(spread, 1e-9)
    ground = usual - slope * middle
    rest = float(((colours - ground - covered[:, None] * slope) ** 2).sum())
    whole = float(((colours - usual) ** 2).sum())
    clear = 1 - rest / whole if whole > 1 else 0.0
    return clear, contrast_of(ground + slope, ground)


def contrast_of(one: np.ndarray, other: np.ndarray) -> float:
    """Between two colours given as blue, green, red from 0 to 255."""

    def light(colour: np.ndarray) -> float:
        parts = np.clip(colour, 0, 255) / 255
        linear = np.where(parts <= 0.04045, parts / 12.92, ((parts + 0.055) / 1.055) ** 2.4)
        return float(linear @ np.array([0.0722, 0.7152, 0.2126]))

    low, high = sorted((light(one), light(other)))
    return (high + 0.05) / (low + 0.05)


__all__ = ["Read", "contrast_of", "read"]
