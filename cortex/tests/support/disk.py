"""What lies on the disk of a Mac in a test, whatever file it is in."""

from __future__ import annotations

from pathlib import Path


def everything_in(folder: Path) -> bytes:
    """The database may be at work. Its journal is there only while somebody writes, and can be gone by
    the time that it is read."""

    return b"".join(map(_what_is_in, sorted(folder.rglob("*"))))


def _what_is_in(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except (IsADirectoryError, FileNotFoundError):
        return b""


__all__ = ["everything_in"]
