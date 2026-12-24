"""Somebody opens Cortex, and one runs already."""

from __future__ import annotations

import signal
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from cortex.tests.support.daemon import a_free_port
from cortex.tests.support.earlier import Earlier
from cortex.tests.support.program import ONLY_OURS, Home, Program
from cortex.tests.whole.conftest import Opens


def test_the_second_one_brings_the_first_to_the_front_and_goes(opens: Opens) -> None:
    first = opens().ready()
    second = opens(ports=first.ports)
    assert second.ends(within=20) == 0
    assert first.health()["ready"], "and nothing has happened to that one"
    first.send(signal.SIGTERM)
    # In the log are both, for they have one home.
    assert first.ends(within=15) == 0
    assert "Cortex runs already, as" in first.log and "Cortex daemon stopped" in first.log


@pytest.mark.parametrize(("planted", "told"), [
    (["macOS names nobody who listens"], "Another account of this Mac has it open."),
    ([], "It does not answer."),
])
def test_one_with_another_key_stays_and_somebody_is_told(
    opens: Opens, tmp_path: Path, planted: list[str], told: str
) -> None:
    """That of another account has another home, and lets nobody in who comes from here."""

    first = opens().ready()
    second = opens(*planted, at=Home(tmp_path / "with another key"), hand=True, ports=first.ports)
    second.reads(told)
    second.reads(told, "menu")
    second.does("menu", "Quit this one")
    assert second.ends(within=15) == 0
    assert first.health()["ready"]
    first.send(signal.SIGTERM)
    assert first.ends(within=15) == 0
    assert first.in_order() == []


def test_one_that_lets_nobody_in_can_be_quit_for_the_new_one(opens: Opens, tmp_path: Path) -> None:
    """If it belongs to this account. It ends in order, as if somebody had quit it there."""

    first = opens().ready()
    second = opens(ONLY_OURS, at=Home(tmp_path / "with another key"), ports=first.ports)
    second.reads("It does not answer.")
    second.does("menu", "Quit the other one")
    assert first.ends(within=20) == 0 and first.in_order(ports=False) == []
    second.ready()
    second.does("menu", "Quit Cortex")
    assert second.ends(within=15) == 0 and wrong_since_then(second) == []


def wrong_since_then(program: Program) -> list[str]:
    """What is not as it should be, but for what it wrote down while the other one was in its way."""

    about_the_other = "Cortex runs already, as", "has not answered /dashboard/raise: NotCortex"
    return [line for line in program.in_order() if not any(words in line for words in about_the_other)]


@pytest.fixture
def earlier(tmp_path: Path) -> Iterator[Callable[[int], tuple[Earlier, tuple[int, int]]]]:
    """Starts one from before the update, with the two ports that it has."""

    started: list[Earlier] = []

    def start(refuses: int) -> tuple[Earlier, tuple[int, int]]:
        ports = a_free_port(), a_free_port()
        started.append(Earlier(tmp_path / "earlier", ports, refuses=refuses))
        return started[-1], ports

    yield start
    for one in started:
        one.kill()


@pytest.mark.parametrize("refuses", [401, 404], ids=["0.5 and 0.6", "0.4"])
def test_one_from_before_the_update_is_quit_with_one_press_and_this_one_begins(
    opens: Opens, earlier: Callable[[int], tuple[Earlier, tuple[int, int]]], refuses: int
) -> None:
    """Somebody opens the new one before the old one was quit. That knows neither the key nor what it
    is asked, but a signal it obeys, and nothing of its day is lost."""

    old, ports = earlier(refuses)
    this = opens(ONLY_OURS, ports=ports)
    this.reads("An older Cortex is still running.")
    this.reads("An older Cortex is still running.", "menu")
    assert old.runs, "nobody ends it before somebody says so"
    this.does("menu", "Quit the other one")
    this.reads("Stopping the other Cortex.")
    this.ready()
    assert old.day.read_text() == "written down" and not old.runs
    assert f"SIGTERM to {old.number}" in this.log and "SIGKILL" not in this.log
    this.does("menu", "Quit Cortex")
    assert this.ends(within=15) == 0
    assert wrong_since_then(this) == []
