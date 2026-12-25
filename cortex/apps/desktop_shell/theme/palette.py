"""The colours of the day and of the night, each with more contrast as well, and which of them is
showing."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

import shiboken6
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme import tokens

Kind = Literal["day", "night"]
Ground = Literal["paper", "sheet"]
Ink = Literal["ink", "ink_2", "ink_3", "lane", "on_mark", "stop"]


@dataclass(frozen=True, slots=True, eq=False)
class Palette:
    """One set of colours. ``cortex/libs/design/design.yaml`` says what each is for."""

    kind: Kind
    paper: QColor
    sheet: QColor
    ink: QColor
    ink_2: QColor
    ink_3: QColor
    lane: QColor
    rule: QColor
    rule_2: QColor
    mark: QColor
    on_mark: QColor
    stop: QColor

    def of(self, name: Ink | Ground) -> QColor:
        colour: QColor = getattr(self, name)
        return colour


def _read(kind: Kind, colours: Mapping[str, str], *, contrast: bool = False) -> Palette:
    other = tokens.CONTRAST if contrast else {}
    return Palette(kind=kind, **{name: QColor(colours[other.get(name, name)]) for name in colours})


_COLOURS: Final[Mapping[Kind, Mapping[str, str]]] = {"day": tokens.DAY, "night": tokens.NIGHT}
_ALL: Final[Mapping[tuple[Kind, bool], Palette]] = {
    (kind, contrast): _read(kind, colours, contrast=contrast)
    for kind, colours in _COLOURS.items() for contrast in (False, True)
}
DAY, NIGHT = _ALL["day", False], _ALL["night", False]


def css(colour: QColor) -> str:
    """For a style sheet. ``QColor.name()`` alone would drop the transparency."""

    return colour.name(QColor.NameFormat.HexArgb)


def mix(one: QColor, other: QColor, share: float) -> QColor:
    """``share`` of the one colour in the other."""

    def between(mine: float, theirs: float) -> float:
        return share * mine + (1 - share) * theirs

    return QColor.fromRgbF(
        between(one.redF(), other.redF()), between(one.greenF(), other.greenF()),
        between(one.blueF(), other.blueF()), between(one.alphaF(), other.alphaF()),
    )


def for_qt(palette: Palette) -> QPalette:
    """The same colours for what Qt draws: a check box, a choice, a field for a time, a menu."""

    role, group = QPalette.ColorRole, QPalette.ColorGroup
    found = QPalette(palette.sheet, palette.paper)
    for its, colour in {
        role.WindowText: palette.ink, role.Text: palette.ink, role.ButtonText: palette.ink,
        role.ToolTipText: palette.ink, role.Link: palette.ink, role.LinkVisited: palette.ink_2,
        role.PlaceholderText: palette.ink_3, role.Accent: palette.ink,
        role.Base: palette.sheet, role.AlternateBase: palette.paper, role.ToolTipBase: palette.sheet,
        role.Highlight: palette.mark, role.HighlightedText: palette.on_mark,
    }.items():
        found.setColor(its, colour)
    for its in (role.WindowText, role.Text, role.ButtonText):
        found.setColor(group.Disabled, its, palette.ink_3)
    return found


class Theme(QObject):
    """Day or night, as the system has it, until somebody says otherwise, and with more contrast for
    whoever has asked the system for that.

    What Qt draws takes its colours from the program and not from its window, whose
    style sheet stands between them. So the program has those of the theme as well.
    """

    changed = Signal()

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._told: Kind | None = None
        hints = QGuiApplication.styleHints()
        self._dark = hints.colorScheme() is Qt.ColorScheme.Dark
        hints.colorSchemeChanged.connect(self._hear)
        asked = hints.accessibility()
        self._contrast = asked.contrastPreference() is Qt.ContrastPreference.HighContrast
        asked.contrastPreferenceChanged.connect(self._hear_of_contrast)
        QApplication.setPalette(for_qt(self.palette))

    @property
    def palette(self) -> Palette:
        return self.of(None)

    def of(self, kind: Kind | None) -> Palette:
        """The colours of a window that keeps the day or the night, or of all others."""

        return _ALL[kind or self._told or ("night" if self._dark else "day"), self._contrast]

    def show(self, kind: Kind | None) -> None:
        """Show one of them whatever the system says; ``None`` follows it again."""

        before = self.palette
        self._told = kind
        self._tell(before)

    def _hear(self, scheme: Qt.ColorScheme) -> None:
        before = self.palette
        self._dark = scheme is Qt.ColorScheme.Dark
        self._tell(before)

    def _hear_of_contrast(self, wanted: Qt.ContrastPreference) -> None:
        before = self.palette
        self._contrast = wanted is Qt.ContrastPreference.HighContrast
        self._tell(before)

    def _tell(self, before: Palette) -> None:
        if self.palette is not before:
            QApplication.setPalette(for_qt(self.palette))
            self.changed.emit()


_theme: Theme | None = None


def theme() -> Theme:
    """The one theme of this program. Needs the application to exist."""

    global _theme
    if _theme is None or not shiboken6.isValid(_theme):
        application = QGuiApplication.instance()
        if application is None:
            raise RuntimeError("the theme needs a QApplication")
        _theme = Theme(application)
    return _theme


# -- what a widget is drawn with --------------------------------------------


def palette_of(widget: QWidget) -> Palette:
    """The colours of the window this widget is in: its own, or everybody's."""

    kept: Kind | None = widget.window().property("own_palette")
    return theme().of(kept)


def ground_of(widget: QWidget) -> QColor:
    """What lies behind this widget: the page, or a sheet on top of other windows."""

    palette = palette_of(widget)
    return palette.sheet if widget.window().property("ground") == "sheet" else palette.paper
