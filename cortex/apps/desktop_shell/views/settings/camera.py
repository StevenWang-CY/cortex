"""Camera: whether it is open and why, what Cortex sees of somebody, and what it may look for."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from cortex.apps.desktop_shell.theme.metrics import GUTTER, SECTION, SNUG, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.curves import Curves
from cortex.apps.desktop_shell.ui.face import Face
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.remedies import Remedies
from cortex.apps.desktop_shell.views.settings.camera_rows import AtWork, Cameras, There
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Section
from cortex.apps.desktop_shell.views.settings.look_now import LookNow
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas import realtime
from cortex.libs.schemas.realtime import LookView
from cortex.libs.schemas.views import CameraView, SeenDay, SeenRow
from cortex.services.presentation.words import Calendar

_OF_WHAT: Final = "Drawn from 76 points. The pictures themselves are gone within seconds."
_INDENT: Final = 16
"""From the edge of the page to the first hour, whose name may be as wide as "10 am"."""


class CameraPage(Leaf):
    """Draws a ``CameraView``, words included.

    ``look_wanted`` asks for a minute with the camera, or lets go of one: only somebody who presses
    for it opens it, never this page. ``camera_access_wanted`` is for the place in System Settings
    where it can be allowed. While Cortex is not there, only the switches are left.
    """

    look_wanted = Signal(bool)
    camera_access_wanted = Signal()

    def __init__(
        self, store: Store, *, calendar: Callable[[], Calendar], clock: Callable[[], int] = this_moment
    ) -> None:
        super().__init__(aloud=True)
        self._store = store
        self._view: CameraView | None = None
        self._first = Waiting(self)
        """For the first document. It comes before anybody could read that there is a wait."""

        self.remedies = Remedies(main=True)
        self.sight = _Sight()
        self.at_work, self.there, self.cameras = AtWork(store), There(store), Cameras(store)
        self.look = LookNow(self.seen, calendar=calendar, clock=clock)
        self.today = _Today()
        self._rows = QWidget()
        listed = Column(self._rows)
        for row in (self.at_work, self.there, self.cameras):
            listed.put(row)
        for part, gap in (
            (self.remedies, SNUG), (self.sight, SECTION), (self._rows, SECTION), (self.look, SECTION),
            (self.today, SECTION),
        ):
            self.add(part, gap)

        self.remedies.wanted.connect(self.remedy_wanted)
        self.look.wanted.connect(self.look_wanted)
        self.look.access_wanted.connect(self.camera_access_wanted)
        for looks in (self.at_work, self.there):
            looks.acted.connect(self.camera_access_wanted)
        self.back.connect(self.look.come_back)
        for changed in (self._first.slow, self.seen.changed):
            changed.connect(self._draw)
        self.destroyed.connect(store.listen(self._draw))
        self._draw()

    # -- what comes ---------------------------------------------------------

    def apply(self, view: CameraView) -> None:
        """An older one says nothing about now."""

        if self._view is None or view.rev >= self._view.rev:
            self._view = view
            self._draw()

    def apply_face(self, face: realtime.Face) -> None:
        """Where the points are at this moment."""

        if self._view is not None and self._view.open:
            self.sight.face.tell(face.points)

    def apply_look(self, look: LookView) -> None:
        """How it stands with the minute that somebody has asked for."""

        self.look.apply(look)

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
        self.sight.tell(view.seen)
        if not view.open:
            self.sight.face.let_go()
        there, chosen = view.look.there, self._store.now
        self.at_work.tell_how(view.look)
        self.there.tell_how(view.look)
        self.cameras.offer(view.look.cameras if chosen.look_at_work or chosen.look_if_there else ())
        self.today.tell(view.today)
        for part, is_there in (
            (self.sight, view.open), (self._rows, there and (known or away is not None)),
            (self.there, not chosen.look_at_work), (self.look, known and view.minute),
            (self.today, view.today is not None),
        ):
            self.have(part, is_there)
        self.look.show_now()

    def _now(self) -> CameraView:
        """The document, or what is said while there is none."""

        away = self._store.away
        if away is not None:
            return CameraView(rev=0, title=away.title, text=away.text)
        waits = self._first.stage in ("long", "lost")
        return self._view or CameraView(rev=0, title=MOMENT if waits else "")


class _Sight(QWidget):
    """The face as lines, and beside it what is told of this moment."""

    def __init__(self) -> None:
        super().__init__()
        self.face = Face()
        beside = QWidget()
        self._column = Column(beside)
        self._rows: dict[str, tuple[Row, LiveText]] = {}
        self.note = Text(_OF_WHAT, "small", "ink_3")
        line = QHBoxLayout()
        line.setSpacing(GUTTER)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.face, 0, Qt.AlignmentFlag.AlignTop)
        line.addWidget(beside, 1, Qt.AlignmentFlag.AlignVCenter)
        whole = Column(self)
        whole.put(line)
        whole.put(self.note, TIGHT)

    def tell(self, seen: tuple[SeenRow, ...]) -> None:
        """A row stays where it is while only its words are others."""

        if tuple(self._rows) != tuple(row.name for row in seen):
            self._rows = {row.name: _row(row) for row in seen}
            self._column.set_parts([row for row, _ in self._rows.values()])
        for row in seen:
            self._rows[row.name][1].tell(row.said)


class _Today(Section):
    """What it has read since the morning. What there is to say about the thin line stands above it."""

    def __init__(self) -> None:
        super().__init__("Today")
        self.curves = Curves(margin=_INDENT)
        self.add(self.curves, gap=SNUG)

    def tell(self, today: SeenDay | None) -> None:
        if today is not None:
            self.about.setText(today.note)
            self.curves.tell(today)


def _row(seen: SeenRow) -> tuple[Row, LiveText]:
    said = LiveText(seen.said, "body", "ink_2")
    return Row(seen.name, "", said), said


__all__ = ["CameraPage"]
