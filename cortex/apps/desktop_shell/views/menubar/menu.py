"""The mark in the menu bar, and the menu under it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Final

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.mark import menu_icon
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.apps.desktop_shell.views.now import Away, Remedy, this_moment
from cortex.apps.desktop_shell.views.remedies import SAYS
from cortex.apps.desktop_shell.views.today.model import (
    END_OF_DAY,
    IN_VAIN,
    PAUSES,
    RESUME,
    UNTIL_I_SAY,
    Heard,
    Press,
    Sight,
)
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import DayView, PauseAct
from cortex.services.presentation.words import Calendar

_WIDE: Final = 300
"""Words that need more go on in the next row. Left alone, a menu is as wide as its longest."""
_PAUSE_OR_RESUME: Final = "Ctrl+Shift+P"
"""What the window does on these keys stands beside what is the same here."""
_LEADS_ON: Final[tuple[Remedy, ...]] = ("start", "again", "replace", "newest", "show", "log")
"""What helps and needs no question first. To quit stands at the end, always."""


class MenuBar(QSystemTrayIcon):
    """Says the first lines of Today, pauses and resumes, and leads to the window.

    Its owner calls ``apply_day`` and ``apply_away`` as for the page, and ``show`` once.
    What macOS draws here is its own: a menu has the letters and the colours of all others.
    By the time an answer could have come it is closed. So what nobody has answered stands
    in it when it is opened the next time, once.
    """

    paused = Signal(object)
    """A ``PauseAct``."""
    open_wanted = Signal()
    suggestion_wanted = Signal()
    """Somebody without a mouse wants the keyboard on the card."""
    settings_wanted = Signal()
    remedy_wanted = Signal(str)
    """While Cortex is not there, or to quit: a ``Remedy``."""

    def __init__(
        self, parent: QObject, *, calendar: Callable[[], Calendar],
        clock: Callable[[], int] = this_moment,
    ) -> None:
        super().__init__(parent)
        self._clock, self._calendar = clock, calendar
        self._heard = Heard()
        self._still: bool | None = None
        self._there: tuple[object, ...] = ()
        """What can be pressed about all this, as on the page."""
        self._asked: Press = "pause"
        """What was pressed last."""
        self._waiting = Waiting(self)
        self._leads_to_the_log = False
        """Because a window could not be shown."""

        self.menu = QMenu()
        # The words lead to where they come from. What is said about them only stands there.
        self.title = [self._add("", self.open_wanted.emit) for _ in range(3)]
        self.detail = [self.menu.addAction("") for _ in range(4)]
        for row in self.detail:
            row.setEnabled(False)
        self.suggestion = self._add("Show the suggestion", self.suggestion_wanted.emit)
        self.suggestion.setVisible(False)
        self.menu.addSeparator()
        self.pause = self.menu.addMenu("Pause")
        for text, act in PAUSES:
            row = self._add(text, self._asking("pause", act), self.pause)
            if act == UNTIL_I_SAY:
                row.setShortcut(QKeySequence(_PAUSE_OR_RESUME))
        self._add("End the day", self._asking("end", END_OF_DAY), self.pause)
        self.resume = self._add("Resume", self._asking("resume", RESUME))
        self.resume.setShortcut(QKeySequence(_PAUSE_OR_RESUME))
        self.speak = self._add("Speak again", self._asking("speak", RESUME))
        # While Cortex is paused there is no question any more in which this could be an answer.
        self.end = self._add("End the day", self._asking("end", END_OF_DAY))
        self.remedies = {name: self._add(SAYS[name], self._remedy(name)) for name in _LEADS_ON}
        self.menu.addSeparator()
        # Where somebody has just asked for it, and it did not come.
        self.missing = self.menu.addAction("This window can’t be shown.")
        self.missing.setEnabled(False)
        self.missing.setVisible(False)
        self.log = self._add(SAYS["log"], self._remedy("log"))
        self._add("Open Cortex", self.open_wanted.emit)
        self._add("Settings…", self.settings_wanted.emit).setShortcut(QKeySequence("Ctrl+,"))
        self.menu.addSeparator()
        self.quit = self._add(SAYS["quit"], self._remedy("quit"))
        self.quit.setShortcut(QKeySequence("Ctrl+Q"))

        self.setContextMenu(self.menu)
        # Since the last document came, it may have become another day.
        self.menu.aboutToShow.connect(self._draw)
        self.menu.aboutToHide.connect(self._has_been_read)
        self._draw()

    def _add(self, text: str, does: Callable[[], None], menu: QMenu | None = None) -> QAction:
        row = (menu or self.menu).addAction(text)
        row.triggered.connect(lambda _=False: does())
        return row

    def _asking(self, what: Press, act: PauseAct) -> Callable[[], None]:
        def press() -> None:
            self._asked = what
            self._waiting.begin(self._there)
            self.paused.emit(act)

        return press

    def _remedy(self, name: Remedy) -> Callable[[], None]:
        return lambda: self.remedy_wanted.emit(name)

    # -- what the owner says ------------------------------------------------

    def apply_day(self, day: DayView) -> None:
        self._heard.hear_day(day)
        self._draw()

    def apply_away(self, away: Away | None) -> None:
        """Why Cortex is not there, or ``None`` if it is."""

        self._heard.hear_away(away)
        self._draw()

    def apply_suggestion(self, there: bool) -> None:
        """Whether there is a card to be seen."""

        self.suggestion.setVisible(there)

    def apply_missing(self, missing: bool, *, log: bool = True) -> None:
        """Whether a window that somebody wanted could not be shown. ``log``: there is one that
        says why."""

        self.missing.setVisible(missing)
        self._leads_to_the_log = missing and log
        self._draw()

    # -- drawing ------------------------------------------------------------

    def _draw(self) -> None:
        sight = self._heard.sight(self._clock(), self._calendar())
        self._there = sight.main, sight.last, sight.can_speak
        self._waiting.hear(self._there)
        in_vain = IN_VAIN[self._asked] if self._waiting.stage == "lost" else ""
        _say(self.title, sight.title)
        _say(self.detail, " ".join(part for part in (in_vain, sight.detail, sight.quiet) if part))
        self.pause.menuAction().setVisible(sight.main == "pause")
        self.resume.setVisible(sight.main == "resume")
        self.end.setVisible(sight.main == "resume" and sight.last == "end")
        self.speak.setVisible(sight.can_speak)
        for name, row in self.remedies.items():
            row.setVisible(name in sight.remedies)
        self.log.setVisible(self._leads_to_the_log and "log" not in sight.remedies)
        self.quit.setText(sight.to_quit)
        self.quit.setEnabled(not self._heard.is_leaving)
        self.setToolTip(self._name(sight))
        if sight.still != self._still:
            self._still = sight.still
            self.setIcon(menu_icon(held=sight.still))

    def _has_been_read(self) -> None:
        if self._waiting.stage == "lost":
            self._waiting.end()

    def _name(self, sight: Sight) -> str:
        """What is read under the pointer, and out loud. The goal is for those who open the menu."""

        if self._heard.away is not None:
            return sight.title
        return f"Cortex. {sight.title}" if sight.still else "Cortex"


def _say(rows: Sequence[QAction], words: str) -> None:
    lines = typeset(words, face("body"), _WIDE, most=len(rows)).lines if words else ()
    for index, row in enumerate(rows):
        row.setVisible(index < len(lines))
        # Qt takes a single "&" for a shortcut and swallows it.
        row.setText(lines[index].replace("&", "&&") if index < len(lines) else "")


__all__ = ["MenuBar"]
