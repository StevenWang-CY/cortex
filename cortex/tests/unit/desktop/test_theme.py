"""Colours, faces and the style sheet: one source, and none of Qt's traps."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable

import pytest
from PySide6.QtCore import QPoint, Qt, QTime
from PySide6.QtGui import QColor, QFont, QFontInfo, QFontMetricsF, QGuiApplication, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QRadioButton,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from cortex.apps.desktop_shell.theme import palette, tokens
from cortex.apps.desktop_shell.theme.metrics import round_ends
from cortex.apps.desktop_shell.theme.palette import DAY, NIGHT, Palette, css, mix, palette_of, theme
from cortex.apps.desktop_shell.theme.sheet import sheet
from cortex.apps.desktop_shell.theme.typeface import ROLES, face, for_typing
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.tests.support.desktop import assert_readable, contrast, picture, pump, shown

# -- colours ----------------------------------------------------------------


@pytest.mark.parametrize("alpha", [0, 1, 85, 128, 254, 255])
def test_css_keeps_every_shade_of_transparency(alpha: int) -> None:
    colour = QColor(217, 119, 87, alpha)
    assert QColor(css(colour)) == colour
    if alpha < 255:
        assert QColor(colour.name()) != colour, "name() alone would have done"


def test_a_style_sheet_reads_the_colour_css_wrote() -> None:
    ground = QWidget()
    ground.setStyleSheet(f"background: {css(QColor(0, 0, 0))};")
    veil = QLabel(ground)
    veil.setStyleSheet(f"background: {css(QColor(255, 0, 0, 128))};")
    ground.resize(20, 20)
    veil.resize(20, 20)
    ground.show()
    seen = picture(ground).pixelColor(10, 10)
    assert (seen.red(), seen.green(), seen.blue()) == (128, 0, 0)


def test_mix_goes_from_one_colour_to_the_other() -> None:
    black, white = QColor("#000000"), QColor("#FFFFFF")
    assert mix(black, white, 1) == black and mix(black, white, 0) == white
    assert mix(black, white, 0.25).red() == 191


@pytest.mark.parametrize("colours", [DAY, NIGHT], ids=["day", "night"])
def test_everything_with_a_meaning_can_be_seen(colours: Palette) -> None:
    for ground in (colours.paper, colours.sheet):
        for text in (colours.ink, colours.ink_2, colours.ink_3, colours.stop):
            assert contrast(text, ground) >= 4.5
        assert contrast(colours.lane, ground) >= 3
    assert contrast(colours.on_mark, colours.mark) >= 7


# -- day and night ----------------------------------------------------------


def test_windows_change_with_the_system_while_they_are_open() -> None:
    window = shown(QLabel(""))
    for colours in (DAY, NIGHT, DAY):
        theme().show(colours.kind)
        assert picture(window).pixelColor(5, 5) == colours.paper


@pytest.mark.parametrize("make", [
    lambda: QCheckBox("Start with this Mac"), lambda: QRadioButton("By the hour"), lambda: QSpinBox(),
    lambda: QTimeEdit(QTime(22, 30)), lambda: QLabel("Words of Qt's own"), lambda: filled(QComboBox(), "Every day"),
], ids=["check box", "radio button", "number", "time", "label", "choice"])
def test_what_qt_draws_can_be_read_by_day_and_by_night(make: Callable[[], QWidget]) -> None:
    """The style sheet leaves these alone, and they do not take colours from their window."""

    part = make()
    window = shown(part)
    for kind in ("night", "day", "night"):
        theme().show(kind)  # type: ignore[arg-type]
        assert_readable(window)
    part.setEnabled(False)
    assert_readable(window)
    group, role = QPalette.ColorGroup.Disabled, QPalette.ColorRole
    colours = [part.palette().color(group, its) for its in (role.Text, role.WindowText, role.ButtonText)]
    assert colours == [NIGHT.ink_3] * 3, "paler than what can be changed"


def filled(box: QComboBox, *choices: str) -> QComboBox:
    box.addItems(choices)
    return box


def test_the_program_takes_its_first_colours_from_the_theme(monkeypatch: pytest.MonkeyPatch) -> None:
    """A host may have set others before the first window was made."""

    QApplication.setPalette(QPalette(QColor("white")))
    monkeypatch.setattr(palette, "_theme", None)
    theme()
    assert QApplication.palette().color(QPalette.ColorRole.WindowText) == theme().palette.ink


def test_the_theme_follows_the_system_unless_told_otherwise() -> None:
    heard: list[str] = []
    here = theme()
    here.show(None)
    here.changed.connect(lambda: heard.append(here.palette.kind))
    hints = QGuiApplication.styleHints()
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert heard == ["night"], "the same again is no change"
    here.show("day")
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert heard == ["night", "day"]
    here.show(None)
    assert here.palette is NIGHT
    hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert here.palette is DAY


def test_whoever_asks_the_system_for_contrast_has_it_at_once() -> None:
    """The lines around things one tone stronger, and no words in the quietest ink."""

    window, night = shown(QLabel("")), AppWindow("Break", (200, 100), palette="night")
    asked = QGuiApplication.styleHints().accessibility().contrastPreferenceChanged
    heard: list[Palette] = []
    theme().changed.connect(lambda: heard.append(theme().palette))
    asked.emit(Qt.ContrastPreference.HighContrast)
    for of, plain in ((window, DAY), (night, NIGHT)):
        strong = palette_of(of)
        assert (strong.rule, strong.rule_2, strong.ink_3) == (plain.lane, plain.rule, plain.ink_2)
        assert (strong.kind, strong.paper, strong.ink) == (plain.kind, plain.paper, plain.ink)
        assert css(plain.lane) in of.styleSheet() and css(plain.ink_3) not in of.styleSheet()
    assert len(heard) == 1 and QApplication.palette().color(QPalette.ColorRole.PlaceholderText) == DAY.ink_2
    asked.emit(Qt.ContrastPreference.NoPreference)
    assert palette_of(window) is DAY and palette_of(night) is NIGHT


def test_a_window_can_keep_the_night() -> None:
    window = AppWindow("Break", (200, 100), palette="night")
    window.show()
    inside = QWidget(window)
    theme().show("day")
    assert palette_of(inside) is NIGHT
    assert picture(window).pixelColor(5, 5) == NIGHT.paper


# -- type -------------------------------------------------------------------


def test_every_role_is_set_in_pixels_in_the_right_face() -> None:
    assert set(ROLES) == set(tokens.TYPE)
    for name, (kind, size, line, weight, track) in tokens.TYPE.items():
        role = ROLES[name]
        assert role.font.pixelSize() == size and role.line == line
        assert role.font.pointSize() == -1, "a size in points depends on the screen"
        assert (role.font.families()[0] == tokens.VOICE) == (kind == "voice")
        if kind == "ui" and sys.platform == "darwin":
            found = QFontInfo(role.font)
            assert (found.family(), found.weight()) == (".AppleSystemUIFont", weight), "the Mac's own"
        assert role.font.letterSpacing() == pytest.approx(track * size, abs=1 / 64)


@pytest.mark.parametrize("font", [lambda: face("row").font, lambda: for_typing(face("row"))], ids=["reading", "typing"])
def test_nobody_changes_the_font_of_the_others(font: Callable[[], QFont]) -> None:
    font().setUnderline(True)
    font().setPixelSize(40)
    assert not font().underline() and font().pixelSize() == 16


def test_a_running_time_does_not_shake() -> None:
    """All figures of the voice are equally wide, at every weight in use."""

    for name in ("lead", "title", "row", "hour"):
        metrics = QFontMetricsF(ROLES[name].font)
        assert len({round(metrics.horizontalAdvance(figure), 3) for figure in "0123456789"}) == 1


def test_a_text_field_starts_thinner_only_where_macos_thickens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "darwin")
    assert for_typing(face("body")).weight() < face("body").font.weight()
    monkeypatch.setattr("sys.platform", "linux")
    assert for_typing(face("body")) == face("body").font


# -- the style sheet --------------------------------------------------------


def _selectors(colours: Palette) -> list[str]:
    rules = re.findall(r"([^{}]+)\{", sheet(colours))
    return [selector.strip() for rule in rules for selector in rule.split(",")]


def test_the_sheet_reaches_only_what_asked_for_it() -> None:
    """A rule for a frame would draw its box around every label, which is a frame."""

    root = QWidget()
    root.setStyleSheet(sheet(DAY))
    column = QVBoxLayout(root)
    frame, label = QFrame(), QLabel("Words")
    column.addWidget(frame)
    column.addWidget(label)
    root.show()
    pump()
    plain = picture(label)
    root.setStyleSheet("")
    assert picture(label) == plain
    asked = [selector for selector in _selectors(DAY) if "[" not in selector]
    assert asked == ["QToolTip"], "a tip belongs to no part and cannot ask"


@pytest.mark.parametrize("make", [QComboBox, QSpinBox, QCheckBox])
def test_controls_the_sheet_does_not_know_stay_as_the_system_draws_them(make: type[QWidget]) -> None:
    """A rule for a part of a combo box would take its arrow away."""

    root = QWidget()
    control = make(root)  # type: ignore[call-arg]
    control.resize(120, 30)
    root.resize(140, 40)
    root.show()
    before = picture(root)
    root.setStyleSheet(sheet(DAY))
    assert picture(root) == before


def test_states_are_asked_after_the_part_they_belong_to() -> None:
    """``QSlider:focus::handle`` counts for the whole slider, focused or not."""

    assert not [selector for selector in _selectors(DAY) if re.search(r"(?<!:):[a-z-]+::", selector)]


def test_a_round_end_is_really_round() -> None:
    """Qt ignores a radius above half the height and draws corners."""

    for height in (6, 20, 24):
        ground = QWidget()
        ground.setStyleSheet("background: white;")
        bar = QLabel(ground)
        bar.setStyleSheet(f"background: black; border-radius: {round_ends(height)}px;")
        bar.resize(60, height)
        ground.resize(60, height)
        ground.show()
        image = picture(ground)
        assert image.pixelColor(QPoint(30, height // 2)).lightness() == 0
        assert image.pixelColor(QPoint(0, 0)).lightness() > 180


def test_the_night_has_a_sheet_of_its_own() -> None:
    assert css(NIGHT.sheet) in sheet(NIGHT) and css(DAY.sheet) not in sheet(NIGHT)
