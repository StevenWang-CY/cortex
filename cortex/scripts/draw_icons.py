"""Draw the icons of every product from the one mark: two lines, and somebody changing over.

Usage::

    python -m cortex.scripts.draw_icons          # on a Mac, which packs the app icon

Written below ``cortex/assets``:

``cortex.icns``        the app, on the grid of macOS: 824 of 1024, rounded like all others, a shadow
``logo.svg``           the same without a shadow
``banner.svg``         mark and name, for the head of a page, by day and by night
``icons/menu*.png``    the menu bar. Black and transparent; macOS colours it. ``paused`` stands still
``icons/browser/``     16, 32, 48 and 128 pixels, transparent around the tile; two to wear while paused
``icons/editor/``      one colour, 24 by 24, for the bar at the side of the editor

Small pictures have fewer and heavier lines, so each size is drawn for itself.
"""

from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QTransform

from cortex.apps.desktop_shell.font_assets import install_application_fonts
from cortex.apps.desktop_shell.theme.palette import DAY, NIGHT
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui import mark
from cortex.apps.desktop_shell.ui.typeset import typeset

ASSETS: Final = Path(__file__).resolve().parents[1] / "assets"

# -- the tile ---------------------------------------------------------------

GRID: Final = 1024
BODY: Final = 824
"""What macOS gives an icon of its canvas of 1024. The rest is for the shadow."""
_CORNER: Final = 185.4
_MIDDLE: Final = GRID / 2
_CHANGES: Final = 456
"""Where the stroke is half way from one lane to the other."""
_LEAN: Final = 84 / 128
_NOW: Final = 701
_LANE: Final = NIGHT.lane


@dataclass(frozen=True, slots=True)
class Lines:
    """How far the lanes are from the middle, and how thick everything is."""

    apart: float
    lane: float
    marker: float
    stroke: float

    @property
    def upper(self) -> float:
        return _MIDDLE - self.apart

    @property
    def lower(self) -> float:
        return _MIDDLE + self.apart

    @property
    def leaves(self) -> float:
        return _CHANGES - _LEAN * self.apart

    @property
    def arrives(self) -> float:
        return _CHANGES + _LEAN * self.apart


def lines_for(pixels: int) -> Lines:
    if pixels <= 20:
        return Lines(160, 0, 128, 120)
    if pixels <= 40:
        return Lines(160, 0, 120, 112)
    if pixels <= 80:
        return Lines(128, 16, 92, 84)
    return Lines(128, 9, 74, 68)


def tile() -> QPainterPath:
    """The rounded square of macOS: its corners begin early and have no edge where they begin."""

    r, low, high = _CORNER, (GRID - BODY) / 2, (GRID + BODY) / 2
    corner = (
        ((1.528665, 0), None),
        ((0.63149379, 0.07491139), ((1.08849296, 0), (0.86840694, 0))),
        ((0.07491139, 0.63149379), ((0.37282383, 0.16905956), (0.16905956, 0.37282383))),
        ((0, 1.528665), ((0, 0.86840694), (0, 1.08849296))),
    )
    places: list[Callable[[float, float], QPointF]] = [
        lambda x, y: QPointF(high - x * r, low + y * r),
        lambda x, y: QPointF(high - y * r, high - x * r),
        lambda x, y: QPointF(low + x * r, high - y * r),
        lambda x, y: QPointF(low + y * r, low + x * r),
    ]
    path = QPainterPath(places[0](*corner[0][0]))
    for place in places:
        for end, bends in corner:
            if bends is None:
                path.lineTo(place(*end))
            else:
                path.cubicTo(place(*bends[0]), place(*bends[1]), place(*end))
    path.closeSubpath()
    return path


@dataclass(frozen=True, slots=True)
class Fit:
    """The grid, ``body`` pixels wide in the middle of ``pixels``, with every line on whole pixels."""

    pixels: int
    body: int

    @property
    def scale(self) -> float:
        return self.body / BODY

    def at(self, value: float) -> float:
        return (value - _MIDDLE) * self.scale + self.pixels / 2

    def line(self, middle: float, thick: float) -> tuple[int, int]:
        """Where it begins, and how thick it is."""

        whole = max(1, round(thick * self.scale))
        return round(self.at(middle) - whole / 2), whole

    def shape(self, path: QPainterPath) -> QPainterPath:
        return QTransform(self.scale, 0, 0, self.scale, self.at(0), self.at(0)).map(path)


def picture(pixels: int, *, body: int, shadow: bool = False, held: bool = False) -> QImage:
    """The tile, ``body`` pixels wide, in the middle of a transparent square.

    The lines cross a full square, and the tile is cut out of it once: cut line by line, its
    edge would let the ground shine through each of them. ``held``: Cortex is paused.
    """

    fit, lines = Fit(pixels, body), lines_for(pixels)
    image = _empty(pixels, pixels)
    with QPainter(image) as painter:
        painter.fillRect(image.rect(), DAY.ink)
        (_draw_pause if held else _draw_change)(painter, fit, lines)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.drawImage(0, 0, _cut(fit.shape(tile()), pixels, QColor("black")))
        if shadow:
            below = _cut(fit.shape(tile().translated(0, 12)), pixels, QColor(0, 0, 0, 90))
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
            painter.drawImage(0, 0, _softened(below, blur=14 * fit.scale))
    return image


