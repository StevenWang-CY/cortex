"""What goes along with a request: in a line, and unfolded to choose from."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import SNUG
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.claude.what_goes import KINDS, LONGEST_NOTE, NOTICED, Choice
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.libs.schemas.views import KindView
from cortex.services.presentation.words import sentence


class Along(QWidget):
    """Whatever is chosen here counts at once: the request under it is made anew.

    Which kinds may go is remembered for the next request, by ``keep``. A note is for one.
    """

    changed = Signal()

    TYPING_MS = 600
    """After so long without another letter somebody wants to see their note among the words."""

    def __init__(self, keep: Callable[[Mapping[str, bool]], None]) -> None:
        super().__init__()
        self._keep = keep
        self._along = ""
        self._fixed = False
        """They ask about what was noticed, so that is among it whatever else is."""
        self.change = Button("Change")
        self.change.clicked.connect(lambda: self.unfold(not self.is_open))
        self.line = Row("What goes along", "", self.change)
        self.switches = {kind.id: Switch() for kind in KINDS}
        self._rows = {kind.id: Row(kind.name, kind.help, self.switches[kind.id]) for kind in KINDS}
        self._always = Row(KINDS[0].name, KINDS[0].help, Text("always", "body", "ink_3"))
        self.note = Field("Your note", hint="Add a note for this one request")
        self.note.line.setMaxLength(LONGEST_NOTE)
        self._list = Group("What may go to Claude")
        inside = Column(self._list)
        for row in (self._always, *self._rows.values()):
            inside.put(row)
        inside.put(self.note, SNUG)
        whole = Column(self)
        whole.put(self.line)
        whole.put(self._list)
        for switch in self.switches.values():
            switch.clicked.connect(self._choose)
        self._typing = QTimer(self, singleShot=True, interval=self.TYPING_MS)
        self._typing.timeout.connect(self.changed)
        self.note.line.textChanged.connect(lambda _: self._typing.start())
        self.note.committed.connect(lambda _: self._have_the_note())
        self.unfold(False)

    # -- what somebody chooses ----------------------------------------------

    @property
    def is_open(self) -> bool:
        return self._list.isVisibleTo(self)

    @property
    def choice(self) -> Choice:
        chosen = {name for name, switch in self.switches.items() if switch.isChecked()}
        return Choice(frozenset(chosen | {NOTICED} if self._fixed else chosen), self.note.text)

    def begin(self, kinds: Mapping[str, bool], *, fixed: bool = False, example: bool = False) -> None:
        """For another request. ``fixed``: it is about what was noticed. An ``example`` is, too, and
        those like it have no note, because nobody reads them first.

        Whoever has never chosen anything has the list before them.
        """

        self._fixed = fixed = fixed or example
        for name, switch in self.switches.items():
            switch.setChecked(bool(kinds.get(name)))
        present(self._always, fixed)
        present(self._rows[NOTICED], not fixed)
        self.note.line.clear()
        self.note.commit()
        self._typing.stop()
        present(self.note, not example)
        self.unfold(not self.choice.kinds - {NOTICED})

    def unfold(self, wide: bool) -> None:
        if not wide:
            hand_on(self._list, self.change)
        present(self._list, wide)
        self.change.setText("Done" if wide else "Change")
        self._say()

    def _choose(self) -> None:
        chosen = {name for name, switch in self.switches.items() if switch.isChecked()}
        self._keep(Choice(frozenset(chosen)).selection)
        self.changed.emit()

    def _have_the_note(self) -> None:
        if self._typing.isActive():
            self._typing.stop()
            self.changed.emit()

    # -- what became of it --------------------------------------------------

    def tell(self, along: str, kinds: Sequence[KindView]) -> None:
        self._along = along
        notes = {kind.id: kind.note for kind in kinds}
        for kind in KINDS:
            about = " ".join(part for part in (kind.help, sentence(notes.get(kind.id, ""))) if part)
            self._rows[kind.id].set_help(about)
            if kind.id == NOTICED:
                self._always.set_help(about)
        self._say()

    def _say(self) -> None:
        """Unfolded, the list says all of it at length."""

        self.line.set_help("" if self.is_open else self._along)


__all__ = ["Along"]
