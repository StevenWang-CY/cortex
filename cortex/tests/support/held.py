"""Runs a program for as long as whoever has started this is there.

    python -I -S held.py <the number of whoever starts it> <command>

Whoever runs tests may end them at any moment, and nobody is left then to stop what they had
started. This looks three times a second. If they are gone, so is the program at once, with
everything that it has started itself. Otherwise nobody notices that something is in between:
what is read and written goes straight through, signals are handed on, and this ends when the
program does, with its code.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from types import FrameType


def held_by(starter: int) -> list[str]:
    """What goes in front of a command, so that it runs like that."""

    return [sys.executable, "-I", "-S", __file__, str(starter)]


def main(starter: int, command: list[str]) -> int:
    if os.getpgrp() != os.getpid():
        # In the end this whole group is killed. So nobody else is in it.
        os.setpgid(0, 0)
    program: subprocess.Popen[bytes] | None = None
    early: list[int] = []

    def hand_on(number: int, _: FrameType | None) -> None:
        if program is None:
            early.append(number)
        else:
            program.send_signal(number)

    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, hand_on)
    program = subprocess.Popen(command)
    for number in early:
        program.send_signal(number)
    threading.Thread(target=_watch, args=(starter,), daemon=True).start()
    code = program.wait()
    return code if code >= 0 else 128 - code


def _watch(starter: int) -> None:
    while os.getppid() == starter:
        time.sleep(0.3)
    os.killpg(0, signal.SIGKILL)


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), sys.argv[2:]))
