"""The picture of real windows in the README, by day and by night.

    python -m cortex.scripts.readme_pictures        # docs/pictures/app.png and app-dark.png

The window with a day in it, a suggestion, and the same suggestion once it was taken: three
scenes of the gallery on one sheet. How letters are drawn is up to the version of macOS, so no
check compares the files. Whoever changes one of the three windows runs this again.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Final

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
)

from cortex.apps.desktop_shell.theme.metrics import SHEET_RADIUS
from cortex.apps.desktop_shell.theme.palette import Kind, Palette, mix, palette_of, theme
from cortex.scripts.desktop_gallery import _application, scenes

PICTURES: Final = Path(__file__).resolve().parents[2] / "docs" / "pictures"
WINDOW, CARDS = "today, two Macs", ("suggestion, proposed", "suggestion, one step done")
AROUND, BETWEEN, SCALE = 56, 48, 2
_SHADOW: Final = QColor(10, 30, 24, 60)


def main() -> int:
    running = _application(SCALE)
    named = {scene.name: scene for scene in scenes()}
    files: dict[Kind, str] = {"day": "app.png", "night": "app-dark.png"}
    for kind, file in files.items():
        theme().show(kind)
        grabbed, palette = [], None
        for name in (WINDOW, *CARDS):
            window = named[name].build()
            window.show()
            QApplication.processEvents()
            grabbed.append(window.grab())
            palette = palette_of(window)
            window.close()
            window.deleteLater()
        assert palette is not None
        sheet(grabbed, palette).save(str(PICTURES / file))
        print(PICTURES / file)
    theme().show(None)
    running.quit()
    return 0


def sheet(grabbed: list[QPixmap], palette: Palette) -> QImage:
    """The window at the left, the cards beside it, one below the other and in the middle."""

    window, *cards = grabbed
    size = window.deviceIndependentSize()
    aside = [card.deviceIndependentSize() for card in cards]
    tall = sum(one.height() for one in aside) + BETWEEN * (len(aside) - 1)
    wide = AROUND + size.width() + BETWEEN + max(one.width() for one in aside) + AROUND
    scene = QGraphicsScene(QRectF(0, 0, wide, size.height() + 2 * AROUND))
    # So that the windows stand out: a little of the ink in the paper.
    scene.setBackgroundBrush(mix(palette.ink, palette.paper, 0.07))
    _lay(scene, window, QPointF(AROUND, AROUND))
    left, top = AROUND + size.width() + BETWEEN, AROUND + (size.height() - tall) / 2
    for card, one in zip(cards, aside, strict=True):
        _lay(scene, card, QPointF(left, top))
        top += one.height() + BETWEEN
    image = QImage(scene.sceneRect().size().toSize() * SCALE, QImage.Format.Format_RGB32)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scene.render(painter)
    return image


def _lay(scene: QGraphicsScene, picture: QPixmap, where: QPointF) -> None:
    """With round corners and a shadow, as macOS shows a window."""

    rounded = QPixmap(picture.size())
    rounded.setDevicePixelRatio(picture.devicePixelRatio())
    rounded.fill(Qt.GlobalColor.transparent)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(QPointF(0, 0), picture.deviceIndependentSize()), SHEET_RADIUS, SHEET_RADIUS)
    with QPainter(rounded) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(shape)
        painter.drawPixmap(0, 0, picture)
    item = QGraphicsPixmapItem(rounded)
    item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
    shadow = QGraphicsDropShadowEffect()
    shadow.setBlurRadius(90)
    shadow.setOffset(0, 18)
    shadow.setColor(_SHADOW)
    item.setGraphicsEffect(shadow)
    item.setPos(where)
    scene.addItem(item)


if __name__ == "__main__":
    sys.exit(main())
