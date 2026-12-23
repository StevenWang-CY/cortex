"""What the page "Your Macs" is put together from, besides the Macs themselves: a trouble, a code,
what they share, a last question.

Each has a ``why`` or a row's ``trouble``: what is said there if a press came to nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import HAIR, SNUG, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.views.settings.leaf import (
    CopyButton,
    Paragraph,
    Reason,
    Section,
    Told,
)
from cortex.libs.schemas.views import InvitationView, MacsView
from cortex.services.presentation.words import Calendar


class Holder(QWidget):
    """A place that something can come to."""

    def __init__(self) -> None:
        super().__init__()
        self._column = Column(self)

    def take(self, part: QWidget) -> None:
        self._column.put(part)
        part.show()


class Line(QWidget):
    """Buttons beside one another, each no wider than its words."""

    def __init__(self, *buttons: Button) -> None:
        super().__init__()
        self.buttons = buttons
        self.why = Reason()
        bar, column = Bar(), Column(self)
        for button in buttons:
            bar.put(button)
        column.put(bar)
        column.put(self.why, HAIR)


class Trouble(StateView):
    """Something is wrong with the link, and here is what helps."""

    def __init__(self) -> None:
        super().__init__("", kind="main")
        self.why = Reason()
        layout = self.layout()
        assert isinstance(layout, Column)
        layout.put(self.why, HAIR)


# -- the code ---------------------------------------------------------------


class Code(QWidget):
    """What is to be typed on the other Mac, large enough to be read from there."""

    hidden = Signal()

    def __init__(self, calendar: Callable[[], Calendar]) -> None:
        super().__init__()
        self._calendar = calendar
        self._whole = ""
        self.relay = Text("", "head", "ink")
        self.code = LiveText("", "lead")
        self.copy = CopyButton("Copy", lambda: self._whole)
        self.until = Text("", "body", "ink_3")
        self.hide_it = Button("Stop showing it")
        self.hide_it.clicked.connect(self.hidden)
        self.why = Reason()
        bar = Bar()
        for part in (self.copy, self.hide_it, self.until):
            bar.put(part)
        column = Column(self)
        column.put(self.relay)
        column.put(self.code, 2)
        column.put(Paragraph("There, they go under Settings, Your Macs, “Enter a code”."), SNUG)
        column.put(bar, TIGHT)
        column.put(self.why, HAIR)

    def tell(self, relay: str, invitation: InvitationView) -> None:
        self._whole = f"{relay}/{invitation.code}"
        self.relay.setText(f"{relay}/")
        # Letter by letter, for those who listen and type.
        self.code.tell(invitation.code, ", ".join(" ".join(four) for four in invitation.code.split("-")))
        self.until.setText(f"Until {self._calendar().clock(invitation.until)}")


# -- what they share --------------------------------------------------------


class Switched(Told):
    """A row with a switch, for whoever draws the document."""

    def __init__(self, title: str, help: str = "") -> None:
        self.control = Switch()
        super().__init__(title, help, self.control)


Shared = Literal["day", "goals", "workspace"]


class Sharing(Section):
    """Three things can be kept from the other Macs. A pause cannot, so it has no switch."""

    switched = Signal(str, bool)

    def __init__(self) -> None:
        super().__init__("What they share")
        self.rows: dict[Shared, Switched] = {
            "day": Switched("Your day and its totals", "Times only, never what you typed or read."),
            "goals": Switched("Goals"),
            "workspace": Switched("Open tabs and file, so you can carry on elsewhere", "Kept for one day."),
        }
        for what, row in self.rows.items():
            row.control.clicked.connect(lambda on, what=what: self.switched.emit(what, on))
        always = Row(
            "Pause and quiet hours", "Pausing one pauses all.", Text("Always", "body", "ink_3")
        )
        self.add(always, *self.rows.values(), gap=6)

    def apply(self, view: MacsView, *, linked: bool) -> None:
        self.heading.tell("What they share" if linked else "What they will share")
        shares: dict[Shared, bool] = {
            "day": view.shares_day, "goals": view.shares_goals, "workspace": view.shares_workspace,
        }
        for what, on in shares.items():
            self.rows[what].control.setChecked(on)


# -- what cannot be taken back ----------------------------------------------


class LastQuestion(QWidget):
    """A press that is not taken back asks first, and says what it means."""

    agreed = Signal()

    def __init__(self, label: str, meaning: str, yes: str, no: str) -> None:
        super().__init__()
        self.meaning = Text(meaning, "body", "ink")
        self.ask = Ask(label, meaning, [(yes, True)], no, kind="stop")
        self.ask.opened.connect(lambda open_: present(self.meaning, open_))
        self.ask.answered.connect(lambda _: self.agreed.emit())
        self.why = Reason()
        column = Column(self)
        column.put(self.meaning)
        column.put(self.ask, HAIR)
        column.put(self.why, HAIR)
        present(self.meaning, False)


__all__ = [
    "Code", "Holder", "LastQuestion", "Line", "Sharing", "Switched", "Trouble",
]
