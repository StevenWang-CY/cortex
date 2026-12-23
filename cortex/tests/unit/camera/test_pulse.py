"""The rate of a pulse, from hearts, rooms and machines that are made up."""

from __future__ import annotations

import numpy as np
import pytest

from cortex.services.camera.answers import Nothing, Value
from cortex.services.camera.rates import Rates
from cortex.services.camera.reading import rate_of_pulse
from cortex.tests.unit.camera.signals import beats, face, noise, skin, times, trace, wall

MINUTE = times(60)
WANDER = noise((len(MINUTE),), seed=5)
"""How a head moves that keeps to no rate."""


def read(wave: np.ndarray | float = 0.0, **more: object) -> Value | Nothing:
    return rate_of_pulse(trace(MINUTE, skin(MINUTE, wave, **more)))  # type: ignore[arg-type]


@pytest.mark.parametrize("rate", [45, 52, 60, 72, 88, 104, 120, 140, 160])
def test_a_heart_is_read_from_45_to_160(rate: int) -> None:
    for seed in range(4):
        said = read(beats(MINUTE, rate, seed=seed, drift=4.0), seed=seed)
        assert isinstance(said, Value), (rate, seed)
        assert said.value == pytest.approx(rate, abs=2.0)
        assert said.sure >= 0.8


def test_a_weak_pulse_is_read_rightly_or_not_at_all() -> None:
    """On dark skin the green swings by less than a thousandth."""

    rates = [(rate, seed) for rate in (50, 60, 72, 90, 110) for seed in range(6)]
    said = [
        (rate, read(beats(MINUTE, rate, seed=seed, drift=4.0), swing=0.0006, seed=seed))
        for rate, seed in rates
    ]
    read_ones = [(rate, value.value) for rate, value in said if isinstance(value, Value)]
    assert len(read_ones) >= len(rates) / 2
    assert all(abs(value - rate) < 5 for rate, value in read_ones)


@pytest.mark.parametrize("fall", [0.0, 0.5, 1.0])
def test_noise_without_a_pulse_gives_nothing(fall: float) -> None:
    said = [read(fall=fall, seed=seed) for seed in range(30)]
    assert not [value for value in said if isinstance(value, Value)]


def test_noise_that_falls_steeply_is_seldom_taken_for_a_slow_heart() -> None:
    said = [read(fall=2.0, seed=seed) for seed in range(40)]
    assert sum(isinstance(value, Value) for value in said) <= 2


@pytest.mark.parametrize("rate", [50, 75, 125, 150])
def test_the_tone_of_a_machine_gives_nothing(rate: int) -> None:
    """A coder, a lamp or a sensor is as regular as no heart."""

    for seed in range(3):
        tone = np.sin(2 * np.pi * rate / 60 * MINUTE + seed)
        assert read(tone, seed=seed) == Nothing("not sure")


@pytest.mark.parametrize("rate", [50, 75, 125, 150])
def test_what_beats_on_the_wall_as_well_is_no_heart(rate: int) -> None:
    """Also if it is faint, and as uneven as a heart."""

    for seed in range(3):
        beat = beats(MINUTE, rate, seed=seed, drift=4.0)
        cells = skin(MINUTE, beat, swing=0.0015, seed=seed)
        assert isinstance(rate_of_pulse(trace(MINUTE, cells)), Value)
        both = trace(MINUTE, cells, beside=wall(MINUTE, beat, swing=0.0015, seed=seed))
        assert rate_of_pulse(both) == Nothing("not sure")


def test_another_rhythm_on_the_wall_does_no_harm() -> None:
    """A fan, a fish tank, a film on the other display."""

    cells = skin(MINUTE, beats(MINUTE, 66, seed=1, drift=4.0), seed=1)
    fan = wall(MINUTE, beats(MINUTE, 90, seed=2), swing=0.01, seed=1)
    said = rate_of_pulse(trace(MINUTE, cells, beside=fan))
    assert isinstance(said, Value) and said.value == pytest.approx(66, abs=2)


@pytest.mark.parametrize("light", ["a screen that changes", "a cloud", "a lamp switched on"])
def test_light_that_changes_is_no_pulse_and_hides_none(light: str) -> None:
    room = {
        "a screen that changes": 1 + 0.04 * np.sign(np.sin(2 * np.pi * MINUTE / 13)),
        "a cloud": 1 + 0.2 * np.sin(2 * np.pi * MINUTE / 40),
        "a lamp switched on": np.where(MINUTE < 31.0, 0.7, 1.0),
    }[light]
    assert isinstance(read(light=room, seed=1), Nothing)
    said = read(beats(MINUTE, 72, seed=1, drift=4.0), light=room, seed=1)
    assert isinstance(said, Value)
    assert said.value == pytest.approx(72, abs=2.5)


def test_a_head_that_nods_in_time_is_not_a_heart() -> None:
    """The colours follow the nod, and only the points of the face can tell."""

    seen = MINUTE[::2]
    nodding = beats(MINUTE, 80, seed=3, drift=4.0)
    cells = skin(MINUTE, nodding, seed=3)
    still = rate_of_pulse(trace(MINUTE, cells, face(seen)))
    assert isinstance(still, Value)
    nods = rate_of_pulse(trace(MINUTE, cells, face(seen, nod=8 * nodding[::2])))
    assert nods == Nothing("you moved")
    # However little it nods, it is in time.
    gently = rate_of_pulse(trace(MINUTE, cells, face(seen, nod=1.0 * nodding[::2])))
    assert gently == Nothing("not sure")


