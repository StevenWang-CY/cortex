"""Focus and strain: what Cortex concludes, from what, and how to be rid of it."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import SECTION, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.timetable import Timetable
from cortex.apps.desktop_shell.views.remedies import Remedies
from cortex.apps.desktop_shell.views.settings.focus_rows import Cameras, Hard, Silent, There
from cortex.apps.desktop_shell.views.settings.leaf import WAITS, Leaf, on_off
from cortex.apps.desktop_shell.views.settings.macs_parts import LastQuestion
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import FocusView
from cortex.libs.schemas.views import Timetable as Table

_ESTIMATE: Final = "keyboard_and_mouse"
"""The setting that switches the estimate on and off: it knows no more than these two tell."""
_FROM: Final = (
    "From which program and page is in front, and\u00a0for\u00a0how\u00a0long. Never which keys, and"
    " never what you write."
)
"""Held together so that of two lines each is a sentence."""
_FORGET: Final = "Forget how long you stayed with one thing, on this Mac? The days themselves stay."
_GONE: Final = "It is gone."
_PERHAPS: Final = "Cortex can’t tell if it is gone. Try again in a moment."
_PATIENCE_MS: Final = 20_000
_INDENT: Final = 16
"""From the edge of the page to the first hour, whose name may be as wide as "10 am"."""
_NO_DAY: Final = Table(start=0, end=1, spoken="")


class FocusPage(Leaf):
    """Draws a ``FocusView``, words included, and says what was pressed.

    ``said`` brings a ``SaidAct`` about this moment, and what comes of it is in the next document.
    ``forget_wanted`` is answered by ``apply_forgotten``. ``camera_access_wanted`` is for the place in
    System Settings where the camera can be allowed.

    While Cortex is not there, nobody can say anything about it, and only the switch is left.
    """

    said = Signal(object)
    forget_wanted = Signal()
    camera_access_wanted = Signal()

    def __init__(self, store: Store) -> None:
        super().__init__()
        self._store = store
        self._view: FocusView | None = None
        self._first = Waiting(self)
        """For the first document. It comes before anybody could read that there is a wait."""
        self._forgetting = Waiting(self, lost_ms=_PATIENCE_MS)

        self.remedies = Remedies(main=True)
        self.connect_it = Button("", "main")
        self.usual = _UsualDay()
        self.estimate = on_off(store, _ESTIMATE, "Estimate focus and strain", _FROM)
        self.silent, self.hard = Silent(), Hard()
        self.there, self.cameras = There(store), Cameras(store)
        self.forget = LastQuestion("Forget what it knows", _FORGET, "Forget it", "Keep it")

        helps, self._rows = Bar(), QWidget()
        helps.put(self.connect_it)
        self.column.put(helps, SNUG)
        listed = Column(self._rows)
        for row in (self.estimate, self.silent, self.hard, self.there, self.cameras):
            listed.put(row)
        for part, gap in (
            (self.remedies, SNUG), (self.usual, SECTION), (self._rows, SECTION), (self.forget, SECTION),
        ):
            self.add(part, gap)
        self._connect()
        self._draw()

    def _connect(self) -> None:
        self.remedies.wanted.connect(self.remedy_wanted)
        for button in (self.connect_it, self.silent.connect_it):
            button.clicked.connect(lambda: self.place_wanted.emit("programs"))
        self.hard.said.connect(self.said)
        self.there.acted.connect(self.camera_access_wanted)
        self.forget.agreed.connect(self._forget)
        self._forgetting.lost.connect(lambda: self.apply_forgotten(False))
        for changed in (self._first.slow, self.seen.changed):
            changed.connect(self._draw)
        self.destroyed.connect(self._store.listen(self._draw))

    # -- what comes ---------------------------------------------------------

    def apply(self, view: FocusView) -> None:
        """An older one says nothing about now."""

        if self._view is None or view.rev >= self._view.rev:
            self._view = view
            self._draw()

    def apply_forgotten(self, gone: bool) -> None:
        """What became of the wish to forget. If it is not ``gone``, nobody can tell."""

        self._forgetting.end()
        self.forget.ask.button.set_busy(False)
        self.forget.why.give(_GONE if gone else _PERHAPS)

    def _forget(self) -> None:
        self.forget.why.give("")
        self.forget.ask.button.set_busy(True, WAITS)
        self._forgetting.begin()
        self.forget_wanted.emit()

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Neither a question nor what was said about a press waits for somebody to come back."""

        super().hideEvent(event)
        if not event.spontaneous():
            self.forget.ask.close_question()
            self.forget.why.give("")

    # -- drawing ------------------------------------------------------------

    def _draw(self) -> None:
        away = self._store.away
        if away is not None:
            self._view = None
        elif self._view is None and self.seen.now and not self._first.stage:
            self._first.begin()
        known = self._view is not None
        if known or away is not None:
            self._first.end()
        view = self._now()
        self.first_line.tell(view.title)
        self.about.setText(view.text)
        self.remedies.offer(away.remedies if away is not None else ())
        self.connect_it.setText("" if view.silent else view.connect)
        self.usual.tell(view.usual, view.usual_note)
        self.silent.tell_which(view.silent, view.connect)
        self.hard.tell_how(view.hard)
        self.there.tell_how(view.look)
        wanted = view.look is not None and self._store.now.look_if_there
        self.cameras.offer(view.look.cameras if view.look is not None and wanted else ())
        for part, there in (
            (self.usual, view.usual is not None), (self._rows, known or away is not None),
            (self.silent, bool(view.silent)), (self.hard, view.hard is not None),
            (self.there, view.look is not None), (self.forget, known),
        ):
            self.have(part, there)

    def _now(self) -> FocusView:
        """The document, or what is said while there is none."""

        away = self._store.away
        if away is not None:
            return FocusView(rev=0, title=away.title, text=away.text)
        waits = self._first.stage in ("long", "lost")
        return self._view or FocusView(rev=0, title=MOMENT if waits else "", text="")


class _UsualDay(QWidget):
    """A day like most of theirs. How to read it stands above it: without that it would be taken
    for today."""

    def __init__(self) -> None:
        super().__init__()
        self.note = Text("", "body", "ink_2")
        self.line = Timetable(_NO_DAY, "window", margin=_INDENT)
        column = Column(self)
        column.put(self.note)
        column.put(self.line, SNUG)

    def tell(self, usual: Table | None, note: str) -> None:
        self.note.setText(note)
        if usual is not None:
            self.line.set_table(usual)


__all__ = ["FocusPage"]
