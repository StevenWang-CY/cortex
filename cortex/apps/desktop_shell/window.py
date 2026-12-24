"""The window of the app. It has three places, and is as large as the one somebody is at needs."""

from __future__ import annotations

import json
from collections.abc import Callable, MutableMapping
from typing import TYPE_CHECKING, Any, Final, Literal, cast

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QHideEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QLineEdit, QSizePolicy, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.mark import Brand
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.window import AppWindow, Size
from cortex.apps.desktop_shell.views.stack import Stack

if TYPE_CHECKING:
    from cortex.apps.desktop_shell.views.days.page import DaysPage
    from cortex.apps.desktop_shell.views.settings.page import SettingsPage
    from cortex.apps.desktop_shell.views.today.page import TodayPage

Place = Literal["today", "days", "settings"]

_NAMES: Final[dict[Place, str]] = {"today": "Today", "days": "Days", "settings": "Settings"}
_KEY: Final = "window"
_FRAME: Final = (
    Qt.WindowType.Window | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint
    | Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowCloseButtonHint
    | Qt.WindowType.WindowMinimizeButtonHint | Qt.WindowType.WindowMaximizeButtonHint
)
"""That of every window, but it cannot be given a screen of its own."""
_ROOM: Final = (860, 640)
"""What the other two places get, until somebody makes it another size."""
_KEPT: Final = {False: "narrow", True: "wide"}
_FAR: Final = 20_000
"""No screen is so large, and none begins so far away."""


