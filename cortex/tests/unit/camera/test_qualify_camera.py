"""The command that measures the reading: honest about a mark that is missed, and it asks
before it opens a camera."""

from __future__ import annotations

import asyncio
import dataclasses
import re
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from cortex.scripts import qualify_camera as command
from cortex.scripts.camera_trial import videos
from cortex.scripts.camera_trial.energy import Drawn, drawn_so_far
from cortex.scripts.camera_trial.finger import Contact, Truth, breaths, rhythm
from cortex.scripts.camera_trial.live import Beside, as_a_list, camera_power, lamps
from cortex.scripts.camera_trial.videos import recordings
from cortex.scripts.qualify_camera import (
    AFTER,
    JUDGES,
    SEEN,
    Look,
    as_text,
    files,
    missed,
    table,
)
from cortex.services.camera import Camera, Nothing, Reading, Value
from cortex.services.camera.camera import Hardware
from cortex.services.camera.frames import Frame
from cortex.services.camera.reading import rate_of_breathing, rate_of_pulse
from cortex.services.camera.session import Patience
from cortex.tests.unit.camera.double import (
    PACE,
    FakeDevice,
    FakeFacts,
    FakeHardware,
    Ledger,
    Life,
    Person,
    Played,
    Scene,
    SkinFinder,
    somebody,
)
from cortex.tests.unit.camera.signals import alive


