"""What a page shows when it has nothing to show: empty, waiting, or in trouble."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.button import Button, ButtonKind
from cortex.apps.desktop_shell.ui.text import Text, say


class StateView(QWidget):
    """A sentence, what it means, and what to press, if anything helps."""

    acted = Signal()

    def __init__(
        self, title: str, detail: str = "", act: str = "", *, kind: ButtonKind = "plain"
    ) -> None:
        super().__init__()
        self.title = Text("", "head", "ink")
        self.detail = Text("", "body", "ink_2")
        self.button = Button("", kind)
        self.button.clicked.connect(self.acted)
        bar = Bar()
        bar.put(self.button)
        column = Column(self)
        column.put(self.title)
        column.put(self.detail, HAIR)
        column.put(bar, SNUG)
        self._show(title, detail, act)

    def tell(self, title: str, detail: str = "", act: str = "") -> None:
        """Something changed. Those who listen hear it when they are done listening."""

        if (title, detail, act) == (self.title.text(), self.detail.text(), self.button.words):
            return
        self._show(title, detail, act)
        if self.isVisible():
            say(self.title, f"{title} {detail}".strip())

    def _show(self, title: str, detail: str, act: str) -> None:
        self.title.setText(title)
        self.detail.setText(detail)
        self.button.setText(act)