class MainWindow(AppWindow):
    """At Today it is as high as what it says, and somebody can only make it wider. The other two
    places have a size of their own. The upper left corner stays where it is, whatever comes or
    goes and wherever somebody goes.

    It never has a screen for itself: a column of 400 px does not fill one. As large as the
    screen is a size like any other, and belongs to the place that somebody has given it at.

    Whoever builds the app hands Today in, and what builds the other two once somebody goes there.
    Those say in ``LEAST`` what all of them can live with.
    """

    remedy_wanted = Signal(str)
    """A place could not be built, and somebody wants to know why: a ``Remedy``."""

    def __init__(
        self, today: TodayPage, days: Callable[[], DaysPage], settings: Callable[[], SettingsPage],
        kept: MutableMapping[str, str],
    ) -> None:  # fmt: skip
        """``kept`` outlives the app: where somebody has put the window, and how large they have
        made it."""

        super().__init__("Cortex", _ROOM)
        self.setWindowFlags(_FRAME)
        self.today = today
        self._place: Place = "today"
        self._kept = kept
        self._sizes: dict[bool, Size] = {}
        """How large somebody has made it at Today (``False``), and at the other two."""
        self._left_at: QPoint | None = None

        self.head = _Head()
        for name, place in zip(_NAMES, self.head.places.places, strict=True):
            place.clicked.connect(lambda _=False, name=name: self._press(name))
        self.head.brand.set_held(today.is_still)
        today.still.connect(self.head.brand.set_held)
        body = QWidget()
        body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._pages = Stack({"today": lambda: today, "days": days, "settings": settings})
        self._pages.remedy_wanted.connect(self.remedy_wanted)
        body.setLayout(self._pages)
        self._page: Any = self._pages.page("today")
        """The one of the place somebody is at."""
        whole = Column(self)
        whole.put(self.head)
        whole.put(body, takes_the_rest=True)

        QShortcut(QKeySequence("Ctrl+,"), self, lambda: self._go("settings"))
        QShortcut(QKeySequence("Ctrl+Shift+P"), self, self._pause_or_resume, autoRepeat=False)
        self._remember()
        self.fit()
        today.settled.connect(self._follow_today)

    # -- places -------------------------------------------------------------

    @property
    def place(self) -> Place:
        return self._place

    @property
    def days(self) -> DaysPage:
        return cast("DaysPage", self._pages.page("days"))

    @property
    def settings(self) -> SettingsPage:
        return cast("SettingsPage", self._pages.page("settings"))

    def build_all(self) -> int:
        """Every place, and every page of the settings, though nobody has gone there. Says how many
        there are."""

        places = self._pages.build_all()
        return places + self.settings.build_all() if self._pages.has("settings") else places

    def show_place(self, place: Place, page: str | None = None) -> None:
        """Go there and come to the front: somebody has asked for it. ``page`` is one of the
        settings, by its name in ``views/settings/page.py``."""

        self._go(place)
        if place == "settings" and page is not None and self._pages.has(place):
            self.settings.open(page)
        self.come_forward()

    def _press(self, place: Place) -> None:
        """The name of the place somebody is at already leads back to its first page."""

        if place != self._place or not self._pages.has(place):
            self._go(place)
        elif place == "days":
            self.days.close_day()
        elif place == "settings":
            self.settings.open("general")

    def _pause_or_resume(self) -> None:
        self._go("today")
        self.today.pause_or_resume()

    def _go(self, place: Place) -> None:
        if place == self._place and self._pages.has(place):
            return
        self._note_size()
        self._place, self._page = place, self._pages.page(place)
        # First the size: the page that comes is to see no other.
        self.fit()
        self.head.places.go(list(_NAMES).index(place))
        self._pages.setCurrentWidget(self._page)
        at = self.focusWidget()
        if at is not None and not self.head.isAncestorOf(at):
            # Qt gives the keyboard to whatever had it on that page last. Nobody has chosen that
            # now, and it may not even be there any more.
            self.setFocus()

    # -- how large it is, and where -----------------------------------------

    def fit(self) -> None:
        """Be as large as this place needs, or as somebody has made it for this place."""

        if self._place == "today":
            least, most = self.today.WIDE
            wide = min(max(least, self._sizes.get(False, (0, 0))[0]), most)
            high = self.head.height() + self.today.height_at(wide)
            self.set_size((wide, high), (least, high), (most, high))
        else:
            self.set_size(self._sizes.get(True, _ROOM), self._page.LEAST)

    def _follow_today(self) -> None:
        """Something has come or gone there, or somebody has made it wider."""

        if self._place == "today":
            self._note_size()
            self.fit()

    def _note_size(self) -> None:
        """One that somebody has made belongs to the place they are at."""

        if self.chosen_size is not None:
            self._sizes[self._place != "today"] = self.chosen_size

    def first_place(self) -> QPoint:
        """Where somebody has left it. The screen it was on may be gone: then in the middle of this
        one, with room below for the other places."""

        at = self._left_at
        if at is not None and QGuiApplication.screenAt(at + QPoint(self.width() // 2, TIGHT)):
            return at
        spare = max(0, _ROOM[1] - self.height())
        return super().first_place() - QPoint(0, spare // 2)

    # -- going, and coming back another day ---------------------------------

    def leave(self) -> None:
        """Somebody closes it, or quits Cortex. What they have typed holds, as if they had gone on
        to something else in here, and the next time it stands where it did."""

        self.today.goal.finish()
        line = self.focusWidget()
        if isinstance(line, QLineEdit):
            line.editingFinished.emit()
        self.keep()

    def _remember(self) -> None:
        """What makes no sense was not kept by this window. It opens as on the first day."""

        try:
            kept = json.loads(self._kept.get(_KEY, "{}"))
            at = _two_numbers(kept["at"])
            sizes = {wide: _two_numbers(kept[name]) for wide, name in _KEPT.items() if name in kept}
        except (ValueError, TypeError, KeyError, RecursionError):
            return
        self._left_at, self._sizes = QPoint(*at), sizes

    def keep(self) -> None:
        """For the next time: where somebody has put it, and the sizes they have made."""

        self._note_size()
        sizes = {_KEPT[wide]: size for wide, size in self._sizes.items()}
        self._kept[_KEY] = json.dumps({"at": self.home.toTuple(), **sizes})

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        if event.spontaneous():
            self.keep()
        else:
            self.leave()
        super().hideEvent(event)

    @called_by_qt
    def event(self, event: QEvent) -> bool:
        if event.type() is QEvent.Type.WindowDeactivate:
            self.keep()
        return super().event(event)


class _Head(QWidget):
    """The mark, and the places. However wide the window is, they stay where they are: whoever
    went somewhere by mistake finds the way back under the pointer."""

    _HIGH: Final = 30

    def __init__(self) -> None:
        super().__init__()
        self.brand = Brand("Cortex")
        self.places = Places(list(_NAMES.values()), "Places", across=True)
        line = QWidget(self)
        bar = Bar(line)
        bar.put(self.brand)
        bar.put(self.places, far=True)
        line.setGeometry(GUTTER, TIGHT, 400 - 2 * GUTTER, self._HIGH)
        self.setFixedHeight(TIGHT + self._HIGH)


def _two_numbers(kept: object) -> tuple[int, int]:
    match kept:
        case [int(one), int(other)] if abs(one) < _FAR and abs(other) < _FAR:
            return one, other
    raise ValueError("no two numbers that a screen could have")


__all__ = ["MainWindow", "Place"]
