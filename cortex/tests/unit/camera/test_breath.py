"""The line of somebody's own breath: true, in time, and not there when it cannot be."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pytest

from cortex.services.camera.answers import Point
from cortex.services.camera.breath import Breath
from cortex.tests.unit.camera.double import PACE
from cortex.tests.unit.camera.test_chest import up


def breath(t: float, into: float = 4.0, out: float = 6.0) -> float:
    """What the breathing screen asks for: from -1 to 1 in four seconds, and back in six."""

    at = t % (into + out)
    if at < into:
        return -float(np.cos(np.pi * at / into))
    return float(np.cos(np.pi * (at - into) / out))


def follow(
    picture: Callable[[float], np.ndarray | None],
    seconds: float,
    *,
    pace: float = PACE,
    grain: float = 0.5,
    seed: int = 0,
) -> list[tuple[Point, float]]:
    """Each point, and when the batch came in which it was told."""

    rng = np.random.default_rng(seed)
    line, told, batch = Breath(), [], max(1, round(pace / 5))
    for k in range(int(seconds * pace)):
        t = k / pace
        seen = picture(t)
        if seen is not None:
            seen = (seen + rng.normal(0, grain, seen.shape)).astype(np.float32)
        line.add(500.0 + t, seen)
        if k % batch == batch - 1:
            told += [(point, t) for point in line.points()]
    return [(Point(point.at - 500.0, point.height), when) for point, when in told]


def heights(told: list[tuple[Point, float]], begin: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    shown = [(p.at, p.height) for p, _ in told if p.height is not None and p.at >= begin]
    return np.array([at for at, _ in shown]), np.array([height for _, height in shown])


@pytest.mark.parametrize("pixels", [6.0, 2.0, 0.8])
def test_it_goes_up_and_down_with_the_chest(pixels: float) -> None:
    told = follow(lambda t: up(pixels / 8 * breath(t)), 60)
    at, height = heights(told, begin=20)
    assert len(at) > 0.95 * 40 * 15  # it is there nearly all the time
    true = np.array([breath(t) for t in at])
    assert np.corrcoef(height, true)[0, 1] > 0.98
    # The top and the bottom of a breath are about 1 and -1, whatever its size in pixels.
    assert np.percentile(height, 97) == pytest.approx(1.0, abs=0.25)
    assert np.percentile(height, 3) == pytest.approx(-1.0, abs=0.25)


def test_it_is_not_later_than_a_third_of_a_second() -> None:
    told = follow(lambda t: up(0.3 * breath(t)), 60)
    at, height = heights(told, begin=20)
    lags = np.arange(-0.6, 0.61, 0.02)
    alike = [np.corrcoef(height, [breath(t - lag) for t in at])[0, 1] for lag in lags]
    assert abs(lags[int(np.argmax(alike))]) <= 0.2
    # And whoever draws it has the newest point soon after that moment.
    newest = [max(p.at for p, when in told if when == w) for w in {when for _, when in told}]
    waits = [w - new for w, new in zip({when for _, when in told}, newest, strict=True)]
    assert max(waits) <= 1 / 3 - 1 / 5
    assert max(when - p.at for p, when in told) <= 1 / 3


@pytest.mark.parametrize("pace", [15.0, 24.0, 30.0])
def test_there_are_fifteen_points_a_second_or_as_many_as_there_are_pictures(pace: float) -> None:
    told = follow(lambda t: up(0.3 * breath(t)), 20, pace=pace)
    gaps = np.diff([p.at for p, _ in told])
    assert (gaps > 0).all()
    assert len(told) == pytest.approx(20 * min(15.0, pace), rel=0.35)


def test_the_first_points_say_that_nothing_can_be_seen_yet() -> None:
    told = follow(lambda t: up(0.3 * breath(t)), 12)
    assert all(p.height is None for p, _ in told if p.at < 4.8)
    assert any(p.height is not None for p, _ in told if p.at < 8)


@pytest.mark.parametrize("what", ["a wall", "a sinking chair", "a cloud", "a lamp", "a swaying body"])
def test_what_is_no_breath_gives_no_line(what: str) -> None:
    rng = np.random.default_rng(3)
    still = up(0.0).astype(float)
    aside = np.roll(still, 1, axis=1)
    pictures: dict[str, Callable[[float], np.ndarray]] = {
        "a wall": lambda t: still,
        "a sinking chair": lambda t: up(-0.01 * t),
        "a cloud": lambda t: still * (1 + 0.15 * np.sin(2 * np.pi * t / 9)),
        "a lamp": lambda t: still * (0.6 if t < 25 else 1.0) + (0 if t < 25 else 10),
        "a swaying body": lambda t: still + 0.2 * np.sin(2 * np.pi * t / 8) * (aside - still),
    }
    told = follow(pictures[what], 60, grain=0.4, seed=int(rng.integers(100)))
    shown, _ = heights(told)
    assert len(shown) <= 0.04 * len(told), what


def test_a_movement_hides_it_and_it_comes_back() -> None:
    """Somebody sits up in the middle, by a good two breaths."""

    told = follow(lambda t: up(0.25 * breath(t) + (0.0 if t < 40 else 1.2)), 75)
    during = [p.height for p, _ in told if 40.2 < p.at < 44.5]
    assert during and all(height is None for height in during)
    at, height = heights(told, begin=52)
    assert len(at) > 0.9 * 23 * 15
    assert np.corrcoef(height, [breath(t) for t in at])[0, 1] > 0.95


def test_without_a_picture_there_is_a_point_that_says_so() -> None:
    told = follow(lambda t: None if 30 <= t < 33 else up(0.3 * breath(t)), 60)
    missing = [p.height for p, _ in told if 30.1 < p.at < 37.5]
    assert len(missing) > 90 and all(height is None for height in missing)
    assert heights(told, begin=45)[0].size > 100


def test_a_hole_in_the_pictures_or_a_clock_that_is_set_begins_it_anew() -> None:
    line = Breath()
    for k in range(300):
        line.add(100 + k / PACE, up(0.3 * breath(k / PACE)))
    assert any(p.height is not None for p in line.points())
    for begin in (150.0, 20.0):
        for k in range(60):
            line.add(begin + k / PACE, up(0.3 * breath(k / PACE)))
        points = line.points()
        assert points and all(p.height is None for p in points)
        assert min(p.at for p in points) >= begin


def test_another_part_of_the_picture_begins_it_anew() -> None:
    line = Breath()
    for k in range(300):
        line.add(k / PACE, up(0.3 * breath(k / PACE)))
    line.points()
    for k in range(300, 330):
        line.add(k / PACE, up(0.3 * breath(k / PACE))[2:])
    assert all(p.height is None for p in line.points())


def test_a_deeper_breath_goes_further_up() -> None:
    told = follow(lambda t: up((0.3 if t < 40 else 0.5) * breath(t)), 50)
    _, before = heights([(p, w) for p, w in told if 20 < p.at < 40])
    _, after = heights([(p, w) for p, w in told if 40 < p.at < 50])
    assert before.max() < 1.25 < after.max() <= 1.5
