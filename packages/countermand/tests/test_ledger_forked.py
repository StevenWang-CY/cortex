"""A ledger belongs to the process that opened it, whatever that process does besides.

SQLite's own locks would not see to that. They are gone once the process has closed
the file in any other way, and a forked child behaves as if it had them too.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from countermand import Ledger

START = """
import os, signal, sys, threading, time
from pathlib import Path
sys.path.insert(0, {tests!r})
from notes import opened
from countermand import Ledger, LedgerError
folder = Path({folder!r})

def in_a_child(work):
    '''Fork, work, and end like any program does.'''
    child = os.fork()
    if child == 0:
        signal.alarm(20)
        work()
        sys.exit(0)
    return child

def ends_well(child):
    return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0

"""


def play(folder: Path, scene: str) -> str:
    """Run a scene in a process of its own, and return what it said."""

    start = START.format(tests=str(Path(__file__).parent), folder=str(folder))
    done = subprocess.run(
        [sys.executable, "-c", start + dedent(scene)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert done.returncode in (0, -9), done.stderr
    return done.stdout


def can_open(folder: Path) -> bool:
    return "yes" in play(folder, """
        try:
            Ledger(folder / "effects.db").close()
            print("yes")
        except LedgerError as error:
            assert "in use" in str(error)
    """)


@pytest.mark.parametrize("name", ["effects.db", "effects.db.lock", "*"])
def test_reading_the_file_lets_nobody_else_in(tmp_path: Path, name: str) -> None:
    folder = tmp_path / "here"
    folder.mkdir()
    with Ledger(folder / "effects.db"):
        if name == "*":
            shutil.copytree(folder, tmp_path / "a copy")
        else:
            (folder / name).read_bytes()
        assert not can_open(folder)
    assert can_open(folder)


def test_a_forked_child_is_refused_at_every_door(tmp_path: Path) -> None:
    said = play(tmp_path, """
        def try_all():
            for ask in (
                ledger.records,
                lambda: ledger.undo("run"),
                lambda: ledger.do("note", {"text": "hello"}, key="run/2"),
            ):
                try:
                    ask()
                except LedgerError as error:
                    print("Fork first" in str(error), flush=True)
            ledger.close()

        ledger, notes = opened(folder)
        # Somebody else is in the middle of a step, and in the child that never ends.
        half_way, go_on = threading.Event(), threading.Event()
        notes.at = lambda where: (half_way.set(), go_on.wait())
        make = lambda: ledger.do("note", {"text": "hello"}, key="run/1")
        step = threading.Thread(target=make, daemon=True)
        step.start()
        half_way.wait()
        assert ends_well(in_a_child(try_all))
        go_on.set()
        step.join()
        print([(step.key, step.phase, step.wanted_back) for step in ledger.records()])
    """)
    assert said.splitlines() == ["True", "True", "True", "[('run/1', 'made', False)]"]


def test_a_forked_child_that_ends_takes_nothing_along(tmp_path: Path) -> None:
    """Its copy of the open file is closed when it ends, and the parent is then killed."""

    play(tmp_path, """
        ledger, notes = opened(folder)
        for step in range(9):
            ledger.do("note", {"text": "hello"}, key=f"run/{step}")
            if step % 3 == 0:
                assert ends_well(in_a_child(lambda: None))
        os.kill(os.getpid(), signal.SIGKILL)
    """)
    with Ledger(tmp_path / "effects.db") as ledger:
        assert [step.phase for step in ledger.records()] == ["made"] * 9


def test_a_fork_does_not_hang_on_a_write_in_another_thread(tmp_path: Path) -> None:
    said = play(tmp_path, """
        ledger, notes = opened(folder)
        stop = threading.Event()

        def write():
            for step in range(10**6):
                if stop.is_set():
                    return
                ledger.do("note", {"text": "hello"}, key=f"run/{step}")

        thread = threading.Thread(target=write, daemon=True)
        thread.start()
        for _ in range(30):
            time.sleep(0.004)
            # The child closes its copy of the open file when it ends.
            assert ends_well(in_a_child(lambda: ledger._file._db.close()))
        stop.set()
        thread.join()
        steps = ledger.records()
        print(len(steps) > 0, len(steps) == len(list(folder.glob("run_*"))))
    """)
    assert said.split() == ["True", "True"]


def test_a_forked_child_can_have_a_ledger_of_its_own_in_every_thread(tmp_path: Path) -> None:
    said = play(tmp_path, """
        def work():
            (folder / "child").mkdir()
            own, notes = opened(folder / "child")
            write = lambda: own.do("note", {"text": "hello"}, key="run/1")
            thread = threading.Thread(target=write, daemon=True)
            thread.start()
            thread.join(10)
            print(not thread.is_alive() and [step.phase for step in own.records()], flush=True)

        ledger, _ = opened(folder)
        assert ends_well(in_a_child(work))
    """)
    assert said == "['made']\n"


@pytest.mark.parametrize("end", ["ledger.close()", "os.kill(os.getpid(), signal.SIGKILL)"])
def test_a_child_that_lives_on_does_not_keep_the_ledger(tmp_path: Path, end: str) -> None:
    child = int(play(tmp_path, f"""
        ledger, notes = opened(folder)
        # It keeps nothing of its parent's but what a fork gives it.
        child = os.fork()
        if child == 0:
            os.dup2(os.open(os.devnull, os.O_RDWR), 1)
            os.dup2(1, 2)
            time.sleep(20)
            os._exit(0)
        print(child, flush=True)
        {end}
    """))
    subprocess.run(["kill", "-0", str(child)], check=True)
    try:
        assert can_open(tmp_path)
    finally:
        subprocess.run(["kill", "-9", str(child)], check=True)
