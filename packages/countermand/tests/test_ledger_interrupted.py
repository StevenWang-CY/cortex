"""Ctrl-C, or any signal that raises, and then the program goes on with the same ledger.

Python raises at the beginning of a function, or as soon as a call has returned. A
profiler is called at just these places. This one breaks off at each of them in turn.
"""

from __future__ import annotations

import contextlib
import inspect
import sys
from collections.abc import Callable
from itertools import count
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from countermand import Ledger, TakenBack, _file, ledger

THEIR_FILES = {ledger.__file__, _file.__file__, contextlib.__file__}


class CtrlC(BaseException):
    """Nobody catches this by accident."""


def _breaks_off(work: Callable[[], object], fatal: int) -> bool:
    """Do it, and break off at the place with this number, if it comes to so many."""

    places = 0

    def profile(frame: FrameType, event: str, _: Any) -> None:
        nonlocal places
        begins = event == "call" and not frame.f_code.co_flags & inspect.CO_GENERATOR
        if (begins or event == "c_return") and frame.f_code.co_filename in THEIR_FILES:
            places += 1
            if places == fatal:
                sys.setprofile(None)
                raise CtrlC

    sys.setprofile(profile)
    try:
        work()
    except CtrlC:
        return True
    finally:
        sys.setprofile(None)
    return False


class Box:
    def __init__(self) -> None:
        self.things: set[str] = set()
        self.during: Callable[[], object] = lambda: None

    def do(self, args: Any, key: str) -> str:
        self.things.add(key)
        self.during()
        return key

    def find(self, args: Any, key: str) -> str | None:
        return key if key in self.things else None

    def still_mine(self, receipt: str) -> bool:
        return True

    def undo(self, receipt: str) -> None:
        self.things.remove(receipt)


@pytest.mark.parametrize("what", ["a do", "an undo", "an undo in the middle of a do"])
def test_whoever_is_interrupted_can_go_on(tmp_path: Path, what: str) -> None:
    Ledger(tmp_path / "empty.db").close()
    for fatal in count(1):
        path = tmp_path / f"{fatal}.db"
        path.write_bytes((tmp_path / "empty.db").read_bytes())
        box = Box()
        with Ledger(path) as ledger:
            ledger._file.run("PRAGMA synchronous = OFF")
            ledger.effect("put")(box)
            ledger.do("put", 0, key="run/0")

            def step() -> None:
                with contextlib.suppress(TakenBack):
                    ledger.do("put", 1, key="run/1")

            if what == "an undo in the middle of a do":
                box.during = lambda: ledger.undo("run")
            work = (lambda: ledger.undo("run")) if what == "an undo" else step
            stopped = _breaks_off(work, fatal)
            box.during = lambda: None

            ledger.undo("run")
            assert box.things == set(), fatal
            assert {step.phase for step in ledger.records()} == {"undone"}, fatal
            ledger.do("put", 2, key="another run")
            assert box.things == {"another run"}, fatal
        if not stopped:
            break
    assert fatal > 50
