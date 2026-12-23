"""Every icon comes from the one drawing, and says what macOS and the browsers expect."""

from __future__ import annotations

import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPointF, QSize
from PySide6.QtGui import QColor, QImage, QPainterPath

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.ui import mark
from cortex.scripts import draw_icons
from cortex.tests.support.desktop import contrast, picture, shown

ICONS = draw_icons.ASSETS / "icons"
BROWSER = (16, 32, 48, 128)


def read(path: Path) -> np.ndarray:
    """Red, green, blue and alpha of a picture, not multiplied with one another."""

    image = QImage(str(path))
    assert not image.isNull(), path
    return values(image)


def values(image: QImage) -> np.ndarray:
    plain = image.convertToFormat(QImage.Format.Format_RGBA8888)
    # A copy, because the picture takes its memory with it.
    return np.frombuffer(plain.constBits(), np.uint8).reshape(plain.height(), plain.width(), 4).copy()


def seen_on(picture: np.ndarray, ground: QColor) -> np.ndarray:
    share = picture[:, :, 3:] / 255
    return picture[:, :, :3] * share + np.array(ground.getRgb()[:3]) * (1 - share)


def test_the_files_are_what_the_script_draws(tmp_path: Path) -> None:
    for drawn in draw_icons.write(tmp_path):
        kept = draw_icons.ASSETS / drawn.relative_to(tmp_path)
        if drawn.suffix == ".png":
            white = QColor("white")
            apart = np.abs(seen_on(read(drawn), white) - seen_on(read(kept), white))
            assert apart.max() <= 4, f"{kept.name} is not what draw_icons draws"
        elif drawn.name != "banner.svg" or sys.platform == "darwin":  # its letters come from the system
            assert drawn.read_text() == kept.read_text(), f"{kept.name} is not what draw_icons draws"


# -- the menu bar -----------------------------------------------------------


@pytest.mark.parametrize("held", [False, True], ids=["running", "paused"])
def test_macos_may_colour_the_menu_bar_icon(held: bool) -> None:
    icon = mark.menu_icon(held=held)
    assert icon.isMask()
    assert sorted(size.width() for size in icon.availableSizes()) == [mark.WIDTH, 2 * mark.WIDTH]
    for size in icon.availableSizes():
        assert size.height() <= 18 * size.width() // mark.WIDTH, "macOS would make it smaller"
        picture = values(icon.pixmap(QSize(size), 1.0).toImage())
        assert not picture[:, :, :3][picture[:, :, 3] > 0].any(), "a template is black and nothing else"
        assert picture[:, :, 3].max() == 255 and picture[0, :, 3].max() == 0


def test_paused_can_be_told_from_running_without_colour() -> None:
    running, paused = (read(ICONS / f"{name}Template@2x.png")[:, :, 3] / 255 for name in ("menu", "paused"))
    assert np.abs(running - paused).mean() > 0.15
    middle = paused[mark.HEIGHT]
    beginnings = np.count_nonzero(np.diff((middle > 0.5).astype(int)) == 1)
    assert beginnings == 2, "two bars"


@pytest.mark.parametrize("held", [False, True], ids=["running", "paused"])
def test_each_state_has_its_own_picture_in_the_menu_bar(held: bool) -> None:
    shown_there = values(mark.menu_icon(held=held).pixmap(QSize(mark.WIDTH, mark.HEIGHT), 2.0).toImage())
    kept = {name: read(ICONS / f"{name}Template@2x.png")[:, :, 3] for name in ("menu", "paused")}
    apart = {name: np.abs(shown_there[:, :, 3].astype(int) - alpha).max() for name, alpha in kept.items()}
    right, wrong = ("paused", "menu") if held else ("menu", "paused")
    assert apart[right] <= 2 < 100 < apart[wrong]


