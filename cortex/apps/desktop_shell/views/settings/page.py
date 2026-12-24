"""Settings: the places at the left, and the page of the one somebody has gone to.

The frame knows no page by itself. Whoever builds the app hands the pages in, by the names
in ``PLACES``, and what has no page is not in the list. ``focus`` keeps its place there for
the page about focus and strain, ``focus.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QStackedLayout, QVBoxLayout, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, TOP, WIDEST, Leaf
from cortex.apps.desktop_shell.views.settings.store import Store, as_said

PLACES: Final = (
    ("general", "General"),
    ("interruptions", "Interruptions"),
    ("macs", "Your Macs"),
    ("programs", "Browser and editor"),
    ("focus", "Focus and strain"),
    ("claude", "Claude"),
    ("privacy", "Privacy"),
    ("diagnostics", "Diagnostics"),
)
"""In the order in which people look for them."""

_LIST: Final = 200
_WAITS: Final = "What you change here waits."
_CHANGES_WAIT: Final = frozenset({"general", "interruptions", "focus", "claude"})
"""What somebody does on the other pages is done at once, or cannot be done without Cortex."""
_SAY_SO_THEMSELVES: Final = frozenset({"macs", "diagnostics"})


class SettingsPage(QWidget):
    """One place of the main window. ``open`` goes to a page by its name in ``PLACES``.

    ``start_wanted``: somebody has pressed "Start Cortex", here or on one of the pages. Whoever
    starts it tells the store at once, with ``lose("starting")``.
    """

    SIZE: Final = (860, 640)
    """What the window should offer, and the least that all of it can live with."""
    LEAST: Final = (640, 480)

    start_wanted = Signal()

    def __init__(self, pages: Mapping[str, QWidget], store: Store) -> None:
        super().__init__()
        self._store = store
        self._names = [name for name, _ in PLACES if name in pages]
        self.places = Places([label for name, label in PLACES if name in pages], "Settings")
        self.places.chosen.connect(self._show)
        self.notice = Notice()
        self.notice.acted.connect(self.start_wanted)

        aside = QWidget()
        aside.setFixedWidth(_LIST)
        # The first place stands on one line with the first words of the page.
        listed = Column(aside, side=GUTTER, top=TOP + face("lead").baseline - self.places.baseline)
        listed.put(self.places)

        self._pages = QStackedLayout()
        for page in (pages[name] for name in self._names):
            self._pages.addWidget(page)
            if isinstance(page, Leaf):
                page.place_wanted.connect(self.open)
                page.start_wanted.connect(self.start_wanted)
        beside, whole = QVBoxLayout(), QHBoxLayout(self)
        for box in (beside, whole):
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
        beside.addLayout(self._told())
        beside.addLayout(self._pages, 1)
        whole.addWidget(aside)
        whole.addWidget(_Edge())
        whole.addLayout(beside, 1)

        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def _told(self) -> QHBoxLayout:
        """Where it stands what concerns every page: above, and as wide as what is below."""

        told, line = QWidget(), QHBoxLayout()
        told.setMaximumWidth(WIDEST)
        Column(told, side=SIDE).put(self.notice, 16)
        line.addWidget(told, 1)
        line.addStretch(0)
        return line

    @property
    def here(self) -> str:
        """The page that is shown."""

        return self._names[self.places.here]

    def open(self, name: str) -> None:
        """Go to a page. A name without a page changes nothing: it may come from a newer Cortex."""

        if name in self._names:
            self.places.go(self._names.index(name))
            self._show(self.places.here)

    def _show(self, index: int) -> None:
        if index != self._pages.currentIndex():
            self._store.put_away()
            self._pages.setCurrentIndex(index)
            self._follow()

    def _follow(self) -> None:
        away, trouble = self._store.away, self._store.why_not("settings")
        quiet = self.here in _SAY_SO_THEMSELVES
        if quiet or not self._store.stopped:
            # The button goes. Whoever has just pressed it is not to press whatever comes next.
            hand_on(self.notice, self._pages.currentWidget() or self.places)
        if quiet or not (away or trouble):
            self.notice.clear()
        elif away is not None:
            title, text = away
            more = _WAITS if self.here in _CHANGES_WAIT else text
            self.notice.tell(f"{title} {more}", "Start Cortex" if self._store.stopped else "")
        else:
            self.notice.tell(as_said(trouble))


class _Edge(QWidget):
    """The hairline between the list and the page, from top to bottom."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(1)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), palette_of(self).rule_2)


__all__ = ["PLACES", "SettingsPage"]
