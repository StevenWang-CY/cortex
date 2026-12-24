"""A home for each test, and nothing left running after it."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from cortex.tests.support.program import Home, Program
from cortex.tests.unit.desktop.conftest import (
    qt,  # noqa: F401 - what goes wrong in a window of the test's own
)

Opens = Callable[..., Program]


@pytest.fixture
def home(tmp_path: Path) -> Iterator[Home]:
    """Of somebody who knows Cortex."""

    yield Home(tmp_path / "home")
    # Three weeks of failed runs would fill a disk.
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def opens(home: Home, monkeypatch: pytest.MonkeyPatch) -> Iterator[Opens]:
    """Opens the program, in the ``home`` unless a test says otherwise. Those that have nothing to
    do with each other are open at the same time: to begin takes a second, and most of it is
    waiting."""

    monkeypatch.delenv("CORTEX_HEADLESS_STARTUP", raising=False)
    opened: list[Program] = []

    def open_it(*planted: str, at: Home | None = None, **how: object) -> Program:
        opened.append(Program(at or home, *planted, **how))  # type: ignore[arg-type]
        return opened[-1]

    yield open_it
    for program in opened:
        program.kill()
