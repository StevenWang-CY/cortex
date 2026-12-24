"""A disk that is really full. It is a small one, made for this test, and the Finder does not show it."""

from __future__ import annotations

import shutil
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.tests.support.program import Home
from cortex.tests.whole.conftest import Opens

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS makes the disk")


@pytest.fixture
def disk(tmp_path: Path) -> Iterator[Path]:
    image, at = tmp_path / "small.dmg", tmp_path / "small"
    at.mkdir()
    new = ("-size", "16m", "-fs", "HFS+", "-volname", "cortex-small")
    subprocess.run(["hdiutil", "create", "-quiet", *new, str(image)], check=True, timeout=60)
    there = ("-nobrowse", "-noautofsck", "-mountpoint", str(at))
    subprocess.run(["hdiutil", "attach", "-quiet", *there, str(image)], check=True, timeout=60)
    yield at
    for force in ((), ("-force",)):
        if subprocess.run(["hdiutil", "detach", "-quiet", *force, str(at)], timeout=60).returncode == 0:
            break


def _fill(disk: Path) -> Path:
    """To the last byte."""

    ballast = disk / "ballast"
    with ballast.open("ab", buffering=0) as file:
        for size in (1 << 16, 1 << 12, 1):
            try:
                while file.write(b"x" * size):
                    pass
            except OSError:
                continue
    return ballast


def test_it_is_said_and_with_some_room_everything_is_there(
    opens: Opens, disk: Path, tmp_path: Path
) -> None:
    home = Home(disk / "home", around=tmp_path / "around")
    program = opens(at=home).ready()
    assert program.send(signal.SIGTERM).ends(within=15) == 0

    ballast = _fill(disk)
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
    _fill(disk)
    program = opens(at=home, hand=True)
    program.reads("The disk is full.", "menu")
    assert program.send(signal.SIGTERM).ends(within=15) == 0
