"""A disk that is full when Cortex begins."""

from __future__ import annotations

import shutil
import signal
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.tests.support.program import Home
from cortex.tests.support.small_disk import fill, only_on_a_mac, small_disk
from cortex.tests.whole.conftest import Opens

pytestmark = only_on_a_mac


@pytest.fixture
def disk(tmp_path: Path) -> Iterator[Path]:
    with small_disk(tmp_path) as at:
        yield at


def test_it_is_said_and_with_some_room_everything_is_there(
    opens: Opens, disk: Path, tmp_path: Path
) -> None:
    home = Home(disk / "home", around=tmp_path / "around")
    program = opens(at=home).ready()
    assert program.send(signal.SIGTERM).ends(within=15) == 0

    ballast = fill(disk)
    program = opens(at=home, hand=True)
    for place in ("words", "menu"):
        program.reads("The disk is full.", place)
        program.reads("Make some room, then try again.", place)
    assert "log" not in str(program.does("words") + program.does("menu")), "there is none to be read"
    ballast.unlink()
    program.does("comes_back")
    program.ready().reads("What are you working on?")
    assert program.send(signal.SIGTERM).ends(within=15) == 0

    # The very first start of all, for which there is not even a folder.
    shutil.rmtree(home.support)
    fill(disk)
    program = opens(at=home, hand=True)
    program.reads("The disk is full.", "menu")
    assert program.send(signal.SIGTERM).ends(within=15) == 0
