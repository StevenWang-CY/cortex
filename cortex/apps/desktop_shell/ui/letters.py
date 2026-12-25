"""The shapes of letters, as a font has them and yet each in one piece."""

from __future__ import annotations

from itertools import combinations, pairwise
from typing import Final

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainterPath, QPolygonF, QRawFont, QTransform

from cortex.apps.desktop_shell.theme.typeface import Face

_FINE: Final = 8
"""How many times larger a letter is while its parts are joined."""
_MOST: Final = 4096

_known: dict[tuple[Face, str, int], QPainterPath] = {}


def letter(face: Face, family: str, font: QRawFont, glyph: int) -> QPainterPath:
    """The outline of a glyph. ``family`` is that of ``font``, which stands in for the face
    where the face has no such letter."""

    key = (face, family, glyph)
    if key not in _known:
        if len(_known) >= _MOST:
            _known.clear()
        _known[key] = _joined(font.pathForGlyph(glyph))
    return _known[key]


def _joined(shape: QPainterPath) -> QPainterPath:
    """One shape out of the parts that lie over one another in a variable font.

    Where the edges of two parts coincide, each would darken the same pixels, and the "T"
    would have a dent where its stem begins. Qt makes straight lines of the curves while it
    joins them, so it does that at several times the size.
    """

    shape.setFillRule(Qt.FillRule.WindingFill)
    if not _overlaps(shape):
        return shape
    larger = QTransform.fromScale(_FINE, _FINE).map(shape)
    return QTransform.fromScale(1 / _FINE, 1 / _FINE).map(larger.simplified())


def _overlaps(shape: QPainterPath) -> bool:
    """Whether a letter has parts that may touch. Holes run round the other way."""

    contours = [(_area(contour), contour.boundingRect()) for contour in shape.toSubpathPolygons()]
    outside = max(contours, key=lambda contour: abs(contour[0]), default=(0.0, QRectF()))[0]
    parts = [box for area, box in contours if area * outside > 0]
    return any(one.intersects(other) for one, other in combinations(parts, 2))


def _area(contour: QPolygonF) -> float:
    """Negative if it runs round the other way."""

    points = [(point.x(), point.y()) for point in contour.toList()]
    return sum(x * next_y - next_x * y for (x, y), (next_x, next_y) in pairwise(points)) / 2
