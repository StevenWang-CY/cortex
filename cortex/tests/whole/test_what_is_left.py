"""Whoever runs tests may end them at any moment, and nothing that they have started goes on."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path

import cortex
from cortex.tests.support.program import Home

A_RUN_OF_TESTS = """
import sys, time
from pathlib import Path
from cortex.tests.support.program import Home, Program

program = Program(Home(Path(sys.argv[1])), "it has started something").ready()
print(program.process.pid, flush=True)
time.sleep(600)
"""


def _of(group: int) -> list[str]:
    """The commands of all processes in it that still run."""

    every = subprocess.run(
        ["ps", "-axo", "pgid=,stat=,command="], capture_output=True, text=True, check=True
    )
    rows = [line.split(None, 2) for line in every.stdout.splitlines()]
    return [command for its, how, command in rows if its == str(group) and not how.startswith("Z")]


def test_a_run_that_is_cut_off_leaves_nothing_behind(home: Home) -> None:
    run = subprocess.Popen(
        [sys.executable, "-c", A_RUN_OF_TESTS, str(home.folder)], text=True, stdout=subprocess.PIPE,
        cwd=Path(cortex.__file__).resolve().parents[1],
    )  # fmt: skip
    assert run.stdout is not None
    group = int(run.stdout.readline())
    try:
        there = _of(group)
        for part in ("held.py", "cortex.tests.support.hand", "sleep 600"):
            assert any(part in command for command in there), f"{part} is not among {there}"
        run.kill()
        run.wait()
        end = time.monotonic() + 10
        while left := _of(group):
            assert time.monotonic() < end, f"these go on: {left}"
            time.sleep(0.1)
    finally:
        run.kill()
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(group, signal.SIGKILL)
