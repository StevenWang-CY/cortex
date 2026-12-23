"""Effects on a real folder, and a process that can be killed in the middle of them.

Each note is one file. Its name carries the key and a word of its own, so a note
that was made twice would be two files. There is also one page, and whoever writes
on it wipes out what it said.
"""

from __future__ import annotations

import os
import signal
import sys
import uuid
from collections.abc import Callable
from itertools import count
from pathlib import Path
from typing import Any

from countermand import Ledger
from countermand._file import File

Point = Callable[[str], None]


def nothing(_: str) -> None:
    return None


class Notes:
    def __init__(self, folder: Path, at: Point = nothing) -> None:
        self.folder = folder
        self.at = at

    def of(self, key: str) -> list[Path]:
        return sorted(self.folder.glob(f"{key.replace('/', '_')} *.txt"))

    def do(self, args: Any, key: str) -> Any:
        self.at("make")
        written = self.folder / f"{uuid.uuid4().hex}.tmp"
        written.write_text(args["text"])
        note = self.folder / f"{key.replace('/', '_')} {written.stem}.txt"
        written.rename(note)
        self.at("made")
        return {"note": note.name, "text": args["text"]}

    def find(self, args: Any, key: str) -> Any:
        return next(({"note": note.name, "text": args["text"]} for note in self.of(key)), None)

    def still_mine(self, receipt: Any) -> bool:
        return (self.folder / receipt["note"]).read_text() == receipt["text"]

    def undo(self, receipt: Any) -> None:
        self.at("take back")
        (self.folder / receipt["note"]).unlink()
        self.at("taken back")


class OnePage:
    def __init__(self, folder: Path, at: Point = nothing) -> None:
        self.page = folder / "page"
        self.at = at

    def _turn_over(self, text: str) -> None:
        written = self.page.with_suffix(".tmp")
        written.write_text(text)
        written.replace(self.page)

    def prepare(self, args: Any, key: str) -> Any:
        return {**args, "old": self.page.read_text()}

    def do(self, args: Any, key: str) -> Any:
        self.at("make")
        self._turn_over(args["text"])
        self.at("made")
        return args

    def find(self, args: Any, key: str) -> Any:
        return args if self.page.read_text() == args["text"] else None

    def still_mine(self, receipt: Any) -> bool:
        return self.page.read_text() == str(receipt["text"])

    def undo(self, receipt: Any) -> None:
        self.at("take back")
        self._turn_over(receipt["old"])
        self.at("taken back")


def opened(folder: Path, at: Point = nothing) -> tuple[Ledger, Notes]:
    ledger, notes = Ledger(folder / "effects.db"), Notes(folder, at)
    ledger.effect("note")(notes)
    ledger.effect("page")(OnePage(folder, at))
    return ledger, notes


def _die_at(fatal: int) -> Point:
    """Say where the process is, and kill it when it gets to that point."""

    number = count()

    def at(where: str) -> None:
        print(where, flush=True)
        if next(number) == fatal:
            os.kill(os.getpid(), signal.SIGKILL)

    return at


def _main(folder: Path, what: str, name: str, fatal: int) -> None:
    at = _die_at(fatal)
    run = File.run

    def watched(self: File, statement: str, **values: str) -> list[Any]:
        if statement.startswith("SELECT"):
            return run(self, statement, **values)
        at("write")
        rows = run(self, statement, **values)
        at("written")
        return rows

    File.run = watched  # type: ignore[method-assign]
    ledger, _ = opened(folder, at)
    with ledger:
        if what == "undo":
            ledger.undo(name)
        elif what != "on and on":
            ledger.do(what, {"text": "hello"}, key=name)
        else:
            for run_ in count():
                for step in range(4):
                    ledger.do("note", {"text": "hello"}, key=f"run-{run_}/{step}")
                if run_ % 2:
                    ledger.undo(f"run-{run_}")


if __name__ == "__main__":
    _main(Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4]))
