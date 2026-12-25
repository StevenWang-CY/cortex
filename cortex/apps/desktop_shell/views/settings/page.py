"""Settings: the places at the left, and the page of the one somebody has gone to.

The frame knows no page by itself. Whoever builds the app says what builds each of them, by the
names in ``PLACES``, and what has no page is not in the list.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from cortex.apps.desktop_shell.theme.metrics import GUTTER, ROOM
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.remedies import Remedies
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, TOP, WIDEST, Leaf
from cortex.apps.desktop_shell.views.settings.store import Store, as_said
from cortex.apps.desktop_shell.views.stack import Stack

PLACES: Final = (
    ("general", "General"),
    ("interruptions", "Interruptions"),
    ("macs", "Your Macs"),
    ("programs", "Browser and editor"),
    ("focus", "Focus and strain"),
    ("camera", "Camera"),
    ("claude", "Claude"),
    ("privacy", "Privacy"),
    ("diagnostics", "Diagnostics"),
)
"""In the order in which people look for them."""

_EDGE: Final = 211
"""Here the names of the places begin at the head of the window, and all text of a page below."""
_WAITS: Final = "What you change here waits."
_CHANGES_WAIT: Final = frozenset({"general", "interruptions", "claude"})
"""What somebody does on the other pages is done at once, or cannot be done without Cortex."""
_SAY_SO_THEMSELVES: Final = frozenset({"macs", "focus", "camera", "diagnostics"})


class SettingsPage(QWidget):
    """One place of the main window. ``open`` goes to a page by its name in ``PLACES``.

    ``remedy_wanted``: somebody has pressed what helps while Cortex, or a page, is not there.
    """

    SIZE: Final = ROOM
    """What the window should offer, and the least that all of it can live with."""
    LEAST: Final = (640, 480)

    remedy_wanted = Signal(str)

    def __init__(self, pages: Mapping[str, Callable[[], QWidget]], store: Store) -> None:
        super().__init__()
        self._store = store
        self._names = [name for name, _ in PLACES if name in pages]
        self.places = Places([label for name, label in PLACES if name in pages], "Settings")
        self.places.chosen.connect(self._show)
        self.remedies = Remedies()
        self.remedies.wanted.connect(self.remedy_wanted)
        self.notice = Notice(self.remedies)

        self._foot = self._told()
        aside = QWidget()
        aside.setFixedWidth(_EDGE - SIDE)
        # The first place stands on one line with the first words of the page.
        listed = Column(aside, side=GUTTER, top=TOP + face("lead").baseline - self.places.baseline)
        listed.put(self.places)

        self._pages = Stack({name: partial(self._build, pages[name]) for name in self._names})
        self._pages.remedy_wanted.connect(self.remedy_wanted)
        beside, whole = QVBoxLayout(), QHBoxLayout(self)
        for box in (beside, whole):
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
        beside.addLayout(self._pages, 1)
        beside.addWidget(self._foot)
        whole.addWidget(aside)
        whole.addLayout(beside, 1)
        self._pages.page(self.here)

        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def _build(self, page: Callable[[], QWidget]) -> QWidget:
        built = page()
        if isinstance(built, Leaf):
            built.place_wanted.connect(self.open)
            built.remedy_wanted.connect(self.remedy_wanted)
        return built

    def build_all(self) -> int:
        """Every page, though nobody has gone there. Says how many there are."""

        return self._pages.build_all()

    def _told(self) -> QWidget:
        """Where it stands what concerns every page: at the foot, where nothing moves when it comes
        or goes, and as wide as what is above."""

        foot, told = QWidget(), QWidget()
        told.setMaximumWidth(WIDEST)
        Column(told, side=SIDE, bottom=GUTTER).put(self.notice)
        line = QHBoxLayout(foot)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(told, 1)
        line.addStretch(0)
        return foot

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
        page = self._pages.page(self._names[index])
        if page is not self._pages.currentWidget():
            self._store.put_away()
            self._pages.setCurrentWidget(page)
            self._follow()

    def _follow(self) -> None:
        """That Cortex is not there is said if somebody can do something about it. The few seconds
        in which it starts are nothing to read."""

        quiet = self.here in _SAY_SO_THEMSELVES
        away, trouble = self._store.away, "" if quiet else self._store.why_not("settings")
        remedies = away.remedies if away is not None and not quiet else ()
        if remedies != self.remedies.offered:
            # The buttons go. Whoever has just pressed one is not to press whatever comes next.
            hand_on(self.notice, self._pages.currentWidget() or self.places)
        self.remedies.offer(remedies)
        said = as_said(trouble) if trouble else ""
        if away is not None and remedies:
            said = f"{away.title} {_WAITS if self.here in _CHANGES_WAIT else away.text}".strip()
        present(self._foot, bool(said))
        if said:
            self.notice.tell(said)
        else:
            self.notice.clear()


__all__ = ["PLACES", "SettingsPage"]
