"""A disk that is really full. It is a small one, made for a test, and the Finder does not show it."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

only_on_a_mac = pytest.mark.skipif(sys.platform != "darwin", reason="macOS makes the disk")


@contextmanager
def small_disk(folder: Path) -> Iterator[Path]:
    image, at = folder / "small.dmg", folder / "small"
    at.mkdir()
    new = ("-size", "16m", "-fs", "HFS+", "-volname", "cortex-small")
    subprocess.run(["hdiutil", "create", "-quiet", *new, str(image)], check=True, timeout=300)
    there = ("-nobrowse", "-noautofsck", "-mountpoint", str(at))
    subprocess.run(["hdiutil", "attach", "-quiet", *there, str(image)], check=True, timeout=300)
    try:
        yield at
    finally:
        for force in ((), ("-force",)):
            gone = subprocess.run(["hdiutil", "detach", "-quiet", *force, str(at)], timeout=300)
            if gone.returncode == 0:
                break


def fill(disk: Path) -> Path:
    """To the last byte. Whoever wants some room again removes what this returns."""

    ballast = disk / "ballast"
    with ballast.open("ab", buffering=0) as file:
        for size in (1 << 16, 1 << 12, 1):
            try:
                while file.write(b"x" * size):
                    pass
            except OSError:
                continue
    return ballast


__all__ = ["fill", "only_on_a_mac", "small_disk"]