def test_the_head_of_a_window_shows_whether_cortex_is_paused() -> None:
    brand = mark.Brand("Cortex")
    shown(brand)
    seen = []
    for held in (False, True, False):
        brand.set_held(held)
        image = picture(brand).copy(0, 0, mark.WIDTH, brand.height())
        middle = [image.pixelColor(x, brand.height() // 2) for x in range(mark.WIDTH)]
        seen.append(sum(one != DAY.paper and before == DAY.paper for before, one in zip(middle, middle[1:], strict=False)))
        assert brand.held is held
    assert seen == [1, 2, 1], "one stroke that changes over, or two bars"


def test_an_app_without_its_menu_bar_icon_does_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mark, "asset_root", lambda: tmp_path)
    with pytest.raises(RuntimeError, match="menuTemplate.png"):
        mark.menu_icon()


# -- the tile ---------------------------------------------------------------


@pytest.mark.parametrize("pixels", BROWSER)
def test_the_browser_gets_every_size_with_nothing_around_the_tile(pixels: int) -> None:
    picture = read(ICONS / "browser" / f"{pixels}.png")
    assert picture.shape == (pixels, pixels, 4)
    corners = picture[[0, 0, -1, -1], [0, -1, 0, -1], 3]
    assert corners.max() < 128, "the corners are round"
    margin = (pixels - 96) // 2 if pixels == 128 else 0
    if margin:
        assert not picture[:margin, :, 3].any() and not picture[:, :margin, 3].any()


@pytest.mark.parametrize("pixels", (16, 32))
def test_paused_the_browser_wears_two_bars_and_no_highlight(pixels: int) -> None:
    picture = read(ICONS / "browser" / f"paused-{pixels}.png")
    yellow, paper = (
        (picture[:, :, :3] == colour.getRgb()[:3]).all(axis=2) for colour in (DAY.mark, DAY.paper)
    )
    assert not yellow.any()
    middle = paper[pixels // 2]
    assert np.count_nonzero(np.diff(middle.astype(int)) == 1) == 2
    assert (middle == middle[::-1]).all(), "they stand in the middle"


@pytest.mark.parametrize("pixels", (16, 32, 64, 128))
def test_lines_lie_on_whole_pixels(pixels: int) -> None:
    """Half a pixel would make two grey ones, and at 16 pixels there is no more than that."""

    body = draw_icons.body_of(pixels)
    picture = values(draw_icons.picture(pixels, body=body))
    middle = pixels // 2
    assert set(np.unique(picture[:, middle, 3])) == {0, 255}, "the tile begins on a pixel"
    foot = picture[(pixels + body) // 2 - body // 8, :, :3]
    yellow = (foot == DAY.mark.getRgb()[:3]).all(axis=1)
    dark = (foot == DAY.ink.getRgb()[:3]).all(axis=1)
    inside = picture[(pixels + body) // 2 - body // 8, :, 3] == 255
    assert yellow.sum() >= 2 and (yellow | dark)[inside].all(), "the marker has no blurred side"


def test_where_a_line_leaves_the_tile_nothing_shines_through() -> None:
    """Each line cut by itself would leave a dark seam at the edge."""

    picture = values(draw_icons.picture(128, body=101))
    left = (128 - 101) // 2
    row = picture[128 // 2 - round(128 * 101 / 824) - 1]
    assert 0 < row[left, 3] < 255, "this edge lies between two pixels"
    assert np.abs(row[left, :3].astype(int) - DAY.paper.getRgb()[:3]).max() <= 3


def test_the_marker_can_be_seen_on_the_tile_and_the_line_on_both() -> None:
    assert contrast(DAY.mark, DAY.ink) >= 7
    assert contrast(DAY.paper, DAY.ink) >= 7


# -- the app ----------------------------------------------------------------


def packed() -> dict[str, bytes]:
    """What lies in the .icns, by kind."""

    data = (draw_icons.ASSETS / "cortex.icns").read_bytes()
    assert data[:4] == b"icns" and struct.unpack(">I", data[4:8])[0] == len(data)
    found, at = {}, 8
    while at < len(data):
        kind, size = struct.unpack(">4sI", data[at : at + 8])
        found[kind.decode()] = data[at + 8 : at + size]
        at += size
    return found


def test_the_app_icon_has_every_size_on_the_grid_of_macos() -> None:
    kinds = packed()
    # 16 and 32 have a form of their own. All others are PNG.
    assert {"ic04", "ic05"} <= set(kinds)
    sizes = {"ic11": 32, "ic12": 64, "ic07": 128, "ic13": 256, "ic08": 256, "ic14": 512, "ic09": 512, "ic10": 1024}
    for kind, pixels in sizes.items():
        image = QImage()
        assert image.loadFromData(kinds[kind]), kind
        assert image.size() == QSize(pixels, pixels), kind
        drawn = draw_icons.picture(
            pixels, body=draw_icons.body_of(pixels), shadow=draw_icons.has_shadow(pixels)
        )
        white = QColor("white")
        apart = np.abs(seen_on(values(image), white) - seen_on(values(drawn), white))
        assert apart.max() <= 4, f"{kind} is not what draw_icons draws"


def test_the_tile_keeps_the_margin_macos_asks_for() -> None:
    image = draw_icons.picture(1024, body=draw_icons.body_of(1024), shadow=True)
    solid = np.argwhere(values(image)[:, :, 3] == 255)
    assert solid.min() == 100 and solid.max() == 923
    around = values(image)[940, 512, 3]
    assert 0 < around < 60, "a shadow, below"
    assert not values(image)[[0, -1], :, 3].any(), "which ends before the picture does"


# -- as text ----------------------------------------------------------------


def test_the_editor_can_give_its_glyph_any_colour() -> None:
    root = ET.fromstring((ICONS / "editor" / "cortex.svg").read_text())
    assert (root.get("width"), root.get("height"), root.get("viewBox")) == ("24", "24", "0 0 24 24")
    colours = {value for part in root.iter() for name, value in part.attrib.items() if name in ("fill", "stroke")}
    assert colours == {"none", "currentColor"}


@pytest.mark.parametrize("name", ["logo.svg", "banner.svg"])
def test_a_picture_for_a_page_needs_nothing_from_outside(name: str) -> None:
    """GitHub shows an SVG without loading fonts, scripts or other files for it."""

    text = (draw_icons.ASSETS / name).read_text()
    kinds = {part.tag.rpartition("}")[2] for part in ET.fromstring(text).iter()}
    assert not kinds & {"text", "image", "script", "use", "foreignObject"}
    assert "font" not in text and "url(http" not in text and "href" not in text


def test_the_text_of_a_path_is_the_same_path() -> None:
    drawn = draw_icons.tile()
    again = QPainterPath()
    for letter, numbers in re.findall(r"([MLC])([^MLC]+)", draw_icons.svg_of(drawn)):
        at = [float(number) for number in numbers.split()]
        points = [QPointF(x, y) for x, y in zip(at[::2], at[1::2], strict=True)]
        {"M": again.moveTo, "L": again.lineTo, "C": again.cubicTo}[letter](*points)
    assert again.length() == pytest.approx(drawn.length(), rel=1e-4)
    for share in np.linspace(0, 1, 50):
        apart = again.pointAtPercent(share) - drawn.pointAtPercent(share)
        assert apart.manhattanLength() < 0.5
