"""One of the Macs in the list."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import HAIR
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.rule import Rule
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.settings.leaf import Told
from cortex.libs.schemas.views import MacView

_LONGEST_NAME: Final = 60
_UNLINKED: Final = "From then on it gets nothing new. What it has, it keeps."


class MacRow(QWidget):
    """Its name, how it stands, and what can be done: this one can be renamed, another unlinked.

    A ``bare`` one is only a name: Cortex is not there to say more, or to do anything.
    """

    renamed = Signal(str)
    unlinked = Signal()

    def __init__(self, mac: MacView, *, alone: bool, bare: bool = False) -> None:
        super().__init__()
        self.kind = _kind(mac, alone, bare)
        self._mac = mac
        self._bare = bare
        self.rename = Button("Rename") if mac.here and not bare else None
        self.unlink = None if mac.here or mac.unlinking or bare else Ask(
            "Unlink", f"Unlink {mac.label}? {_UNLINKED}", [("Unlink it", True)], "Keep it", kind="stop"
        )
        self.row = Told(
            mac.label, "" if bare else mac.line, self.rename or self.unlink, role="head",
            marked="" if alone or bare else "you are here",
        )
        self.why = self.row.trouble
        self._column = Column(self)
        self._column.put(self.row)
        self.naming: Naming | None = None
        if self.rename is not None:
            self.rename.clicked.connect(self.begin_naming)
        if self.unlink is not None:
            self.unlink.opened.connect(lambda _: self._say_how_it_stands())
            self.unlink.answered.connect(lambda _: self.unlinked.emit())

    @property
    def id(self) -> str:
        return self._mac.id

    def fits(self, mac: MacView, *, alone: bool, bare: bool) -> bool:
        """Whether this row can go on showing that Mac."""

        return self.kind == _kind(mac, alone, bare)

    def tell(self, mac: MacView, *, waits: bool) -> None:
        """How it is now, and whether something that was pressed here has no answer yet."""

        self._mac = mac
        self.row.title.setText(mac.label)
        if self.row.mark is not None:
            self.row.mark.setVisible(mac.in_use)
        if self.rename is not None:
            self.rename.set_about(mac.label)
            self.rename.set_busy(waits, "Renaming…")
        if self.unlink is not None:
            self.unlink.button.set_busy(waits, "Unlinking…")
        self._say_how_it_stands()

    def _say_how_it_stands(self) -> None:
        asking = self.unlink is not None and self.unlink.is_open
        self.row.set_help("" if self._bare else _UNLINKED if asking else self._mac.line)

    # -- renaming -----------------------------------------------------------

    def begin_naming(self) -> None:
        if self.naming is None:
            self.naming = Naming(self._mac.label)
            self.naming.done.connect(self._end_naming)
            self._column.put(self.naming)
            self.naming.show()
            self.naming.field.line.setFocus(Qt.FocusReason.OtherFocusReason)
            self.naming.field.line.selectAll()
            self.row.hide()

    def _end_naming(self, name: str) -> None:
        naming, self.naming = self.naming, None
        if naming is None or self.rename is None:
            return
        self.row.show()
        at = self.window().focusWidget()
        if at is not None and naming.isAncestorOf(at):
            # Nobody has gone elsewhere, so they are where they began.
            self.rename.setFocus(Qt.FocusReason.OtherFocusReason)
        naming.hide()
        naming.deleteLater()
        if name and name != self._mac.label:
            self.renamed.emit(name)


def _kind(mac: MacView, alone: bool, bare: bool) -> tuple[object, ...]:
    """What a row cannot change about itself. This Mac's can change its name, and does."""

    return mac.id, mac.here or mac.label, mac.unlinking, alone, bare


class Naming(QWidget):
    """The name as something to type in. Return keeps it, Escape does not."""

    done = Signal(str)
    """The new name, or nothing if it stays as it was."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self._before = name
        self.field = Field("Name of this Mac", name, role="head")
        self.field.line.setMaxLength(_LONGEST_NAME)
        self.field.line.editingFinished.connect(self._finish)
        column = Column(self, bottom=10)
        column.put(Rule())
        column.put(self.field, 10)
        column.put(Text("Your other Macs show it under this name.", "body", "ink_3"), HAIR)

    def _finish(self) -> None:
        self.done.emit(" ".join(self.field.text.split()))

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Escape comes here once there is nothing left in the field to take back."""

        if event.key() == Qt.Key.Key_Escape:
            self.done.emit("")
            return
        super().keyPressEvent(event)


__all__ = ["MacRow", "Naming"]
