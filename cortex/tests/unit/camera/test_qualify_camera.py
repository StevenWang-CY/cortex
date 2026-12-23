"""The command that measures the reading: honest about a mark that is missed, and it asks
before it opens a camera."""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from cortex.scripts import qualify_camera as command
from cortex.scripts.qualify_camera import (
    AFTER,
    JUDGES,
    SET_BY,
    Beside,
    Contact,
    Look,
    Truth,
    as_a_list,
    as_text,
    breaths,
    files,
    missed,
    recordings,
    table,
)
from cortex.services.camera import Camera, Nothing, Reading, Value
from cortex.tests.unit.camera.double import FakeFacts, FakeHardware, Life


def looks(published: int, wrong: int = 0, *, of: int = 100, what: str = "pulse") -> list[Look]:
    """So many looks of a minute, of which so many are published, and so many of these wrong."""

    return [
        Look("1113 before", 60, what, None if k >= published else 90.0 if k < wrong else 70.0, 70.0)
        for k in range(of)
    ]


GOOD = looks(85, 2) + looks(30, 2, what="breathing")


def test_all_marks_are_reached_or_it_says_which_is_not() -> None:
    assert missed(table(GOOD)) == []
    few = missed(table(looks(79) + GOOD[100:]))
    assert few == ["all: 0.79 published, not 0.80"]
    false = missed(table(looks(90, 4) + GOOD[100:]))
    assert false == ["all: 0.956 of these right, not 0.97"]
    assert len(missed(table(looks(50, 10) + GOOD[100:]))) == 2


def test_what_cannot_be_judged_is_not_reached() -> None:
    told = missed(table(GOOD[:100]))
    assert told == ["breathing: there are no recordings to judge it by"]
    assert missed(table(looks(0) + GOOD[100:])) == [
        "all: 0.00 published, not 0.80", "all: none of these right, not 0.97"
    ]


def test_looks_without_a_reference_do_not_count_and_are_told() -> None:
    without = [dataclasses.replace(look, true=None) for look in looks(10, of=14)]
    lines = table(GOOD + without)
    sixty = lines["all"][60]
    assert sixty is not None and sixty.looks == 100
    said = command.about_the_pulse(GOOD + without)
    assert "14 more looks of 60 s were left out" in said
    assert "10 of them would have been published" in said


def test_the_table_is_one_of_markdown() -> None:
    lines = as_text(table(GOOD)).splitlines()
    assert lines[0].startswith("| published / of these right") and lines[1].startswith("| ---")
    assert "| all | 100 | - | 0.85 / 0.976 | - |" in lines


