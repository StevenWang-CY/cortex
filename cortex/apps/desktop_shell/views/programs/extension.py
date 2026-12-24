"""Whether our extension is in a browser or an editor, as far as their own files tell."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from contextlib import suppress
from pathlib import Path
from typing import Final

from cortex import __version__
from cortex.apps.desktop_shell.views.programs.model import Found

_IN_EDITORS: Final = "cortex.cortex-somatic"


class Profiles:
    """What a browser keeps about it. These files are megabytes long, and somebody asks every
    other second, so they are read only if one of them has changed."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._as_of: frozenset[tuple[Path, int]] | None = None
        self._found = Found(extension=False)

    def look(self) -> Found:
        now = frozenset(self._as_they_are())
        if now != self._as_of:
            self._as_of, self._found = now, _in_profiles(file for file, _ in now)
        return self._found

    def _as_they_are(self) -> Iterator[tuple[Path, int]]:
        for file in self._folder.glob("*/*Preferences"):
            with suppress(OSError):
                yield file, file.stat().st_mtime_ns


def _in_profiles(files: Iterable[Path]) -> Found:
    """An entry under any other name was made by an old version. The browser keeps it and does
    not run it."""

    from cortex.scripts.install_native_host import FIXED_EXTENSION_ID

    found = Found(extension=False)
    for file in files:
        try:
            kept = json.loads(file.read_text(encoding="utf-8"))
            entry = kept["extensions"]["settings"][FIXED_EXTENSION_ID]
            switched_off = bool(entry.get("disable_reasons")) or entry.get("state") == 0
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if not switched_off:
            return Found(extension=True)
        found = Found(extension=True, enabled=False)
    return found


def in_editor(folder: Path) -> Found:
    """``folder`` is where it has its extensions. It keeps a list, because a folder may outlive
    an extension."""

    try:
        kept = json.loads((folder / "extensions.json").read_text(encoding="utf-8"))
        ours = [one for one in kept if one["identifier"]["id"].lower() == _IN_EDITORS]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return Found(extension=False)
    return Found(bool(ours), old=any(_is_of_an_earlier_cortex(one.get("version")) for one in ours))


def _is_of_an_earlier_cortex(version: object) -> bool:
    """What is no version says nothing."""

    try:
        return _parts(version) < _parts(__version__)
    except ValueError:
        return False


def _parts(version: object) -> tuple[int, ...]:
    return tuple(int(part) for part in str(version).split("."))


__all__ = ["Profiles", "in_editor"]
