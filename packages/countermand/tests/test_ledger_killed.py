"""The ledger's promises after ``kill -9``, checked on a real folder.

A process does or undoes something and is killed. Then the file is opened again,
as the next start of the program would, and the folder has to agree with it.
"""

from __future__ import annotations

import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from itertools import count
from pathlib import Path

import pytest
from notes import opened

from countermand import TakenBack

HELLO = {"text": "hello"}
PROGRAM = [sys.executable, str(Path(__file__).with_name("notes.py"))]


def _run(folder: Path, what: str, name: str, fatal: int) -> tuple[bool, list[str]]:
    """Run a process that dies at the ``fatal``-th point. Returns whether it did,
    and the points it came to."""

    child = subprocess.run(
        [*PROGRAM, str(folder), what, name, str(fatal)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert child.returncode in (0, -signal.SIGKILL), child.stderr
    return child.returncode != 0, child.stdout.split("\n")[:-1]


def _folders(tmp_path: Path) -> Iterator[tuple[int, Path]]:
    for fatal in count():
        folder = tmp_path / str(fatal)
        folder.mkdir()
        (folder / "page").write_text("precious")
        yield fatal, folder


def test_killed_at_every_point_of_a_do(tmp_path: Path) -> None:
    visited: list[str] = []
    for fatal, folder in _folders(tmp_path):
        killed, visited = _run(folder, "note", "run/1", fatal)
        ledger, notes = opened(folder)
        with ledger:
            # Whatever is there is known, and what is said to be there is there.
            phases = [step.phase for step in ledger.records()]
            assert phases in ([], ["open"], ["made"]), visited
            assert phases or not notes.of("run/1"), visited
            assert phases != ["made"] or notes.of("run/1"), visited
            # Asked again, there is still only one.
            assert ledger.do("note", HELLO, key="run/1").phase == "made"
            assert len(notes.of("run/1")) == 1, visited
            # And it can be taken back, for good.
            assert [step.phase for step in ledger.undo("run")] == ["undone"]
            assert not notes.of("run/1"), visited
            with pytest.raises(TakenBack):
                ledger.do("note", HELLO, key="run/1")
        if not killed:
            break
    assert visited == ["write", "written", "make", "made", "write", "written"]


def test_killed_at_every_point_of_replacing_something(tmp_path: Path) -> None:
    """What the page had said before exists nowhere else once it is written over."""

    visited: list[str] = []
    for fatal, folder in _folders(tmp_path):
        killed, visited = _run(folder, "page", "run/1", fatal)
        ledger, _ = opened(folder)
        with ledger:
            assert (folder / "page").read_text() == ("hello" if "made" in visited else "precious")
            # The program begins anew, and does what it did before.
            ledger.do("page", HELLO, key="run/1")
            assert (folder / "page").read_text() == "hello"
            assert [step.phase for step in ledger.undo("run")] == ["undone"]
            assert (folder / "page").read_text() == "precious", visited
        if not killed:
            break
    assert visited == ["write", "written", "make", "made", "write", "written"]


@pytest.mark.parametrize("name", ["run", "run/3"])
def test_killed_at_every_point_of_an_undo(tmp_path: Path, name: str) -> None:
    visited: list[str] = []
    for fatal, folder in _folders(tmp_path):
        ledger, notes = opened(folder)
        with ledger:
            for key in ("run/1", "run/2", "run/3", "other/1"):
                ledger.do("note", HELLO, key=key)
        notes.of("run/2")[0].write_text("hello, and more")
        killed, visited = _run(folder, "undo", name, fatal)
        ledger, notes = opened(folder)
        with ledger:
            if len(visited) > 1:
                # From the first write on, nothing under that name can be done.
                with pytest.raises(TakenBack):
                    ledger.do("note", HELLO, key="run/3")
            # Whoever comes next finds what was wanted back and is not done yet.
            for step in ledger.records():
                if step.wanted_back:
                    ledger.undo(step.key)
            assert not any(step.wanted_back for step in ledger.records())
            ledger.undo(name)
            phases = {step.key: step.phase for step in ledger.records()}
            assert phases == {
                "run/1": "undone" if name == "run" else "made",
                "run/2": "left" if name == "run" else "made",
                "run/3": "undone",
                "other/1": "made",
            }, visited
            assert [key for key in phases if notes.of(key)] == [
                key for key, phase in phases.items() if phase != "undone"
            ], visited
        if not killed:
            break
    one = ["take back", "taken back", "write", "written"]
    rest = ["write", "written", *one] if name == "run" else []
    assert visited == ["write", "written", *one, *rest]


def test_killed_at_any_moment(tmp_path: Path) -> None:
    """Between the named points there are many more."""

    for attempt in range(6):
        folder = tmp_path / str(attempt)
        folder.mkdir()
        child = subprocess.Popen(
            [*PROGRAM, str(folder), "on and on", "", "-1"], stdout=subprocess.PIPE, text=True
        )
        assert child.stdout is not None
        child.stdout.readline()
        time.sleep(0.02 + 0.057 * attempt)
        child.kill()
        child.communicate()
        ledger, notes = opened(folder)
        with ledger:
            records = ledger.records()
            files = {path.name.split(" ")[0].replace("_", "/") for path in folder.glob("* *.txt")}
            assert files <= {step.key for step in records}, "the ledger does not know all of them"
            for step in records:
                there = len(notes.of(step.key))
                assert there <= 1, f"{step.key} was made twice"
                assert there or step.phase != "made" or step.wanted_back, step
                assert not there or step.phase in ("open", "made"), step
            for run in {step.key.split("/")[0] for step in records}:
                ledger.undo(run)
            assert not list(folder.glob("* *.txt"))
