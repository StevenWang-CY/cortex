"""Run asynchronous code without an event loop."""

from __future__ import annotations

from collections.abc import Coroutine
from typing import Any, TypeVar

T = TypeVar("T")


def drive(work: Coroutine[Any, Any, T]) -> T:
    """Run a coroutine that never really has to wait, and return its result.

    Production code often is ``async`` because its store or socket is. In a
    simulation those answer at once, so one step is enough, thousands of runs
    a second are possible, and nothing about scheduling is left to chance.
    """

    try:
        work.send(None)
    except StopIteration as finished:
        return finished.value  # type: ignore[no-any-return]
    work.close()
    raise RuntimeError("the code under test waited for something outside the simulation")
