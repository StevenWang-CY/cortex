"""Where Qt and AppKit meet.

Everything here does nothing, and says so with ``False`` or ``None``, where Qt does not draw
through AppKit: in tests, in the probe of a release, on other systems.

Qt keeps the content view of its windows. A window whose content view was exchanged for an
``NSVisualEffectView`` never appeared. So the look of a window is made with what AppKit offers
on the window itself: its appearance, the colour behind its title bar, and no title.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from typing import Any, Final

from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

# What AppKit calls NSWindowTitleHidden, NSWindowCollectionBehaviorCanJoinAllSpaces,
# NSWindowCollectionBehaviorFullScreenAuxiliary and NSWindowOcclusionStateVisible.
_TITLE_HIDDEN: Final = 1
_ON_EVERY_SPACE: Final = 1 << 0
_BESIDE_FULL_SCREEN: Final = 1 << 8
_IN_SIGHT: Final = 1 << 1
_SIGHT_CHANGED: Final = "NSWindowDidChangeOcclusionStateNotification"


def is_macos() -> bool:
    """And with a screen. The probe of a release has none, and AppKit ends a program that wants
    to draw without one."""

    return sys.platform == "darwin" and os.environ.get("CORTEX_HEADLESS_STARTUP") != "1"


def appkit() -> Any | None:
    if not is_macos():
        return None
    try:
        import AppKit
    except ImportError as error:
        logger.debug("AppKit is not there: %s", error)
        return None
    return AppKit


def objective_c() -> Any | None:
    if not is_macos():
        return None
    try:
        import objc
    except ImportError:
        return None
    return objc


def qt_draws_through_appkit() -> bool:
    """Only then ``winId()`` is the address of an ``NSView``. Off the screen it is some number
    that is not zero, and AppKit would take it for an address: a crash that no ``except``
    catches. So it is asked each time, because nobody knows before there is an application."""

    return QGuiApplication.instance() is not None and QGuiApplication.platformName() == "cocoa"


def window_of(widget: QWidget) -> Any | None:
    """The ``NSWindow`` under a window of Qt, once it is there."""

    objc = objective_c()
    if appkit() is None or objc is None or not qt_draws_through_appkit():
        return None
    address = int(widget.winId())
    view = objc.objc_object(c_void_p=address) if address else None
    return view.window() if view is not None else None


def dress(widget: QWidget, ground: str, *, dark: bool) -> bool:
    """Make the title bar part of the page: its colour, no title, buttons to match.

    The bar keeps its height above the content, because it is the only place by which such a
    window can be dragged. Call it when the window is shown and when day and night change.
    Returns whether it was done.
    """

    kit, window = appkit(), window_of(widget)
    if kit is None or window is None:
        return False
    look = kit.NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua" if dark else "NSAppearanceNameAqua")
    colour = QColor(ground)
    window.setAppearance_(look)
    window.setBackgroundColor_(kit.NSColor.colorWithSRGBRed_green_blue_alpha_(
        colour.redF(), colour.greenF(), colour.blueF(), 1.0
    ))
    window.setTitlebarAppearsTransparent_(True)
    window.setTitleVisibility_(_TITLE_HIDDEN)
    return True


def float_above(widget: QWidget) -> bool:
    """Have a sheet show up where the person is, also over a window in full screen."""

    window = window_of(widget)
    if window is None:
        return False
    window.setCollectionBehavior_(_ON_EVERY_SPACE | _BESIDE_FULL_SCREEN)
    window.setHasShadow_(True)
    window.invalidateShadow()
    return True


def is_in_sight(widget: QWidget) -> bool:
    """Whether macOS shows any of this window to anybody. It does not while the screen is locked, while
    the display sleeps, or while others lie over all of it. ``True`` where nobody can be asked."""

    window = window_of(widget)
    return window is None or bool(window.occlusionState() & _IN_SIGHT)


def follow_sight(changed: Callable[[], None]) -> Callable[[], None]:
    """Call ``changed`` whenever that may be otherwise for one of the windows, until somebody calls what
    this returns. Qt hears of a change as well, but believes that a window is in sight if it was out
    of it from the beginning."""

    kit = appkit() if qt_draws_through_appkit() else None
    if kit is None:
        return lambda: None
    centre = kit.NSNotificationCenter.defaultCenter()
    follower = centre.addObserverForName_object_queue_usingBlock_(
        _SIGHT_CHANGED, None, None, lambda _: changed()
    )
    return lambda: centre.removeObserver_(follower)


def prefers_reduced_motion() -> bool:
    """Whether this person asked macOS for less motion.

    Asked each time, because the answer can change while a window is open. Without AppKit the
    answer is no, so that tests see the motion.
    """

    kit = appkit()
    return kit is not None and bool(
        kit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()
    )


__all__ = [
    "appkit", "dress", "float_above", "follow_sight", "is_in_sight", "is_macos", "objective_c",
    "prefers_reduced_motion", "qt_draws_through_appkit", "window_of",
]
