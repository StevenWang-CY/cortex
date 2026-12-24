"""What went to Claude in the last seven days, to be read afterwards."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.quoted import Quoted
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, hand_on
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, WIDEST, Leaf
from cortex.libs.schemas.views import WentRow, WentView


class WhatWent(QWidget):
    """``wanted`` asks Cortex, with ``True`` to have it forget everything first. It answers with
    ``apply``. ``left``: somebody wants to go back to where they were."""

    wanted = Signal(bool)
    left = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.page = Leaf(aloud=True)
        self._list = QWidget()
        self._column = Column(self._list)
        self.rows: list[Entry] = []
        self.page.add(self._list, SNUG)
        self.leave = Button("Back")
        self.leave.clicked.connect(self.left)
        self.forget = Ask(
            "Forget it", "Whether to forget what went to Claude", [("Forget all of it", True)],
            kind="stop",
        )
        self.forget.answered.connect(lambda _: self.wanted.emit(True))
        acts, line = QWidget(), Bar()
        acts.setMaximumWidth(WIDEST)
        line.put(self.leave)
        line.put(self.forget)
        below = Column(acts, side=SIDE, bottom=BLOCK)
        below.put(Edge(self.page))
        below.put(line, SNUG)
        whole = Column(self)
        whole.put(self.page, takes_the_rest=True)
        whole.put(acts)

    def apply(self, went: WentView) -> None:
        self.page.first_line.tell(went.title)
        self.page.about.setText(went.text)
        known = {entry.row: entry for entry in self.rows}
        self.rows = [known.pop(row) if row in known else Entry(row) for row in went.rows]
        for gone in known.values():
            hand_on(gone, self.leave)
            gone.hide()
            gone.deleteLater()
        self._column.set_parts(self.rows)
        self.page.have(self._list, bool(self.rows))
        if not self.rows:
            hand_on(self.forget, self.leave)
        present(self.forget, bool(self.rows))

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.left.emit()
            return
        super().keyPressEvent(event)

    def take_keyboard(self, *, by_key: bool) -> None:
        """Somebody comes here with it. The same key once more is to do nothing."""

        give_keyboard(self.leave, by_key=by_key)
        deafen(self.leave)


class Entry(QWidget):
    """One of them. Its words are set only once somebody wants to read them."""

    def __init__(self, row: WentRow) -> None:
        super().__init__()
        self.row = row
        self.open = Button("Read it")
        self.open.clicked.connect(self._turn)
        self._whole: Group | None = None
        self._column = Column(self)
        self._column.put(Row(row.title, row.line, self.open))

    def _turn(self) -> None:
        if self._whole is None:
            self._whole = _whole(self.row)
            self._column.put(self._whole)
            self._whole.show()
        else:
            present(self._whole, not self._whole.isVisibleTo(self))
        self.open.setText("Put it away" if self._whole.isVisibleTo(self) else "Read it")


def _whole(row: WentRow) -> Group:
    whole = Group("Word for word")
    words = Quoted()
    words.quote(row.words)
    column = Column(whole, bottom=BLOCK)
    column.put(words)
    column.put(Text(row.came, "body", "ink_2"), SNUG)
    if row.reply:
        reply = Quoted()
        reply.quote(row.reply)
        column.put(reply, HAIR)
    return whole


__all__ = ["Entry", "WhatWent"]
