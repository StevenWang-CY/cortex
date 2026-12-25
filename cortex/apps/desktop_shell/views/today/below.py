"""What stands under the day's line: how the day was, once it is over, and what to carry on with."""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtGui import QHideEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BUTTON_HEIGHT, HAIR, SNUG, TIGHT
from cortex.apps.desktop_shell.theme.palette import Ink
from cortex.apps.desktop_shell.theme.typeface import Role, face
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rows import Entries, Item
from cortex.apps.desktop_shell.ui.text import LiveText, Text, say
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import PickUp

_PICK_UP: Final = "Pick up"
_NOT_SET: Final = "Cortex didn’t answer. Tomorrow does not begin there yet."


class _Label(Text):
    """Words that stand where a button would have its own: one can take the place of the other,
    or stand beside it, and nothing moves."""

    def __init__(self, text: str, role: Role, ink: Ink) -> None:
        super().__init__(text, role, ink)
        letters = face(role)
        above = Button("").baseline - letters.baseline
        self.setContentsMargins(0, above, 0, BUTTON_HEIGHT - letters.line - above)


class Evening(Group):
    """What the day was like, a line for each fact, and where tomorrow could begin: a row with a
    ring before it. Once it was pressed the ring is full, and tomorrow begins there."""

    chosen = Signal(str)

    def __init__(self) -> None:
        super().__init__("What the day was like")
        self.facts = [Text("", "body", "ink_2") for _ in range(2)]
        self.begin = Entries()
        self.said = LiveText("", "body", "ink_2", aloud=True)
        self._offered: PickUp | None = None
        self._waiting = Waiting(self)
        self._waiting.lost.connect(self._nobody_answered)
        self.begin.picked.connect(self._choose)
        column = Column(self)
        for fact in self.facts:
            column.put(fact, TIGHT)
        column.put(self.begin, SNUG)
        column.put(self.said, TIGHT)

    def tell(self, told: tuple[str, ...], begin: PickUp | None) -> None:
        for index, part in enumerate(self.facts):
            part.setText(told[index] if index < len(told) else "")
        if begin != self._offered:
            self.said.tell("")
        if self._waiting.on and begin is not None and begin.note:
            say(self, begin.note)
        self._offered = begin
        self._waiting.hear(begin)
        self.begin.set_items([replace(_item(begin), chosen=begin.note is not None)] if begin else [])
        present(self, bool(told or begin))

    def _choose(self, place: str) -> None:
        if not self._waiting.on:
            self.said.tell("")
            self._waiting.begin(self._offered)
            self.chosen.emit(place)

    def _nobody_answered(self) -> None:
        self.said.tell(_NOT_SET)

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        if not event.spontaneous():
            self.said.tell("")
        super().hideEvent(event)


class PickUps(Group):
    """Things to carry on with here: any one of them, or all at once. What comes of a press is
    on the card with the suggestion. Nothing changes here."""

    picked = Signal(object)

    AGAIN: Final = 5.0
    """Seconds after which the same row can be pressed once more. Before, it would open twice."""

    def __init__(self) -> None:
        super().__init__(_PICK_UP)
        self.at_once = Button("Continue here")
        self.rows = Entries()
        self._pressed: dict[str, float] = {}
        """When a row was pressed last, by its id."""
        head = Bar()
        head.put(_Label(_PICK_UP, "small", "ink_3"))
        head.put(self.at_once, far=True)
        column = Column(self)
        column.put(head)
        column.put(self.rows, HAIR)
        self.rows.picked.connect(self._pick)
        self.at_once.clicked.connect(
            lambda: self._pick(*(entry.item.id for entry in self.rows.entries))
        )

    def tell(self, rows: tuple[PickUp, ...], continue_from: str) -> None:
        """``continue_from`` is the Mac they are all from, if all can be opened at once."""

        self.rows.set_items([_item(row) for row in rows])
        self.at_once.set_about(continue_from)
        # Of a single row, that would be the row over again.
        present(self.at_once, bool(continue_from) and len(rows) > 1)
        present(self, bool(rows))

    def _pick(self, *ids: str) -> None:
        now = time.monotonic()
        self._pressed = {one: at for one, at in self._pressed.items() if now - at < self.AGAIN}
        anew = tuple(one for one in ids if one not in self._pressed)
        if anew:
            self._pressed |= dict.fromkeys(anew, now)
            self.picked.emit(anew)


def _item(row: PickUp) -> Item:
    return Item(row.id, row.title, row.note or row.detail, opens=row.note is None)


__all__ = ["Evening", "PickUps"]
