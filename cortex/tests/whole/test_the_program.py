"""It begins, ends in every way there is, and begins again after every end."""

from __future__ import annotations

import signal
import time
from collections.abc import Callable
from pathlib import Path

from cortex.tests.support.program import Home, Program
from cortex.tests.whole.conftest import Opens

QUITS = "Cortex is to quit"

WAYS: dict[str, Callable[[Program], object]] = {
    "Control-C": lambda program: program.send(signal.SIGINT),
    "a browser": lambda program: program.ask("POST", "/shutdown"),
}


def test_it_ends_in_order_whoever_wants_that(opens: Opens, tmp_path: Path) -> None:
    """The very program that somebody has, and nothing in it but that."""

    programs = {way: opens(at=Home(tmp_path / way)) for way in WAYS}
    for way, program in programs.items():
        WAYS[way](program.ready())
    for way, program in programs.items():
        assert (way, program.ends(within=15), program.in_order()) == (way, 0, [])


NOT_YET = tuple(f"cortex.apps.desktop_shell.{part}" for part in (
    "app.days", "app.settings", "app.request", "app.over_http", "views.days", "views.settings.page",
    "views.settings.leaf", "views.claude.request", "views.setup.window", "views.suggestion", "views.breathing",
)) + ("cortex.services.runtime_daemon", "cortex.services.llm_engine", "cortex.storage", "numpy", "httpx", "anthropic")


def test_nobody_waits_for_what_the_first_picture_does_not_need(opens: Opens) -> None:
    """Whoever opens Cortex looks at a screen without it until all of that is loaded."""

    program = opens("it says what is loaded")
    loaded = program.says("what is loaded")
    assert "cortex.apps.desktop_shell.views.today.page" in loaded, "that is the first picture"
    assert [name for name in loaded if name.startswith(NOT_YET)] == []
    program.send(signal.SIGTERM)
    assert program.ends(within=15) == 0


def test_a_person_at_it(opens: Opens) -> None:
    """They look around before Cortex is there, type a goal, close the window, open it again and quit
    in the menu. What they have written and where the window stood is there the next time."""

    program = opens(hand=True)
    # Each place is loaded now, and so is Cortex, in another thread.
    for place in ("settings", "days", "today"):
        program.does("goes", place)
    program.ready()
    program.reads("What are you working on?")
    program.does("types", "Write the letter to Anna")
    stood = program.does("moves", "120", "90")

    program.does("closes")
    time.sleep(0.3)
    assert QUITS not in program.log and program.health()["ready"], "that was only a window"
    program.does("comes_back")
    program.reads("Write the letter to Anna")

    program.does("types", "Write the letter to Boris")
    program.does("menu", "Quit Cortex")
    assert program.ends(within=15) == 0
    assert program.in_order() == []

    again = opens(hand=True).ready()
    again.reads("Write the letter to Boris")
    assert again.does("stands") == stood
    again.does("quits")
    assert again.ends(within=15) == 0, "Qt's own quit goes the same way"
    assert again.in_order() == []


def test_the_plug_is_pulled(opens: Opens) -> None:
    program = opens(hand=True).ready()
    program.reads("What are you working on?")
    program.does("types", "Write the letter to Anna")
    program.does("returns")
    # The window shows it at once. The menu does so when Cortex has said it, and what Cortex says is
    # on the disk by then.
    program.reads("Write the letter to Anna", "menu")
    program.kill()

    again = opens(hand=True).ready()
    again.reads("Write the letter to Anna")
    again.send(signal.SIGTERM)
    assert again.ends(within=15) == 0
    assert again.in_order() == []


def test_somebody_quits_while_it_begins(opens: Opens, tmp_path: Path) -> None:
    """And once more, because nothing seems to happen. Whatever has begun by then ends in order,
    and the next start is well."""

    homes = [Home(tmp_path / str(number)) for number in range(4)]
    programs = [opens(at=home) for home in homes]
    how = [signal.SIGINT, signal.SIGTERM] * 2
    for program, number in zip(programs, how, strict=True):
        # A bit later for each, from before the first picture to after the start.
        time.sleep(0.2)
        program.send(number).send(number)
    for program, number in zip(programs, how, strict=True):
        code = program.ends(within=15)
        if QUITS not in program.log:
            assert code in (-number, 128 + number), "nobody was there yet who could have heard it"
        else:
            assert code == 0
            assert "Cortex daemon started" not in program.log or program.in_order() == []
    again = [opens(at=home) for home in homes]
    for program in again:
        program.ready().send(signal.SIGTERM)
    assert [(program.ends(within=15), program.in_order()) for program in again] == [(0, [])] * 4
