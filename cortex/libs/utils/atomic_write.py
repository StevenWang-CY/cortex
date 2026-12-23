"""Files that are whole, or as they were before.

What is written goes into a new file beside the old one, and takes its place once it is on the
disk. So nobody ever reads half of something, two writers never mix, and if the disk is full the
old file is still there. Only whoever runs Cortex can read what is written like this.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any


def atomic_write_text(path: Path, text: str) -> None:
    """Raises ``OSError`` if it cannot be written, and ``path`` is as it was before."""

    atomic_write_pieces(path, (text,))


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2))


def atomic_write_pieces(path: Path, pieces: Iterable[str]) -> None:
    """Write one piece after the other, so that a long text never has to be in memory.

    Whatever goes wrong while the pieces are made leaves ``path`` as it was before, too.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            for piece in pieces:
                file.write(piece)
            file.flush()
            _onto_the_disk(file.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def atomic_copy(source: Path, destination: Path) -> str:
    """Copy a file as it is. Returns its SHA-256, so that whoever knows it can compare."""

    content = source.read_bytes()
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        dir=destination.parent, prefix=f".{destination.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, destination)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return hashlib.sha256(content).hexdigest()


def _onto_the_disk(descriptor: int) -> None:
    """Some file systems cannot promise it, and their files are whole all the same. On a full
    disk they are not."""

    try:
        os.fsync(descriptor)
    except OSError as error:
        if error.errno in (errno.ENOSPC, errno.EDQUOT):
            raise


__all__ = ["atomic_copy", "atomic_write_json", "atomic_write_pieces", "atomic_write_text"]
