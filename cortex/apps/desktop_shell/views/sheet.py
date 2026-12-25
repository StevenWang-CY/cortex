"""A sheet over other programs' windows that disturbs none of them."""

from __future__ import annotations

from cortex.apps.desktop_shell.ui.window import FloatingSheet
from cortex.apps.desktop_shell.views import over_others


class SheetOverOthers(FloatingSheet):
    """What somebody types goes on being typed in their own window, and when this goes, everything is
    as it was."""

    def __init__(self, what: str) -> None:
        self._apart = False
        self._before: object = None
        """The program that was in front, if this had to take its place."""
        super().__init__(what)

    def hide(self) -> None:
        before, self._before = self._before, None
        with over_others.gone_quietly(before):
            super().hide()

    def _dress_native(self) -> None:
        super()._dress_native()
        self._apart = over_others.stand_apart(self)

    def raise_(self) -> None:
        """It lies above everything as it is. With this, Qt brings all of Cortex to the front."""

        if not self._apart:
            self._before = over_others.in_front() or self._before
            super().raise_()


__all__ = ["SheetOverOthers"]
