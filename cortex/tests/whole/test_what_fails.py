"""A part of the program fails, or hangs. Everything else goes on, and it always ends."""

from __future__ import annotations

import signal
from pathlib import Path

from cortex.tests.support.program import Home
from cortex.tests.whole.conftest import Opens

CANNOT = "This window can’t be shown."


def test_windows_that_cannot_be_built_and_a_menu_that_draws_nothing(opens: Opens) -> None:
    program = opens(
        "the window cannot be built", "the card cannot be built", "the menu fails at every letter"
    ).ready()
    program.reads(CANNOT, "menu")
    program.does("menu", "Quit Cortex")
    assert program.ends(within=15) == 1, "the menu could not say either that Cortex is stopping"
    assert "Cortex daemon stopped" in program.log
    assert program.log.count("Something went wrong in Windows.show") == 1


HANGS = {
    "the card fails as it goes": 1, "the card hangs as it goes": 1, "the start waits for ever": 0,
    "the start stands still": 1, "the end stands still": 1,
}  # fmt: skip


def test_it_ends_whatever_hangs(opens: Opens, tmp_path: Path) -> None:
    """Within the time there is, with a code that says whether it was in order. And whatever it
    was, the next start is well."""

    homes = {planted: Home(tmp_path / planted) for planted in HANGS}
    programs = {planted: opens(planted, "four seconds are enough", at=home) for planted, home in homes.items()}
    for planted, program in programs.items():
        if planted.startswith("the start"):
            program.until((homes[planted].support / "daemon.pid").exists, "it begins")
        else:
            program.ready()
        program.send(signal.SIGTERM)
    assert {planted: program.ends(within=20) for planted, program in programs.items()} == HANGS
    ended = {planted for planted, program in programs.items() if "Cortex daemon stopped" in program.log}
    assert ended == {"the card fails as it goes", "the start waits for ever"}
    again = [opens(at=home) for home in homes.values()]
    for program in again:
        program.ready().send(signal.SIGTERM)
    assert [(program.ends(within=15), program.in_order()) for program in again] == [(0, [])] * len(HANGS)