def test_of_a_head_that_moves_more_is_asked() -> None:
    """The same colours, with the same doubt, count for one that is still and not for one
    that moves about."""

    seen = MINUTE[::2]
    doubtful = []
    for seed in range(40):
        cells = skin(MINUTE, beats(MINUTE, 66, seed=seed, drift=4.0), swing=0.0006, seed=seed)
        said = rate_of_pulse(trace(MINUTE, cells, face(seen)))
        if isinstance(said, Value) and said.sure < 0.9:
            doubtful.append(rate_of_pulse(trace(MINUTE, cells, face(seen, nod=6 * WANDER[::2]))))
    assert doubtful and set(doubtful) == {Nothing("you moved")}
    clear = skin(MINUTE, beats(MINUTE, 66, seed=5, drift=4.0), seed=5)
    assert isinstance(rate_of_pulse(trace(MINUTE, clear, face(seen, nod=6 * WANDER[::2]))), Value)


@pytest.mark.parametrize("breath", [8.5, 9.2, 10.0, 10.8, 11.7])
@pytest.mark.parametrize("swing", [6.0, 12.0, 18.0])
def test_a_heart_that_swings_with_slow_breaths_is_read_at_its_mean(
    swing: float, breath: float
) -> None:
    """Without that the upper turning point is taken for the rate, and it seems sure."""

    right = wrong = 0
    for seed in range(8):
        rate = 60.0 + 4 * seed
        cells = skin(MINUTE, beats(MINUTE, rate, seed=seed, swing=swing, breath=breath), seed=seed)
        said = rate_of_pulse(trace(MINUTE, cells), breathing_slowly=True)
        if isinstance(said, Value):
            right += abs(said.value - rate) < 5
            wrong += abs(said.value - rate) >= 5
    assert right >= 6 and wrong == 0


def test_a_heart_that_does_not_swing_is_not_changed_by_that() -> None:
    for seed, rate in enumerate((48, 60, 75, 96, 120)):
        cells = skin(MINUTE, beats(MINUTE, rate, seed=seed, drift=4.0), seed=seed)
        slowly = rate_of_pulse(trace(MINUTE, cells), breathing_slowly=True)
        assert slowly == rate_of_pulse(trace(MINUTE, cells))
        assert isinstance(slowly, Value)


def before_and_after(t: np.ndarray, cells: np.ndarray) -> tuple[Value | Nothing, Value | Nothing]:
    """Somebody breathes along, and every ten seconds the last minute is read."""

    rates = Rates()
    for end in np.arange(40.0, t[-1], 10.0):
        here = (t > end - 60) & (t <= end)
        said = rate_of_pulse(trace(t[here], cells[here]), breathing_slowly=True)
        rates.add(max(0.0, end - 60), end, said)
    return rates.before_and_after()


def test_five_minutes_of_noise_say_nothing_about_a_pulse() -> None:
    """A sure reading comes now and then, and two of those may agree."""

    t = times(300)
    for seed in range(12):
        neither = Nothing("not sure"), Nothing("not sure")
        assert before_and_after(t, skin(t, seed=seed)) == neither, seed


def test_five_minutes_of_slow_breathing_tell_how_the_pulse_has_changed() -> None:
    """It falls by eight, and swings by fifteen to each side with every breath."""

    t = times(300)
    now = 76 - 8 * t / 300 + 15 * np.sin(2 * np.pi * t / 10)
    turn = 2 * np.pi * np.cumsum(now / 60) / 15
    wave = 0.85 * np.sin(turn) + 0.3 * np.sin(2 * turn + 0.8)
    for seed in range(4):
        before, after = before_and_after(t, skin(t, wave, seed=seed))
        assert isinstance(before, Value) and isinstance(after, Value)
        assert before.value == pytest.approx(75.5, abs=2.5)
        assert after.value == pytest.approx(69, abs=2.5)


def test_less_than_forty_seconds_say_nothing() -> None:
    t = times(38)
    strong = skin(t, beats(t, 70, drift=4.0), swing=0.01)
    assert rate_of_pulse(trace(t, strong)) == Nothing("too short")


def test_it_says_that_it_was_too_dark_only_of_the_picture_and_not_of_the_skin() -> None:
    cells = skin(MINUTE, seed=2)
    assert rate_of_pulse(trace(MINUTE, cells, light=20.0)) == Nothing("too dark")
    assert rate_of_pulse(trace(MINUTE, cells * 0.3, light=110.0)) == Nothing("not sure")


@pytest.mark.parametrize("pace", [15.0, 24.0, 30.0])
def test_the_pace_of_the_camera_does_not_matter(pace: float) -> None:
    t = times(60, pace)
    said = rate_of_pulse(trace(t, skin(t, beats(t, 77, seed=2, drift=4.0), seed=2)))
    assert isinstance(said, Value)
    assert said.value == pytest.approx(77, abs=2.0)


def test_frames_that_are_missing_or_shaken_in_time_do_no_harm() -> None:
    t = times(60, 30.0)
    wave = beats(t, 64, seed=4, drift=4.0)
    cells = skin(t, wave, seed=4)
    rng = np.random.default_rng(4)
    there = rng.random(len(t)) > 0.15
    there[600:618] = False  # more than half a second at once
    said = rate_of_pulse(trace(t[there], cells[there]))
    assert isinstance(said, Value)
    assert said.value == pytest.approx(64, abs=2.0)
