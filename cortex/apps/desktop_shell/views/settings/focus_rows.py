"""The rows of "Focus and strain", besides the switch: who is silent, that it is hard going, and
whether the camera may look."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views.settings.leaf import WAITS, Setting, Told
from cortex.apps.desktop_shell.views.settings.store import NOT_TAKEN, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import CameraChoice, HardRow, LookRow, SaidAct

_LOOKS: Final = (
    "When your hands are still, the camera opens for two or three seconds to see if you are there."
    " At\u00a0most\u00a0twice an hour, and no picture is kept."
)
_NONE_CHOSEN: Final = "Choose one"


class Silent(Row):
    """A browser or an editor does not say what is in it, and here is what helps."""

    def __init__(self) -> None:
        self.connect_it = Button("")
        super().__init__("", "", self.connect_it)

    def tell_which(self, silent: str, connect: str) -> None:
        self.title.setText(silent)
        self.connect_it.setText(connect)
        self.connect_it.set_about(silent)


class Hard(Told):
    """Somebody can say that it is hard going, and take that back."""

    said = Signal(object)
    """A ``SaidAct``. The document that follows from it is the answer."""

    def __init__(self) -> None:
        self.press = Button("")
        super().__init__("It is hard going", "", self.press)
        self.press.clicked.connect(self._say)
        self._row: HardRow | None = None
        self._answer = Waiting(self)
        self._answer.lost.connect(self._lose)

    def tell_how(self, row: HardRow | None) -> None:
        if row is None or row == self._row:
            return
        answered, self._row = self._answer.on, row
        self._rest()
        self.set_help(row.text)
        self.press.setText(row.label)
        if answered:
            say(self.help, row.text)

    def _say(self) -> None:
        if self._row is not None:
            self.tell("")
            self.press.set_busy(True, WAITS)
            self._answer.begin()
            self.said.emit(SaidAct(word="hard", take_back=self._row.said))

    def _rest(self) -> None:
        self._answer.end()
        self.press.set_busy(False)
        self.tell("")

    def _lose(self) -> None:
        self._rest()
        self.tell(as_said(NOT_TAKEN))


class There(Setting):
    """Whether the camera may look. It is off until somebody wants it."""

    def __init__(self, store: Store) -> None:
        self._row, self._refused = LookRow(), ""
        self.switch = Switch()
        self.switch.clicked.connect(lambda on: store.change("look_if_there", on))
        super().__init__(
            store, "look_if_there", "Check that you’re there", _LOOKS, self.switch, self.switch.setChecked
        )

    def tell_how(self, row: LookRow | None) -> None:
        self._row = row or LookRow()
        present(self.switch, self._row.there)
        self.tell(self._refused, in_view=False)

    def tell(self, why: str, act: str = "", *, in_view: bool = True) -> None:
        """That macOS forbids it is a trouble for whoever has switched it on. Everybody else reads
        it before they do."""

        self._refused, row = why, self._row
        forbidden = bool(row.allow) and self.switch.isChecked()
        self.set_help(" ".join(filter(None, (
            _LOOKS if row.there else "", "" if forbidden else row.note,
        ))))
        if why or not forbidden:
            super().tell(why, in_view=in_view)
        else:
            super().tell(row.note, row.allow, in_view=in_view)


class Cameras(QWidget):
    """Which one it looks with, if there is a choice."""

    def __init__(self, store: Store) -> None:
        super().__init__()
        self._store = store
        self._column = Column(self)
        self._offered: tuple[CameraChoice, ...] = ()
        self.which: Ask | None = None
        self.row: Setting | None = None
        self.hide()

    def offer(self, cameras: tuple[CameraChoice, ...]) -> None:
        """Another choice is another question, so it has a row of its own."""

        if cameras == self._offered:
            return
        self._offered, before = cameras, self.row
        self.which = self.row = None
        if cameras:
            self.which = Ask("", "Which camera", [(camera.name, camera.id) for camera in cameras])
            self.row = self._row_for(cameras, self.which)
        self._column.set_parts([self.row] if self.row is not None else [])
        if before is not None:
            before.hide()
            before.deleteLater()
        present(self, bool(cameras))

    def _row_for(self, cameras: tuple[CameraChoice, ...], which: Ask) -> Setting:
        names = {camera.id: camera.name for camera in cameras}
        used = next((camera.id for camera in cameras if camera.chosen), "")
        which.answered.connect(lambda camera: self._store.change("camera", camera))

        def show(chosen: str) -> None:
            """One that was left at the desk is not among them. Then another one is used."""

            now = chosen if chosen in names else used
            which.button.setText(names.get(now, _NONE_CHOSEN))
            which.holds = (names[now], now) if now else None

        return Setting(self._store, "camera", "Camera", "", which, show)


__all__ = ["Cameras", "Hard", "Silent", "There"]
