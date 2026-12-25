"""The rows of "Camera": whether it may look by itself, and which one."""

from __future__ import annotations

from typing import Final

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.settings.leaf import Setting
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.views import CameraChoice, LookRow

_AT_WORK: Final = (
    "The camera stays open while you are at this Mac. Cortex sees whether you look at the screen, and"
    " reads your pulse and your breathing. No picture is kept, and nothing leaves this Mac."
)
_NOW_AND_THEN: Final = (
    "When your hands are still, the camera opens for two or three seconds to see if you are there."
    " At\u00a0most\u00a0twice an hour, and no picture is kept."
)
_NONE_CHOSEN: Final = "Choose one"


class _Looks(Setting):
    """Whether the camera may look by itself. It is off until somebody wants it."""

    def __init__(self, store: Store, name: str, title: str, about: str) -> None:
        self._row, self._refused, self._about = LookRow(), "", about
        self.switch = Switch()
        self.switch.clicked.connect(lambda on: store.change(name, on))
        super().__init__(store, name, title, about, self.switch, self.switch.setChecked)

    def tell_how(self, row: LookRow) -> None:
        self._row = row
        self.tell(self._refused, in_view=False)

    def tell(self, why: str, act: str = "", *, in_view: bool = True) -> None:
        """That macOS forbids it is a trouble for whoever has switched it on. Everybody else reads
        it before they do."""

        self._refused, row = why, self._row
        forbidden = bool(row.allow) and self.switch.isChecked()
        self.set_help(" ".join(filter(None, (self._about, "" if forbidden else row.note))))
        if why or not forbidden:
            super().tell(why, in_view=in_view)
        else:
            super().tell(row.note, row.allow, in_view=in_view)


class AtWork(_Looks):
    def __init__(self, store: Store) -> None:
        super().__init__(store, "look_at_work", "Look while I work", _AT_WORK)


class There(_Looks):
    def __init__(self, store: Store) -> None:
        super().__init__(store, "look_if_there", "Check that you’re there", _NOW_AND_THEN)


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


__all__ = ["AtWork", "Cameras", "There"]
