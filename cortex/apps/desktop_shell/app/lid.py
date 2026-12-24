"""What macOS tells every program about the Mac itself: that nobody is at it from now on, that
its screen is on again, that somebody has set its clock.

macOS waits with falling asleep until whoever hears of it has come back. So what was being done
here can still go to the other Macs, and nothing is said here while the lid is closing. Without
any of this Cortex finds out by itself, half a minute later.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final, Literal, Protocol

from AppKit import (
    NSWorkspace,
    NSWorkspaceScreensDidSleepNotification,
    NSWorkspaceScreensDidWakeNotification,
    NSWorkspaceSessionDidBecomeActiveNotification,
    NSWorkspaceSessionDidResignActiveNotification,
    NSWorkspaceWillSleepNotification,
)
from Foundation import (
    NSDistributedNotificationCenter,
    NSNotificationCenter,
    NSObject,
    NSSystemClockDidChangeNotification,
)
from PySide6.QtCore import QObject, Signal

from cortex.libs.schemas.realtime import MacNews

Centre = Literal["workspace", "this program", "every program"]

_ASLEEP, _AWAKE = MacNews(what="falls asleep"), MacNews(what="is awake")
_SAYS: Final[Mapping[Centre, Mapping[str, MacNews]]] = {
    "workspace": {
        NSWorkspaceWillSleepNotification: _ASLEEP,
        NSWorkspaceScreensDidSleepNotification: _ASLEEP,
        NSWorkspaceSessionDidResignActiveNotification: _ASLEEP,
        NSWorkspaceScreensDidWakeNotification: _AWAKE,
        NSWorkspaceSessionDidBecomeActiveNotification: _AWAKE,
    },
    "this program": {NSSystemClockDidChangeNotification: MacNews(what="clock was set")},
    # Apple has written these two down nowhere. If they do not come, that costs half a minute.
    "every program": {"com.apple.screenIsLocked": _ASLEEP, "com.apple.screenIsUnlocked": _AWAKE},
}
"""What each of them means for Cortex. A Mac that wakes by itself for a moment has its screen off,
and nobody is there."""


class Hear(Protocol):
    def __call__(self, news: MacNews, *, waits: bool) -> None: ...


class _Ear(NSObject):  # type: ignore[misc]
    tell: Callable[[str], object] | None = None

    def hear_(self, notification: Any) -> None:
        if self.tell is not None:
            self.tell(str(notification.name()))


class Lid(QObject):
    """``hear`` is called in the thread of the windows. ``waits`` says that macOS does nothing
    until it comes back."""

    _heard = Signal(str)

    def __init__(self, hear: Hear, *, centres: Mapping[Centre, Any] | None = None) -> None:
        """``centres`` are those of macOS, unless a test brings its own."""

        super().__init__()
        self._hear = hear
        self._ear = _Ear.alloc().init()
        # From any other thread Qt brings it here, and in this one it is a call.
        self._heard.connect(self._take)
        self._ear.tell = self._heard.emit
        self._centres: Mapping[Centre, Any] = centres or {
            "workspace": NSWorkspace.sharedWorkspace().notificationCenter(),
            "this program": NSNotificationCenter.defaultCenter(),
            "every program": NSDistributedNotificationCenter.defaultCenter(),
        }
        for centre, says in _SAYS.items():
            for name in says:
                self._centres[centre].addObserver_selector_name_object_(self._ear, "hear:", name, None)

    def _take(self, name: str) -> None:
        [news] = [says[name] for says in _SAYS.values() if name in says]
        self._hear(news, waits=name == NSWorkspaceWillSleepNotification)


__all__ = ["Centre", "Hear", "Lid"]
