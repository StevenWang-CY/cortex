"""No signal leaves a test for a program that these tests have not started.

Cortex can end another Cortex, and it finds every one that runs on this Mac. One of them may belong
to whoever runs the tests. Which one it ends is just what is tried here, so it may be wrong one day,
and then that has to turn a test red and do nothing else.
"""

from __future__ import annotations

import os
import signal
import subprocess

from cortex.libs.utils.daemon_process import DaemonProcess


def begins(starter: int) -> None:
    """From here on in this process. ``starter`` is the number of whoever runs the tests."""

    really = DaemonProcess._kill

    def kill(self: DaemonProcess, number: int, what: signal.Signals) -> None:
        if not _was_started_by(starter, number):
            raise PermissionError(f"{number} is none of these tests' own")
        really(self, number, what)

    DaemonProcess._kill = kill  # type: ignore[method-assign]


def of_this_group() -> int:
    """Whoever runs the tests, for a program that one of them has started."""

    return _parent_of(os.getpgid(0))


def _was_started_by(starter: int, number: int) -> bool:
    """Whatever a test starts has a group of its own, with ``held.py`` or itself at its head."""

    try:
        return _parent_of(os.getpgid(number)) == starter
    except (OSError, ValueError):
        return False


def _parent_of(number: int) -> int:
    asked = ["ps", "-p", str(number), "-o", "ppid="]
    return int(subprocess.run(asked, capture_output=True, text=True, timeout=5).stdout)


__all__ = ["begins", "of_this_group"]
