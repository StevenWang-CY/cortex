"""Hours that are quiet because Cortex has found something out about them."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Signal

from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.settings.leaf import Told
from cortex.apps.desktop_shell.views.settings.store import NOT_TAKEN, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import FindingAct
from cortex.services.presentation.findings import DeepestHours, tell_hours
from cortex.services.presentation.words import Calendar


class Found(Told):
    """Which they are and why, and a way to let go of them. ``let_go`` brings a ``FindingAct``.

    They stand among the strokes of the week, too. Here is only what a stroke cannot say.
    """

    let_go = Signal(object)

    def __init__(self, calendar: Callable[[], Calendar]) -> None:
        self._press = Button("Undo")
        super().__init__("", "", self._press)
        self._calendar = calendar
        self._name = ""
        self.hours: tuple[int, int] | None = None
        self._answer = Waiting(self)
        self._answer.lost.connect(self._not_taken)
        self._press.clicked.connect(self._let_go)

    def show_hours(self, hours: tuple[int, int] | None) -> None:
        """The same again is no answer to a press."""

        if hours == self.hours:
            return
        self.hours = hours
        self._answer.end()
        self._press.set_busy(False)
        self.tell("")
        if hours is not None:
            finding = tell_hours(DeepestHours(*hours, 0, 0, "kept"), self._calendar())
            self._name = finding.id
            self._press.setText(finding.label)
            self.title.setText(finding.title)
            self.set_help(finding.text)

    def _let_go(self) -> None:
        self.tell("")
        self._press.set_busy(True)
        self._answer.begin()
        self.let_go.emit(FindingAct(id=self._name, act="let_go"))

    def _not_taken(self) -> None:
        self._press.set_busy(False)
        self.tell(as_said(NOT_TAKEN))


__all__ = ["Found"]