@pytest.mark.parametrize("found", [[], GOOD, looks(10)])
def test_it_ends_with_1_unless_every_mark_is_reached(
    found: list[Look], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class Pool:
        def __init__(self, _: int) -> None: ...

        def __enter__(self) -> Pool:
            return self

        def __exit__(self, *_: object) -> None: ...

        def map(self, _: object, jobs: list[object]) -> list[list[Look]]:
            return [found]

    monkeypatch.setattr(command, "ProcessPoolExecutor", Pool)
    monkeypatch.setattr(command, "recordings", lambda _: ["one"] if found else [])
    assert command.main([str(tmp_path)]) == (0 if found is GOOD else 1)
    said = capsys.readouterr().out
    assert ("MISSED" in said) == (found is not GOOD and bool(found))


# -- who judges --------------------------------------------------------------------


def test_nobody_judges_what_they_have_set() -> None:
    assert len(SET_BY) == 36 and len(set(JUDGES)) == 40
    assert not SET_BY & set(JUDGES)
    assert set(AFTER) < set(JUDGES) and len(AFTER) == 10


def test_a_folder_with_everybody_gives_only_those_who_may_judge(tmp_path: Path) -> None:
    for name in ("1113_before", "1305_before", "1790_after", "1287_before"):
        video = name.replace("_", "_FullHDwebcam_")
        for path in (f"video/{video}.avi", f"meta/{video}.txt", f"ppg/{name}.PW"):
            if path == "ppg/1287_before.PW":
                continue  # without its sensor a video says nothing
            (tmp_path / path).parent.mkdir(exist_ok=True)
            (tmp_path / path).touch()
    assert [found.name for found in recordings(tmp_path)] == ["1113 before", "1790 after"]


def test_the_files_to_fetch_are_all_that_is_needed() -> None:
    names = files()
    assert len(names) == len(set(names)) == 3 * 50
    assert "video/1113_FullHDwebcam_before.avi" in names and "ppg/9869_after.PW" in names


# -- the truth -----------------------------------------------------------------------


def finger(rate: float, breath: float, seconds: float = 90.0, noise: float = 0.05) -> Contact:
    """The light through a finger, with a heart of this rate and so many breaths a minute."""

    t = np.arange(0, seconds, 0.01)
    into = np.sin(2 * np.pi * breath / 60 * t)
    turn = 2 * np.pi * np.cumsum(rate / 60 * (1 + 0.04 * into)) * 0.01
    beat = np.exp(-(((turn / (2 * np.pi)) % 1 - 0.3) ** 2) / 0.01)
    drawn = beat * (1 + 0.2 * into) + 0.3 * into
    return Contact(t, 100 + 20 * drawn + noise * np.random.default_rng(0).normal(0, 20, len(t)))


@pytest.mark.parametrize("rate", [48.0, 75.0, 118.0])
def test_the_beats_of_a_finger_give_its_rate(rate: float) -> None:
    said = Truth(finger(rate, 14.0)).rate(10, 70)
    assert said == pytest.approx(rate, abs=0.7)


def test_a_finger_that_has_left_the_sensor_gives_none() -> None:
    nothing = Contact(np.arange(0, 90, 0.01), np.random.default_rng(1).normal(100, 5, 9000))
    assert Truth(nothing).rate(10, 70) is None


def test_two_of_three_signs_have_to_agree_about_the_breath() -> None:
    signs = Truth(finger(72.0, 14.0)).breathing(90.0)
    assert breaths(signs, 10, 60) == pytest.approx(14.0, abs=0.5)
    t = np.arange(0, 90, 0.2)
    apart = [np.sin(2 * np.pi * rate / 60 * t) for rate in (10.0, 16.0, 24.0)]
    assert breaths(apart, 10, 60) is None


# -- with a camera ----------------------------------------------------------------------


def made_up() -> tuple[Callable[[], Camera], FakeHardware]:
    mac = FakeHardware()
    return lambda: Camera(FakeFacts(), Life(), hardware=mac), mac


@pytest.mark.parametrize("wish", ["--live", "--power"])
@pytest.mark.parametrize("answer", ["", "no", "y", "ja"])
def test_without_a_plain_yes_no_camera_is_opened(
    wish: str, answer: str, capsys: pytest.CaptureFixture[str]
) -> None:
    camera, mac = made_up()
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        return answer

    assert command.main([wish], ask=ask, camera=camera) == 1
    said = capsys.readouterr().out
    assert "opens the camera" in said and "The camera was not opened." in said
    assert len(asked) == 1 and mac.ledger.opened == 0 and mac.made == 0


def test_beside_another_instrument_every_look_is_one_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    camera, _ = made_up()
    given: list[list[float]] = []

    async def look(self: Camera, seconds: float = 60, earlier: list[float] = []) -> Reading:  # noqa: B006
        given.append(list(earlier))
        return Reading(Value(70.0 + len(given), 0.93), Nothing("not sure"), bool(earlier))

    monkeypatch.setattr(Camera, "look", look)
    answers = iter(["yes", "72", "", "x", "80"])
    assert command.main(["--live", "--times", "4"], ask=lambda _: next(answers), camera=camera) == 0
    said = capsys.readouterr().out
    assert given == [[], [71.0], [71.0, 72.0], [71.0, 72.0, 73.0]]
    assert "71.0 (0.93, first)" in said and "72.0 (0.93)" in said
    assert "4 of 4 looks gave a rate." in said
    assert "1 of 2 were within 5 of the other instrument" in said


def test_a_camera_with_a_rhythm_of_its_own_is_told() -> None:
    def beside(*rates: float) -> str:
        return as_a_list([Beside(Reading(Value(r, 0.9), Nothing("not sure")), r) for r in rates])

    assert "a rhythm of its own" in beside(75.0, 75.1, 74.9)
    assert "a rhythm of its own" not in beside(75.0, 76.1, 74.9, 73.0)


def test_what_it_would_open_is_a_camera_with_the_facts_of_this_mac() -> None:
    owner = command.of_this_mac()
    assert isinstance(owner, Camera) and not owner.facts.paused()
    assert asyncio.run(owner.stop())
