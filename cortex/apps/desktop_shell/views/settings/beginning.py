"""How one more Mac comes in, or this one: the buttons that begin it, and what is to be typed."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, TIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.ask import NEVER
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, hand_on, is_by_key
from cortex.apps.desktop_shell.views.settings import linking
from cortex.apps.desktop_shell.views.settings.leaf import WAITS, Paragraph, Reason
from cortex.apps.desktop_shell.views.settings.macs_sight import RELAY, Begun, Doing, Way


class Beginning(QWidget):
    """``pressed`` brings a press for the daemon, ``wanted`` what somebody would like to do next."""

    pressed = Signal(object)
    wanted = Signal(str)
    page_wanted = Signal(str)

    def __init__(self, rest: QWidget) -> None:
        """``rest`` gets the keyboard if what has it goes, and nobody has pressed anything."""

        super().__init__()
        self._rest = rest
        self._shown = Begun()
        self._why = ""
        self.form: Form | None = None
        self.buttons: list[Button] = []
        self._part: QWidget = QWidget()
        self._holder = Column()
        self._holder.put(self._part)
        self.why = Reason()
        column = Column(self)
        column.put(self._holder)
        column.put(self.why, TIGHT)

    def show_begun(self, begun: Begun, known_relay: str) -> None:
        """What is there already stays, with whatever has been typed into it."""

        if begun == self._shown:
            return
        at, before = self.window().focusWidget(), self._part
        here = at.words if isinstance(at, Button) and before.isAncestorOf(at) else ""
        by_key = is_by_key(at)
        self._shown, self.form, self.buttons = begun, None, []
        if begun.form:
            self.form = self._new_form(begun.form, known_relay)
            self.form.given_up.connect(lambda: self.wanted.emit(""))
        self._part = self.form or self._bar(begun)
        self._holder.set_parts([self._part])
        self._part.show()
        same = next((one for one in self.buttons if one.words == here), None)
        if same is not None:
            give_keyboard(same, by_key=by_key)
        hand_on(before, self._rest)
        before.hide()
        before.deleteLater()

    def take_keyboard(self, *, by_key: bool) -> None:
        """Somebody has just asked for this, so they go on here."""

        first = self.form.fields[0].line if self.form is not None else next(iter(self.buttons), None)
        if first is not None:
            give_keyboard(first, by_key=by_key)
            deafen(first)

    def tell(self, *, waits: bool, why: str) -> None:
        """Whether something that was pressed here has no answer yet, and why the last came to
        nothing. That is said once: whoever goes on typing has read it."""

        if self.form is not None:
            self.form.go.set_busy(waits, self.form.waiting)
        elif self.buttons:
            self.buttons[0].set_busy(waits, WAITS)
        if self.form is not None and why and why != self._why:
            self.form.refuse(why)
        self._why = why
        self.why.give("" if self.form is not None else why)

    def _bar(self, begun: Begun) -> QWidget:
        whole = QWidget()
        bar = Bar(whole)
        for index, way in enumerate(begun.ways):
            button = Button(way.label, "main" if begun.main and not index else "plain")
            button.clicked.connect(lambda _=False, way=way: self._go(way))
            bar.put(button)
            self.buttons.append(button)
        if begun.aside:
            bar.put(Text(begun.aside, "body", "ink_3"))
        return whole

    def _go(self, way: Way) -> None:
        if way.to is None:
            self.pressed.emit(linking.ShowCode())
        else:
            self.wanted.emit(way.to)

    # -- the forms ----------------------------------------------------------

    def _new_form(self, doing: Doing, known_relay: str) -> Form:
        if doing == "beginning":
            form = Form(RELAY, (
                Blank("Relay", "relay.example.org", linking.relay_address),
                Blank("Door key", "You chose it when you set up the relay", linking.door_key, secret=True),
            ), "Show a code", WAITS)
            guide = Button("How to run a relay")
            guide.clicked.connect(lambda: self.page_wanted.emit(linking.RELAY_GUIDE))
            form.bar.put(guide, far=True)
            form.filled.connect(lambda read: self.pressed.emit(linking.ShowCode(*read)))
        elif doing == "entering":
            form = Form(
                "The other Mac shows it when you press “Link another Mac” there, under Settings,"
                " Your Macs. Both of its lines belong here.",
                (Blank(
                    "Code", "relay.example.org/K7QM-2XPD-9RTW-4HNB",
                    lambda typed: linking.use_code(typed, known_relay),
                ),),
                "Link this Mac", "Linking…",
            )
            form.filled.connect(lambda read: self.pressed.emit(read[0]))
        else:
            form = Form(
                "", (Blank("New door key", "", linking.door_key, secret=True),), "Use this key", "Trying it…"
            )
            form.filled.connect(lambda read: self.pressed.emit(linking.GiveKey(read[0])))
        return form


@dataclass(frozen=True, slots=True)
class Blank:
    """One line to fill in. ``read`` raises a ValueError with a sentence for the person."""

    label: str
    hint: str
    read: Callable[[str], object]
    secret: bool = False


class Form(QWidget):
    """A few lines and what they are for. ``filled`` brings what was read from them."""

    filled = Signal(object)
    given_up = Signal()

    def __init__(self, about: str, blanks: Sequence[Blank], act: str, waiting: str) -> None:
        super().__init__()
        self._blanks = tuple(blanks)
        self.waiting = waiting
        self.fields = [Field(blank.label, hint=blank.hint, secret=blank.secret) for blank in blanks]
        self.go = Button(act, "main")
        self.go.clicked.connect(self.send)
        leave = Button(NEVER)
        leave.clicked.connect(self.given_up)
        self.bar = Bar()
        self.bar.put(self.go)
        self.bar.put(leave)
        column = Column(self)
        if about:
            column.put(Paragraph(about))
        for index, (blank, field) in enumerate(zip(self._blanks, self.fields, strict=True)):
            label = Text(blank.label, "small", "ink_3", most=1)
            label.setBuddy(field.line)
            column.put(label, BLOCK if about or index else 0)
            column.put(field, 2)
            field.line.returnPressed.connect(self.send)
        column.put(self.bar, BLOCK)

    def send(self) -> None:
        """Read all of it. The first line that makes no sense says why, and nothing is sent."""

        if self.go.busy:
            return
        read = []
        for blank, field in zip(self._blanks, self.fields, strict=True):
            try:
                read.append(blank.read(field.text))
            except ValueError as error:
                field.refuse(str(error))
                field.line.setFocus(Qt.FocusReason.OtherFocusReason)
                return
        self.filled.emit(read)

    def refuse(self, why: str) -> None:
        """It was sent, and came to nothing."""

        self.fields[0].refuse(why)

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Escape first takes back what was typed, then the form, and only then the window."""

        if event.key() == Qt.Key.Key_Escape:
            self.given_up.emit()
            return
        super().keyPressEvent(event)


__all__ = ["Beginning", "Blank", "Form"]
