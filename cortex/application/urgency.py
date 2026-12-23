"""Work that is in no hurry.

Nobody waits for what Cortex does, so it does not have to be done on the fast cores. A thread
says that for itself, and what it asks of macOS is then done at the same pace.

It never says that it can wait for ever. On a busy Mac a thread of that class,
``background``, gets no time for seconds. If it holds Python's lock just then, everybody else in
this process stands still as well.
"""

from __future__ import annotations

import asyncio
import ctypes
import sys
import threading
from collections.abc import Callable
from concurrent.futures import Executor, Future
from typing import Any, TypeVar

T = TypeVar("T")

_UTILITY = 0x11
"""macOS's number for work that somebody wants done, and nobody waits for."""


def unhurried() -> None:
    """This thread, for the rest of its life."""

    if sys.platform == "darwin":
        ctypes.CDLL(None).pthread_set_qos_class_self_np(ctypes.c_uint(_UTILITY), 0)


class _OwnThread(Executor):
    """One for each piece of work. It does not keep the process alive."""

    def __init__(self, name: str) -> None:
        self._name = name

    def submit(self, work: Callable[..., T], /, *args: Any, **named: Any) -> Future[T]:
        done: Future[T] = Future()

        def run() -> None:
            unhurried()
            if not done.set_running_or_notify_cancel():
                return
            try:
                done.set_result(work(*args, **named))
            except Exception as error:
                done.set_exception(error)

        threading.Thread(target=run, name=self._name, daemon=True).start()
        return done


async def aside(work: Callable[[], T], name: str) -> T:
    """Do it in a thread of its own, unhurried.

    Whoever waits can stop waiting at any time. The work then goes on, and ends with the
    process at the latest.
    """

    return await asyncio.get_running_loop().run_in_executor(_OwnThread(name), work)


__all__ = ["aside", "unhurried"]