def _draw_change(painter: QPainter, fit: Fit, lines: Lines) -> None:
    """Two lanes, now, and somebody who has changed over."""

    if lines.lane:
        for middle in (lines.upper, lines.lower):
            top, thick = fit.line(middle, lines.lane)
            painter.fillRect(0, top, fit.pixels, thick, _LANE)
    left, thick = fit.line(_NOW, lines.marker)
    painter.fillRect(left, 0, thick, fit.pixels, DAY.mark)
    upper, thick = fit.line(lines.upper, lines.stroke)
    lower, _ = fit.line(lines.lower, lines.stroke)
    path = QPainterPath(QPointF(-fit.pixels, upper + thick / 2))
    path.lineTo(fit.at(lines.leaves), upper + thick / 2)
    path.lineTo(fit.at(lines.arrives), lower + thick / 2)
    path.lineTo(2 * fit.pixels, lower + thick / 2)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.strokePath(path, QPen(
        DAY.paper, thick, c=Qt.PenCapStyle.FlatCap, j=Qt.PenJoinStyle.RoundJoin
    ))


def _draw_pause(painter: QPainter, fit: Fit, lines: Lines) -> None:
    """Two lanes, and two bars between them. While Cortex is paused there is no now."""

    upper, thick = fit.line(lines.upper, lines.stroke / 2)
    lower, _ = fit.line(lines.lower, lines.stroke / 2)
    for top in (upper, lower):
        painter.fillRect(0, top, fit.pixels, thick, DAY.paper)
    left, wide = fit.line(_MIDDLE - lines.stroke, lines.stroke)
    for at in (left, fit.pixels - left - wide):
        painter.fillRect(at, upper, wide, lower - upper, DAY.paper)


def _cut(shape: QPainterPath, pixels: int, colour: QColor) -> QImage:
    image = _empty(pixels, pixels)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillPath(shape, colour)
    return image


def _softened(image: QImage, *, blur: float) -> QImage:
    pixels = image.width()
    values = np.frombuffer(image.constBits(), np.uint8).reshape(pixels, pixels, 4).astype(float)
    reach = max(1, round(3 * blur))
    bell = np.exp(-0.5 * (np.arange(-reach, reach + 1) / blur) ** 2)
    bell /= bell.sum()
    alpha = values[:, :, 3]
    for axis in (0, 1):
        alpha = np.apply_along_axis(np.convolve, axis, alpha, bell, mode="same")
    soft = np.zeros((pixels, pixels, 4), np.uint8)
    soft[:, :, 3] = np.clip(np.rint(alpha), 0, 255)
    return QImage(
        soft.tobytes(), pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied
    ).copy()


def _empty(width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    return image


# -- the bare mark ----------------------------------------------------------


def menu_picture(scale: int, *, held: bool) -> QImage:
    """For the menu bar, 20 by 16 points."""

    image = _empty(mark.WIDTH * scale, mark.HEIGHT * scale)
    with QPainter(image) as painter:
        box = QRectF(0, 0, image.width(), image.height())
        mark.draw_mark(painter, box, QColor("black"), held=held)
    return image


# -- as text ----------------------------------------------------------------


def svg_of(path: QPainterPath) -> str:
    """The points of a path, as an SVG writes them."""

    words, at = [], 0
    while at < path.elementCount():
        element = path.elementAt(at)
        if element.isCurveTo():
            points = [path.elementAt(at + step) for step in range(3)]
            words.append("C" + " ".join(f"{_short(p.x)} {_short(p.y)}" for p in points))
            at += 3
            continue
        letter = "M" if element.isMoveTo() else "L"
        words.append(f"{letter}{_short(element.x)} {_short(element.y)}")
        at += 1
    return "".join(words)


def _short(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def logo() -> str:
    lines = lines_for(GRID)
    left = _NOW - lines.marker / 2
    upper, lower, leaves, arrives = map(_short, (lines.upper, lines.lower, lines.leaves, lines.arrives))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {GRID} {GRID}">\n'
        f'  <clipPath id="tile"><path d="{svg_of(tile())}"/></clipPath>\n'
        '  <g clip-path="url(#tile)" fill="none">\n'
        f'    <path fill="{DAY.ink.name()}" d="M0 0H{GRID}V{GRID}H0Z"/>\n'
        f'    <path stroke="{_LANE.name()}" stroke-width="{lines.lane}" d="M0 {upper}H{GRID}M0 {lower}H{GRID}"/>\n'
        f'    <path fill="{DAY.mark.name()}" d="M{_short(left)} 0h{lines.marker}v{GRID}h-{lines.marker}Z"/>\n'
        f'    <path stroke="{DAY.paper.name()}" stroke-width="{lines.stroke}" stroke-linejoin="round" '
        f'd="M0 {upper}H{leaves}L{arrives} {lower}H{GRID}"/>\n'
        "  </g>\n</svg>\n"
    )


def _bare_mark() -> str:
    lanes = "".join(f"M{left:g} {y:g}H{right:g}" for left, y, right in mark.LANES)
    change = "L".join(f"{x:g} {y:g}" for x, y in mark.CHANGE)
    return (
        f'<path stroke-width="1" opacity=".45" d="{lanes}"/>'
        f'<path stroke-width="2.6" stroke-linejoin="round" d="M{change}"/>'
    )


def editor_glyph() -> str:
    """The editor takes the shape and gives it the colour of its theme."""

    x, y = (24 - mark.WIDTH) // 2, (24 - mark.HEIGHT) // 2
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor"><g transform="translate({x} {y})">{_bare_mark()}</g></svg>\n'
    )


