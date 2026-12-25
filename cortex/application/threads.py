"""Threads that keep nobody waiting at the end.

Some work may hang for minutes: a question of the Keychain to somebody who has left, a disk that
was pulled out, a name that is looked up without a network. At its end a process waits for every
thread that Python has made for it in the usual way. So it would live on for as long as that
takes, with nothing left to do. These threads end with the process, whatever they are at. What
must not be torn apart by that is written down in one transaction.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from functools import partial
from queue import SimpleQueue
from typing import Any, TypeVar

from cortex.application.urgency import unhurried

T = TypeVar("T")


class OwnThreads(ThreadPoolExecutor):
    """One for each piece of work, and unhurried.

    An event loop does with it whatever ``asyncio.to_thread`` and the libraries hand to other
    threads. It takes nothing for that but a ``ThreadPoolExecutor``, so this is one by name.
    """

    def __init__(self) -> None:
        super().__init__(max_workers=1)

    def submit(self, work: Callable[..., T], /, *args: Any, **named: Any) -> Future[T]:
        done: Future[T] = Future()

        def run() -> None:
            unhurried()
            _carry_out(done, partial(work, *args, **named))

        threading.Thread(target=run, name="cortex-aside", daemon=True).start()
        return done

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        """There is nobody to wait for."""


class OneThread(Executor):
    """One for everything it is given, one after the other."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._thread: threading.Thread | None = None
        self._given: SimpleQueue[Callable[[], None] | None] = SimpleQueue()

    def submit(self, work: Callable[..., T], /, *args: Any, **named: Any) -> Future[T]:
        done: Future[T] = Future()
        self._given.put(partial(_carry_out, done, partial(work, *args, **named)))
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
            self._thread.start()
        return done

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        """It ends once it has done what it was given. Nobody waits for that."""

        self._given.put(None)

    def _run(self) -> None:
        while (work := self._given.get()) is not None:
            work()


def _carry_out(done: Future[T], work: Callable[[], T]) -> None:
    if not done.set_running_or_notify_cancel():
        return
    try:
        done.set_result(work())
    except BaseException as error:
        done.set_exception(error)


__all__ = ["OneThread", "OwnThreads"]
