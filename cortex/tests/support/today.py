"""The place "Today" in a window, and everything it says. And the window of the app itself."""

from __future__ import annotations

from collections.abc import MutableMapping
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.today.page import TodayPage
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.apps.desktop_shell.window import MainWindow, Place
from cortex.libs.schemas.views import DayView
from cortex.scripts.desktop_scenes import documents
from cortex.scripts.desktop_scenes.today import ZONE, Elsewhere, nobody_answers, page
from cortex.services.presentation.words import Calendar
from cortex.tests.support.desktop import pump, until
from cortex.tests.support.reading import read


def day(state: str = "two Macs", **other: Any) -> DayView:
    """Another object each time, as after a message."""

    return DayView.model_validate(documents("day")[state]).model_copy(update=other)


NOW = day().table.now or 0


@dataclass
class Host:
    """Does what the owner of the page does, and writes down what the page says."""

    page: TodayPage
    window: AppWindow
    said: list[tuple[str, object]] = field(default_factory=list)
    clock: list[int] = field(default_factory=lambda: [NOW])

    def words(self) -> list[str]:
        """What can be read in the picture."""

        return [seen.words for seen in read(self.window)]

    def tells(self, view: DayView, *, back: bool = False) -> None:
        """A document comes, at the time it was written. Cortex may just be ``back``."""

        self.clock[0] = view.table.now or self.clock[0]
        if back:
            self.page.apply_away(None)
        self.page.apply_day(view)
        pump()

    def notices_the_wait(self) -> None:
        """So long an answer never takes."""

        for waiting in self.page.findChildren(Waiting):
            waiting.notice()
        pump()

    def waits_in_vain(self) -> None:
        """Nobody has answered what was pressed last."""

        nobody_answers(self.page)
        pump()

    def button(self, words: str) -> Button:
        [found] = [one for one in self.window.findChildren(Button) if one.words == words and one.isVisible()]
        return found


def opened(
    view: DayView | None = None, kept: MutableMapping[str, str] | None = None, height: int = 700
) -> Host:
    clock = [NOW]
    page = TodayPage(
        {FirstLook.KEY: "2026-12-22"} if kept is None else kept,
        calendar=lambda: Calendar(ZONE), clock=lambda: clock[0],
    )
    window = AppWindow("Test", (400, height), (400, 300))
    Column(window).put(page, takes_the_rest=True)
    host = Host(page, window, clock=clock)
    for name in ("goal_set", "paused", "picked", "picked_for_tomorrow", "still", "remedy_wanted"):
        getattr(page, name).connect(lambda what, name=name: host.said.append((name, what)))
    page.apply_away(None)
    page.apply_day(view or day())
    window.show()
    window.activateWindow()
    until(window.isActiveWindow)
    pump()
    host.said.clear()
    return host


def main_window(kept: MutableMapping[str, str] | None = None) -> Any:
    """The window of the app at Today. Stand-ins are at its other two places."""

    made = MainWindow(page(day()), Elsewhere, Elsewhere, {} if kept is None else kept)  # type: ignore[arg-type]
    made.show_place("today")
    until(made.isActiveWindow)
    return made


def go(made: Any, where: Place) -> None:
    """Press the name of a place in the window of the app."""

    click(made.head.places.places[["today", "days", "settings"].index(where)])


def click(part: QWidget) -> None:
    QTest.mouseClick(part, Qt.MouseButton.LeftButton)
    pump()


def place_of(part: QWidget) -> tuple[QWindow, Qt.MouseButton, Qt.KeyboardModifier, QPoint]:
    """Where it is on the screen, for a mouse that hits whatever is there by then, as a real one
    does."""

    window = part.window()
    at = part.mapTo(window, part.rect().center())
    return window.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at
