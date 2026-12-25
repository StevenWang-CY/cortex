"""The daemon by itself is gone as soon as its time is up, whatever a thread of it waits for.

Each story runs in a process of its own, because the end of a process is what it is about.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from cortex.libs.utils.daemon_process import DaemonProcess

TIME = 1.0
"""Seconds that the daemon has for its end here."""
HANGS = 40.0
"""Seconds for which the thread waits."""

THE_DAEMON = f"""
import asyncio, sys, time
from pathlib import Path
from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.scripts import run_dev
from cortex.services import runtime_daemon
from cortex.tests.support.daemon import played

folder, what = sys.argv[1:]
runtime_daemon.ENDS_WITHIN, runtime_daemon.FOR_THE_DATABASE = {TIME}, 0.2
daemon, run = played(Path(folder)), runtime_daemon.CortexDaemon.run

def hangs(*_):
    print("there", flush=True)
    time.sleep({HANGS})

async def something_hangs():
    await daemon.begun.wait()
    if what == "the disk":
        await daemon.home.database.transaction(hangs)
    elif what == "the Keychain":
        await asyncio.to_thread(hangs)
    print("there", flush=True)

async def runs():
    beside = asyncio.create_task(something_hangs())
    await run(daemon)

if what == "the disk at the start":
    daemon.home.database._open_sync = hangs
daemon.run = runs
run_dev.CortexDaemon = lambda config: daemon
DaemonProcess.find = lambda self: set()
sys.argv[1:] = []
run_dev.main()
"""


@pytest.mark.parametrize("what", ["nothing", "the disk", "the disk at the start", "the Keychain"])
def test_the_process_is_gone_in_time_whatever_hangs(tmp_path: Path, what: str) -> None:
    way = os.pathsep.join(entry for entry in sys.path if entry)
    process = subprocess.Popen(
        [sys.executable, "-c", THE_DAEMON, str(tmp_path / "storage"), what], cwd=tmp_path,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        env={**os.environ, "PYTHONPATH": way},
    )  # fmt: skip
    try:
        assert process.stdout is not None
        said: list[str] = []
        for line in process.stdout:  # Its log is among what it says.
            said.append(line)
            if line == "there\n":
                break
        assert said[-1:] == ["there\n"], "".join(said)
        assert DaemonProcess.written() == process.pid
        before = time.monotonic()
        process.terminate()
        assert process.wait(HANGS / 2) == 0
        assert time.monotonic() - before < TIME + 5
        if what in {"nothing", "the Keychain"}:
            assert DaemonProcess.written() is None, "nothing of the daemon was at work any more"
    finally:
        process.kill()
        process.communicate()
