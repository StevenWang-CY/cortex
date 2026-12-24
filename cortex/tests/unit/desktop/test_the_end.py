"""The program ends when somebody or macOS wants it to, in order, and never without its daemon.

A played ``quit()`` proves nothing about that. So this is the real program in a process of its
own, with macOS's own questions.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS asks these questions")

BEGINS = ["begins", "the mark", "a window", "joined"]


def ends(how: str, needs: float = 0.2) -> tuple[int, list[str], float]:
    began = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", "cortex.tests.support.unseen", how, str(needs)],
        capture_output=True, text=True, timeout=60, env=dict(os.environ),
    )  # fmt: skip
    assert "Traceback" not in done.stderr, done.stderr
    return done.returncode, done.stdout.splitlines(), time.monotonic() - began


def test_macos_waits_until_everything_has_been_put_away() -> None:
    """Command-Q, the Dock, and somebody who logs out. macOS ends the program itself then."""

    code, course, _ = ends("macos")
    assert (code, course) == (0, [*BEGINS, "stops", "ended"])


def test_the_mark_in_the_dock_reaches_the_program() -> None:
    code, course, _ = ends("the dock first")
    assert (code, course) == (0, [*BEGINS, "a window", "stops", "ended"])


def test_who_presses_twice_changes_nothing() -> None:
    code, course, _ = ends("macos, twice")
    assert (code, course) == (0, [*BEGINS, "stops", "ended"])


def test_a_signal_ends_it_in_the_same_order() -> None:
    """From a terminal, and from the daemon when a browser wants Cortex to quit."""

    code, course, _ = ends("terminal")
    assert (code, course) == (0, [*BEGINS, "stops", "ended", "comes back"])


def test_a_daemon_that_has_gone_keeps_nobody() -> None:
    code, course, _ = ends("by itself")
    assert (code, course) == (0, [*BEGINS, "ended", "comes back"])


def test_a_daemon_that_does_not_end_is_ended() -> None:
    """Somebody who shuts the Mac down waits so long, and no longer."""

    code, course, took = ends("hangs", needs=30)
    assert (code, course) == (1, [*BEGINS, "stops"])
    assert took < 20
