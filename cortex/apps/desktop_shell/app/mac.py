"""What macOS asks of the program itself: to come back, and to go. What it tells everybody is in
``lid.py``.

It asks one object, and Qt puts its own there. Whoever was there before is still asked first,
and so this has to be there before Qt. Everything that ends a program on a Mac comes this way:
Command-Q, the Dock, and somebody who logs out or shuts the Mac down. The last two are called
off if a program says no, and wait if it asks for time.

An error of ours that went back into AppKit could end the program there and then. So none does.
"""

from __future__ import annotations

from typing import Any, Final, Protocol

from AppKit import NSAppleEventManager, NSApplication, NSObject

from cortex.apps.desktop_shell.app.lid import Lid
from cortex.apps.desktop_shell.app.menus import menus
from cortex.apps.desktop_shell.mistakes import apart
from cortex.libs.schemas.realtime import MacNews

_LATER: Final = 2
"""``NSTerminateLater``: macOS waits until it is told that everything has been put away."""
_ABOUT_THE_START: Final = int.from_bytes(b"prdt", "big")
_AT_LOGIN: Final = int.from_bytes(b"lgit", "big")


class Program(Protocol):
    def begins(self, *, at_login: bool) -> None:
        """macOS has started it, for somebody who wants to see it or because they have logged in."""

    def comes_back(self) -> None:
        """Somebody has pressed its mark in the Dock, or has opened it once more."""

    def show_settings(self) -> None: ...

    def hear(self, news: MacNews, *, waits: bool) -> None:
        """Something has happened to this Mac, or is about to. It ``waits`` for this to come back."""

    def quit(self) -> None:
        """It is to end. It has the time it needs, and says when it is done."""


class _Asked(NSObject):  # type: ignore[misc]
    """The names are AppKit's."""

    program: Program | None = None
    waits = False
    """macOS has asked for the end, and has no answer yet."""

    def applicationDidFinishLaunching_(self, notification: Any) -> None:  # noqa: N802
        if self.program is not None:
            apart(self.program.begins, at_login=bool(apart(_somebody_has_logged_in)))

    def applicationShouldHandleReopen_hasVisibleWindows_(  # noqa: N802
        self, application: Any, visible: bool
    ) -> bool:
        if self.program is not None:
            apart(self.program.comes_back)
        return False

    def applicationShouldTerminate_(self, application: Any) -> int:  # noqa: N802
        self.waits = True
        if self.program is not None:
            apart(self.program.quit)
        return _LATER


def _somebody_has_logged_in() -> bool:
    """That is why macOS has started it, and nobody has asked for it."""

    event = NSAppleEventManager.sharedAppleEventManager().currentAppleEvent()
    why = event.paramDescriptorForKeyword_(_ABOUT_THE_START) if event is not None else None
    return why is not None and why.enumCodeValue() == _AT_LOGIN


class Mac:
    """Has to be there before the ``QApplication``."""

    def __init__(self) -> None:
        self._asked = _Asked.alloc().init()
        NSApplication.sharedApplication().setDelegate_(self._asked)

    def asks(self, program: Program) -> None:
        """This one, from now on. It has the menus of an app as well."""

        self._asked.program = program
        self._menus = apart(menus, program.show_settings)
        self._lid = apart(Lid, program.hear)

    def may_go_on(self) -> None:
        """Everything has been put away. If macOS has waited for that, it ends the program now, and
        this does not come back."""

        if self._asked.waits:
            NSApplication.sharedApplication().replyToApplicationShouldTerminate_(True)


__all__ = ["Mac", "Program"]
