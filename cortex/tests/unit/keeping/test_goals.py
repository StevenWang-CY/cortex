"""The goal of today, and those of before."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cortex.services.keeping.goals import FILE, LONGEST, MOST, Goal, Goals
from cortex.tests.unit.keeping.conftest import HERE, Time, Told, at


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / FILE


def begin(path: Path, clock: Time, told: Told | None = None) -> Goals:
    return Goals(path, clock, lambda: HERE, told or Told())


def test_at_first_there_is_none(path: Path, clock: Time) -> None:
    goals = begin(path, clock)
    assert (goals.current, goals.title, goals.recent()) == (None, "", [])


def test_a_goal_is_what_was_typed(path: Path, clock: Time) -> None:
    told = Told()
    goals = begin(path, clock, told)
    goals.set("  Write the   chapter on clocks ")
    assert goals.current == Goal("Write the chapter on clocks", at(14))
    assert (goals.title, told.times) == ("Write the chapter on clocks", 1)


def test_an_empty_one_ends_it_and_it_can_be_chosen_again(path: Path, clock: Time) -> None:
    told = Told()
    goals = begin(path, clock, told)
    goals.set("Thesis")
    goals.set(" ")
    assert (goals.current, goals.recent(), told.times) == (None, ["Thesis"], 2)
    assert begin(path, clock).current is None


def test_the_goal_outlives_a_restart_on_the_same_day(path: Path, clock: Time) -> None:
    begin(path, clock).set("Thesis")
    clock.passes(5 * 60)
    assert begin(path, clock).current == Goal("Thesis", at(14))


def test_the_next_morning_there_is_none(path: Path, clock: Time) -> None:
    goals = begin(path, clock)
    goals.set("Thesis")
    clock.passes(13 * 60 + 59)
    assert goals.title == "Thesis"
    clock.passes(1)
    assert (goals.current, begin(path, clock).current) == (None, None)
    assert goals.recent() == ["Thesis"]


def test_the_same_goal_again_was_not_begun_anew(path: Path, clock: Time) -> None:
    goals = begin(path, clock)
    goals.set("write thesis")
    clock.passes(60)
    goals.set("Write Thesis")
    assert goals.current == Goal("Write Thesis", at(14))
    assert goals.recent() == ["Write Thesis"]


def test_the_latest_goals_come_first_each_of_them_once(path: Path, clock: Time) -> None:
    goals = begin(path, clock)
    for title in ("one", "two", "three", "One"):
        clock.passes(1)
        goals.set(title)
    assert goals.recent() == ["One", "three", "two"] == begin(path, clock).recent()


def test_a_goal_is_a_line_and_there_are_not_ever_more_of_them(path: Path, clock: Time) -> None:
    goals = begin(path, clock)
    goals.set("x" * 500)
    assert len(goals.title) == LONGEST
    for number in range(60):
        goals.set(f"goal {number}")
    assert len(goals.recent()) == len(begin(path, clock).recent()) == MOST


def test_goals_of_older_versions_are_still_there(path: Path, clock: Time) -> None:
    old = {
        "version": 1,
        "goals": [
            {"id": "a", "title": "older", "last_used_at": "2026-12-01T09:00:00+00:00", "metadata": {}},
            {"id": "b", "title": "newer", "last_used_at": "2026-12-20T09:00:00"},
            {"id": "c", "title": "", "last_used_at": "2026-12-20T09:00:00"},
            {"id": "d", "title": "never", "last_used_at": "one day"},
            "nonsense",
        ],
    }
    path.write_text(json.dumps(old))
    goals = begin(path, clock)
    assert (goals.recent(), goals.current) == (["newer", "older"], None)


@pytest.mark.parametrize("text", ["", "[]", "{", "null", '{"goals": 3, "current": []}'])
def test_a_file_that_makes_no_sense_is_no_goal(path: Path, clock: Time, text: str) -> None:
    path.write_text(text)
    assert (begin(path, clock).recent(), begin(path, clock).title) == ([], "")


def test_a_goal_holds_even_if_it_cannot_be_written_down(tmp_path: Path, clock: Time) -> None:
    (tmp_path / "a file").write_text("")
    goals = begin(tmp_path / "a file" / FILE, clock)
    goals.set("Thesis")
    assert goals.title == "Thesis"


async def test_forgotten_goals_are_gone(path: Path, clock: Time) -> None:
    told = Told()
    goals = begin(path, clock, told)
    goals.set("Thesis")
    with pytest.raises(RuntimeError):
        async with goals.forget():
            raise RuntimeError("something else could not be erased")
    assert goals.title == "Thesis"
    async with goals.forget():
        pass
    assert (goals.current, goals.recent(), path.exists(), told.times) == (None, [], False, 2)
