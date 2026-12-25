"""Work that is in no hurry.

Nobody waits for what Cortex does, so it does not have to be done on the fast cores. A thread
says that for itself, and what it asks of macOS is then done at the same pace.

It never says that it can wait for ever. On a busy Mac a thread of that class,
``background``, gets no time for seconds. If it holds Python's lock just then, everybody else in
this process stands still as well.
"""

from __future__ import annotations

import ctypes
import sys

_UTILITY = 0x11
"""macOS's number for work that somebody wants done, and nobody waits for."""


def unhurried() -> None:
    """This thread, for the rest of its life."""

    if sys.platform == "darwin":
        ctypes.CDLL(None).pthread_set_qos_class_self_np(ctypes.c_uint(_UTILITY), 0)


__all__ = ["unhurried"]