def banner() -> str:
    """The name is drawn, not written: a picture on a page may not load a font."""

    name = typeset("Cortex", replace(face("lead"), size=64, line=80, weight=560))
    letters = "".join(svg_of(letter.translated(at)) for letter, at in name.letters)
    scale = 3.5
    width = round(20 * scale + 24 + name.width)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="80" viewBox="0 0 {width} 80">\n'
        f"  <style>:root{{color:{DAY.ink.name()}}}"
        f"@media (prefers-color-scheme:dark){{:root{{color:{NIGHT.ink.name()}}}}}</style>\n"
        "  <title>Cortex</title>\n"
        f'  <g fill="none" stroke="currentColor" transform="translate(0 12) scale({scale})">{_bare_mark()}</g>\n'
        f'  <path fill="currentColor" transform="translate({20 * scale + 24:g} 0)" d="{letters}"/>\n'
        "</svg>\n"
    )


# -- writing ----------------------------------------------------------------


def write(assets: Path) -> list[Path]:
    """Everything but the app icon, which needs a Mac to be packed."""

    icons = assets / "icons"
    pictures = {
        icons / "menuTemplate.png": menu_picture(1, held=False),
        icons / "menuTemplate@2x.png": menu_picture(2, held=False),
        icons / "pausedTemplate.png": menu_picture(1, held=True),
        icons / "pausedTemplate@2x.png": menu_picture(2, held=True),
        # A toolbar shows 16 pixels and has no room for a margin. The store wants one.
        icons / "browser" / "16.png": picture(16, body=16),
        icons / "browser" / "32.png": picture(32, body=32),
        icons / "browser" / "48.png": picture(48, body=44),
        icons / "browser" / "128.png": picture(128, body=96),
        icons / "browser" / "paused-16.png": picture(16, body=16, held=True),
        icons / "browser" / "paused-32.png": picture(32, body=32, held=True),
    }
    texts = {
        icons / "editor" / "cortex.svg": editor_glyph(),
        assets / "logo.svg": logo(),
        assets / "banner.svg": banner(),
    }
    for path, image in pictures.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not image.save(str(path)):
            raise RuntimeError(f"could not write {path}")
    for path, text in texts.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return [*pictures, *texts]


def body_of(pixels: int) -> int:
    """How wide macOS wants the tile. An even number, so both edges lie on whole pixels."""

    return 2 * math.ceil(pixels * BODY / GRID / 2)


def has_shadow(pixels: int) -> bool:
    """Below that it would be a grey pixel and not a shadow."""

    return pixels >= 64


def pack_app_icon(target: Path) -> Path:
    """Every size macOS asks for, packed by its own ``iconutil``."""

    with tempfile.TemporaryDirectory(prefix="cortex-icon-") as kept:
        folder = Path(kept) / "cortex.iconset"
        folder.mkdir()
        for points in (16, 32, 128, 256, 512):
            for scale, end in ((1, ""), (2, "@2x")):
                pixels = points * scale
                image = picture(pixels, body=body_of(pixels), shadow=has_shadow(pixels))
                image.save(str(folder / f"icon_{points}x{points}{end}.png"))
        subprocess.run(
            ["/usr/bin/iconutil", "--convert", "icns", "--output", str(target), str(folder)],
            check=True,
        )
    return target


def main() -> int:
    if sys.platform != "darwin":
        print("the app icon can only be packed on a Mac", file=sys.stderr)
        return 1
    application = QGuiApplication(["cortex-icons", "-platform", "offscreen"])
    install_application_fonts()
    written = [*write(ASSETS), pack_app_icon(ASSETS / "cortex.icns")]
    for path in written:
        print(f"wrote {path.relative_to(ASSETS.parents[1])}")
    del application
    return 0


if __name__ == "__main__":
    sys.exit(main())