def looks(published: int, wrong: int = 0, *, of: int = 100, what: str = "pulse") -> list[Look]:
    """So many looks of a minute, of which so many are published, and so many of these wrong."""

    return [
        Look("1024 before", 60, what, None if k >= published else 90.0 if k < wrong else 70.0, 70.0)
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
    monkeypatch.setattr(command, "recordings", lambda *_: ["one"] if found else [])
    assert command.main([str(tmp_path)]) == (0 if found is GOOD else 1)
    said = capsys.readouterr().out
    assert ("MISSED" in said) == (found is not GOOD and bool(found))


# -- who judges --------------------------------------------------------------------


def test_nobody_judges_what_was_chosen_or_tried_with_them() -> None:
    assert len(SEEN) == 116 and len(set(JUDGES)) == 40
    assert not SEEN & set(JUDGES)
    assert set(AFTER) < set(JUDGES) and len(AFTER) == 10


def test_a_folder_with_everybody_gives_only_those_who_may_judge(tmp_path: Path) -> None:
    for name in ("1024_before", "1305_before", "3465_after", "1149_before"):
        video = name.replace("_", "_FullHDwebcam_")
        for path in (f"video/{video}.avi", f"meta/{video}.txt", f"ppg/{name}.PW"):
            if path == "ppg/1149_before.PW":
                continue  # without its sensor a video says nothing
            (tmp_path / path).parent.mkdir(exist_ok=True)
            (tmp_path / path).touch()
    assert [found.name for found in recordings(tmp_path, SEEN)] == ["1024 before", "3465 after"]


def test_the_files_to_fetch_are_all_that_is_needed() -> None:
    names = files()
    assert len(names) == len(set(names)) == 3 * 50
    assert "video/1024_FullHDwebcam_before.avi" in names and "ppg/9464_after.PW" in names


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


@pytest.mark.parametrize("rate", [7.0, 8.5, 31.5, 35.0])
def test_a_finger_that_is_outside_of_what_is_told_is_no_truth(rate: float) -> None:
    """If it stuck at the edge, it would call a right reading wrong, and a wrong one right."""

    t = np.arange(0, 90, 0.2)
    outside, inside = np.sin(2 * np.pi * rate / 60 * t), np.sin(2 * np.pi * 14 / 60 * t)
    assert rhythm(outside[50:350]) is None and rhythm(inside[50:350]) == pytest.approx(14, abs=0.2)
    assert breaths([outside, outside, inside], 10, 60) is None
    assert breaths([outside, inside, inside], 10, 60) == pytest.approx(14, abs=0.2)


# -- the way of a video ---------------------------------------------------------------------


@pytest.fixture
def film(monkeypatch: pytest.MonkeyPatch) -> Callable[[float, int], tuple[Any, Any]]:
    """A video of somebody with a pulse of 66 who breathes fifteen times a minute, and Vision
    played by something that finds them by the colour of their skin."""

    show = alive()

    def pictures(_: object) -> Iterator[Frame]:
        return (Frame(k / PACE, *show(k / PACE, k)) for k in range(int(125 * PACE)))

    vision = SimpleNamespace(Faces=lambda: SkinFinder(tremble=0.3))
    monkeypatch.setattr(videos, "pictures", pictures)
    monkeypatch.setitem(sys.modules, "cortex.services.camera.faces", vision)
    return show


ONE = videos.Recording("1024 before", Path("none.avi"), Path("none.PW"), Path("none.txt"))


async def test_a_video_is_seen_as_the_app_would_see_a_camera(film: Any, tmp_path: Path) -> None:
    """The table is worth something only if the pictures go the same way."""

    left = videos.what_is_left(ONE, tmp_path)
    mac, clock = FakeHardware(finder=lambda: SkinFinder(tremble=0.3)), Played()
    mac._picture = clock.pictures(film)
    app = await Camera(FakeFacts(), clock, hardware=mac, patience=Patience(look=0.002)).look()
    trace = videos.part(left, 2.0, 62.0)
    rate, breathing = rate_of_pulse(trace), rate_of_breathing(trace)
    assert isinstance(rate, Value) and isinstance(app.rate, Value)
    assert rate.value == pytest.approx(app.rate.value, abs=0.5)
    assert isinstance(breathing, Value) and isinstance(app.breathing, Value)
    assert breathing.value == pytest.approx(app.breathing.value, abs=0.2)
    # What is kept for the next time is the same, and no picture and no shape of a face.
    kept = videos.what_is_left(ONE, tmp_path)
    assert all(np.array_equal(kept[key], left[key], equal_nan=True) for key in left)
    assert {key: value.shape[1:] for key, value in kept.items() if value.ndim > 1} == {
        "cells": (58, 3), "beside": (12, 3), "head": (3,),
    }


def test_the_looks_into_a_recording_are_held_against_its_sensor(
    film: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = Truth(finger(66.0, 15.0, seconds=125.0))
    monkeypatch.setattr(videos.Recording, "truth", lambda self: truth)
    made = command.looks((ONE, None))
    pulse = [look for look in made if look.what == "pulse" and look.seconds == 60]
    assert len(pulse) >= 3 and all(look.right for look in pulse)
    for what in (command.BREATHING, command.LINE):
        some = [look for look in made if look.what == what and look.seconds == 60]
        assert len(some) >= 3 and all(look.right for look in some)
    session = [look for look in made if look.what == command.SESSION]
    assert len(session) == 2 and all(look.right for look in session)


# -- with a camera ----------------------------------------------------------------------


def owner_of(facts: FakeFacts | None = None) -> Callable[[Hardware], Camera]:
    return lambda hardware: Camera(facts or FakeFacts(), Life(), hardware=hardware)


@pytest.mark.parametrize("wish", ["--live", "--power"])
@pytest.mark.parametrize("answer", ["", "no", "y", "ja"])
def test_without_a_plain_yes_no_camera_is_opened(
    wish: str, answer: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: int) -> None:
        raise AssertionError("it would have opened the camera of this Mac")

    monkeypatch.setattr(command, "_at_a_pace", refuse)
    mac, asked = FakeHardware(), list[str]()

    def ask(question: str) -> str:
        asked.append(question)
        return answer

    assert command.main([wish], ask=ask, camera=owner_of(), mac=mac) == 1
    said = capsys.readouterr().out
    assert "opens the camera" in said and "The camera was not opened." in said
    assert len(asked) == 1 and mac.ledger.opened == 0 and mac.made == 0


def test_beside_another_instrument_every_look_is_one_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    given: list[list[float]] = []

    async def look(self: Camera, seconds: float = 60, earlier: list[float] = []) -> Reading:  # noqa: B006
        given.append(list(earlier))
        return Reading(Value(70.0 + len(given), 0.93), Nothing("not sure"), bool(earlier))

    monkeypatch.setattr(Camera, "look", look)
    answers = iter(["yes", "72", "", "x", "80"])
    done = command.main(
        ["--live", "--times", "4"], ask=lambda _: next(answers), camera=owner_of(),
        mac=FakeHardware(),
    )
    assert done == 0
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


def test_after_each_look_it_says_what_the_camera_was_like(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """How long it needs, and at which pace it really sends."""

    wakes = somebody(Person(light=lambda t: 0.3 if t < 0.8 else 1.0), seconds=60)
    minute = Scene(
        frames=150, then="lid", begins_after=0.3, ends_after=0.2, pace=14.985, speed=3.0
    )
    mac = FakeHardware(minute, picture=wakes)
    answers = iter(["yes"])
    command.main(
        ["--live", "--times", "1"], ask=lambda _: next(answers), camera=owner_of(), mac=mac
    )
    said = capsys.readouterr().out
    assert "The lid was closed." in said
    # The Mac that runs this may be busy. Then both take a little longer.
    first = re.search(r"The first picture came after (\d\.\d) s", said)
    release = re.search(r"macOS took (\d\.\d) s to release the camera", said)
    assert first and 0.3 <= float(first[1]) < 2.0
    assert release and 0.2 <= float(release[1]) < 2.0
    assert "its light was right 0.7 s later. 14.9850 pictures a second." in said
    assert "trembles 120 times a second seems to do so 7 times a minute" in said


@pytest.mark.parametrize(
    ("pace", "often"),
    [(15.0, []), (30.0, []), (14.999, []), (14.985, [120]), (15.01, [120]), (14.3, [100]),
     (25.0, []), (24.0, []), (24.05, [120])],
)
def test_which_pace_makes_a_breath_of_a_lamp(pace: float, often: list[int]) -> None:
    said = lamps(pace)
    assert [each for each in (100, 120) if f"trembles {each} times" in said] == often


def test_what_it_would_open_is_a_camera_with_the_facts_of_this_mac() -> None:
    owner = command.of_this_mac(FakeHardware())
    assert isinstance(owner, Camera) and not owner.facts.paused()
    assert asyncio.run(owner.stop())


# -- what the camera draws ------------------------------------------------------------------


class Battery:
    """A Mac that draws 5 W, and more while a camera is on. Its battery adds that up every
    second and tells the sum once a minute."""

    def __init__(self, more: dict[int, float]) -> None:
        self.more = more
        self.second = 0
        self.sum = self.told_sum = 1_000_000
        self.told_at = 0
        self.ledger = Ledger()
        self.on: dict[int, FakeDevice] = {}
        self.waits = 0

    def device(self, pace: int) -> FakeDevice:
        self.on[pace] = FakeDevice(Scene(speed=1.0), somebody(), self.ledger)
        return self.on[pace]

    def wait(self, seconds: float) -> None:
        self.waits += 1
        for _ in range(100):  # until a camera that was just asked for is on
            if self.ledger.opened == len(self.on) or not self.on:
                break
            time.sleep(0.01)
        for _ in range(int(seconds)):
            drawn = 5000 + sum(
                self.more[pace] * 1000 for pace, device in self.on.items() if device.light
            )
            self.second, self.sum = self.second + 1, self.sum + round(drawn)
            if self.second % 60 == 0:
                self.told_sum, self.told_at = self.sum, self.second

    def drawn(self) -> Drawn:
        return Drawn(self.told_sum, self.told_at)


def test_what_the_camera_draws_is_the_difference_between_on_and_off(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The minute in which it was switched on belongs to neither."""

    battery = Battery({30: 0.9, 15: 0.6})
    battery.wait(37)  # it does not begin when the battery does
    done = camera_power(
        1, 3, lambda _: "yes", battery.device, drawn=battery.drawn, wait=battery.wait
    )
    said = capsys.readouterr().out
    assert done == 0
    assert "30 pictures a second cost 0.90 W more" in said
    assert "15 pictures a second cost 0.60 W more" in said
    assert battery.ledger.opened == battery.ledger.released == 2
    assert battery.second <= 16 * 60  # as long as it has said


def test_without_a_battery_that_counts_no_camera_is_opened(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(_: int) -> Any:
        raise AssertionError

    assert camera_power(1, 1, lambda _: "yes", refuse, drawn=lambda: None) == 1
    assert "no battery" in capsys.readouterr().out


@pytest.mark.parametrize("after", [0, 5 * 60])
def test_a_battery_that_tells_nothing_new_is_not_waited_for_for_ever(after: int) -> None:
    """Before the camera is on for the first time, and while it is."""

    battery = Battery({30: 1.0, 15: 1.0})

    def drawn() -> Drawn:
        return battery.drawn() if battery.second <= after else Drawn(1, 1)

    with pytest.raises(SystemExit, match="battery"):
        camera_power(1, 3, lambda _: "yes", battery.device, drawn=drawn, wait=battery.wait)
    assert battery.ledger.opened == battery.ledger.released == (1 if after else 0)


@pytest.mark.parametrize("what", ["lid", "taken"])
def test_a_camera_that_is_lost_ends_the_measurement(
    what: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    battery = Battery({30: 1.0, 15: 1.0})

    def device(pace: int) -> FakeDevice:
        made = battery.device(pace)
        made.scene.frames, made.scene.then = 1, what
        return made

    def wait(seconds: float) -> None:
        battery.wait(seconds)
        time.sleep(0.01 if battery.on else 0.0)

    assert camera_power(1, 1, lambda _: "yes", device, drawn=battery.drawn, wait=wait) == 1
    assert f"The camera was lost: {what}" in capsys.readouterr().out
    assert battery.ledger.opened == battery.ledger.released == 1


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS")
def test_the_battery_of_this_mac_is_asked_by_its_right_name() -> None:
    told = drawn_so_far()
    assert told is None or (told.milliwatts > 0 and told.seconds > 0)
