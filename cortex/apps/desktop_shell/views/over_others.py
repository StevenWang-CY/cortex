"""What macOS has to be told about the windows that stand over other programs' windows.

There are three: the card with a suggestion, the question how it was, and the dark of a break.
Somebody is in the middle of something when they come, and goes on with it when they have gone. Where Qt does not draw
through AppKit, nothing here does anything.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from typing import Any, Final

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell import mac_native

# What AppKit calls NSWindowStyleMaskNonactivatingPanel, NSScreenSaverWindowLevel,
# NSWindowCollectionBehaviorCanJoinAllSpaces and NSWindowCollectionBehaviorFullScreenAuxiliary.
_STANDS_APART: Final = 1 << 7
_OVER_EVERYTHING: Final = 1_000
_ON_EVERY_SPACE: Final = 1 << 0 | 1 << 8


def stand_apart(sheet: QWidget) -> bool:
    """Have ``sheet`` lie there as if it belonged to no program. Says whether it does.

    A click on it does not bring Cortex to the front, and what somebody is typing goes on being
    typed in their own window. It takes the keyboard only if it is told to, and macOS gives that
    back by itself when it goes. It is there also while Cortex is hidden.
    """

    window, objc = mac_native.window_of(sheet), mac_native.objective_c()
    if window is None or objc is None:
        return False
    window.setCanHide_(False)
    window.setBecomesKeyOnlyIfNeeded_(True)
    _clicks_need_no_keyboard(objc, window.contentView().__class__)
    if not window.respondsToSelector_("_setPreventsActivation:"):
        return False
    # A window has this style from the beginning, or the server that hands out the clicks never
    # hears of it. Qt makes the window without it. So the server is told directly, and it has to
    # be first: once the style is set, AppKit takes that for done.
    window._setPreventsActivation_(True)
    window.setStyleMask_(window.styleMask() | _STANDS_APART)
    return True


@cache
def _clicks_need_no_keyboard(objc: Any, view: Any) -> None:
    """Qt's own view says that it needs the keyboard for every click. macOS asks that only of a
    window that is to become key if it is needed, and the card is the only one of those."""

    def needsPanelToBecomeKey(self: Any) -> bool:  # noqa: N802
        return False

    objc.classAddMethods(view, [needsPanelToBecomeKey])


def cover(night: QWidget) -> None:
    """Have ``night`` lie over everything on its screen: the menu bar, the Dock and a program in
    full screen, on whichever space."""

    window = mac_native.window_of(night)
    if window is not None:
        window.setLevel_(_OVER_EVERYTHING)
        window.setCollectionBehavior_(_ON_EVERY_SPACE)


def in_front() -> Any | None:
    """The program that somebody is in, if it is not Cortex itself."""

    appkit = _appkit()
    program = _in_front(appkit) if appkit is not None else None
    return None if _is_cortex(program) else program


@contextmanager
def gone_quietly(before: Any | None = None) -> Iterator[None]:
    """A window goes that stood apart. Left alone, macOS shows all the others of a Cortex that
    was hidden, and if Cortex is in front itself, none of its windows has the keyboard then.

    ``before`` was in front, if the window had to bring Cortex there because it cannot stand
    apart on this macOS.
    """

    appkit = _appkit()
    if appkit is None:
        yield
        return
    cortex = appkit.NSApp
    hidden = cortex.isHidden()
    yield
    if hidden:
        cortex.hide_(None)
    elif _is_cortex(_in_front(appkit)) and cortex.keyWindow() is None:
        if before is not None:
            before.activateWithOptions_(0)
        elif cortex.mainWindow():
            cortex.mainWindow().makeKeyWindow()


@contextmanager
def given_back() -> Iterator[None]:
    """A window of Cortex is in front for a while. Afterwards everything is as it was.

    macOS leaves the keyboard with the program that had it last, also if that has no window any
    more, and whoever goes on typing types to nobody.
    """

    appkit = _appkit()
    if appkit is None:
        yield
        return
    cortex, before = appkit.NSApp, in_front()
    hidden = cortex.isHidden()
    try:
        yield
    finally:
        if hidden:
            cortex.hide_(None)
        # Whoever has gone somewhere else meanwhile stays there.
        elif _is_cortex(_in_front(appkit)) and before is not None:
            before.activateWithOptions_(0)


def _appkit() -> Any | None:
    """If Qt draws through it. A test on a Mac must not touch what somebody is doing there."""

    return mac_native.appkit() if mac_native.qt_draws_through_appkit() else None


def _in_front(appkit: Any) -> Any | None:
    return appkit.NSWorkspace.sharedWorkspace().frontmostApplication()


def _is_cortex(program: Any | None) -> bool:
    return program is not None and program.processIdentifier() == os.getpid()
