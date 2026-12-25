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


@pytest.mark.parametrize(("into", "out"), [(4.0, 6.0), (2.0, 2.5)])
def test_until_one_breath_has_been_seen_there_is_no_line(into: float, out: float) -> None:
    told = follow(lambda t: up(0.3 * breath(t, into, out)), 30)
    at, _ = heights(told)
    assert into + out <= at[0] < into + out + 2.5
    assert len([p for p, _ in told if p.at < at[0]]) > 0.9 * at[0] * 15  # but points that say so


def test_a_first_breath_that_began_in_the_middle_does_not_make_the_others_large() -> None:
    told = follow(lambda t: up(0.3 * breath(t + 3.0)), 40)
    at, height = heights(told)
    assert height == pytest.approx([breath(t + 3.0) for t in at], abs=0.35)


@pytest.mark.parametrize(("moved", "rows", "long"), [(6.0, 1.0, 0.0), (12.0, 1.0, 0.0), (6.0, 4.0, 1.0)])
def test_somebody_who_sits_back_during_the_first_breaths_has_not_breathed_deeply(
    moved: float, rows: float, long: float
) -> None:
    """At once, or for a whole second. Nobody knows yet how far this chest goes, but none goes
    so far."""

    def chest(t: float) -> float:
        return 0.25 * breath(t) + rows * (min(1.0, max(0.0, (t - moved) / long)) if long else t >= moved)

    told = follow(lambda t: up(chest(t)), 50)
    at, height = heights(told, begin=moved + long)
    assert len(at) > 20 * PACE
    assert height == pytest.approx([breath(t) for t in at], abs=0.4)


@pytest.mark.parametrize("what", [
    "a wall", "a sinking chair", "a cloud", "a lamp", "a swaying body", "a lamp that trembles",
])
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
        # 120 times a second, before a camera that is a thousandth off its fifteen pictures and
        # reads its rows one after the other: a dark band wanders down seven times a minute.
        "a lamp that trembles": lambda t: (60 + 0.4 * still) * (
            1 + 0.08 * np.cos(2 * np.pi * (0.12 * t + np.arange(20) / 20))[:, None]
        ),
    }
    told = follow(pictures[what], 60, grain=0.4, seed=int(rng.integers(100)))
    shown, _ = heights(told)
    assert len(shown) <= 0.04 * len(told), what


@pytest.mark.parametrize("rows", [0.45, 1.2])
def test_a_movement_hides_it_and_it_comes_back(rows: float) -> None:
    """Somebody sits up in the middle, by not quite a breath or by a good two."""

    told = follow(lambda t: up(0.25 * breath(t) + (0.0 if t < 40 else rows)), 75)
    during = [p.height for p, _ in told if 40.2 < p.at < 44.5]
    assert during and all(height is None for height in during)
    at, height = heights(told, begin=52)
    assert len(at) > 0.9 * 23 * 15
    assert np.corrcoef(height, [breath(t) for t in at])[0, 1] > 0.95


def test_a_camera_that_has_become_slow_in_the_dark_is_no_trouble() -> None:
    """Some take one picture for as long as three."""

    told = follow(lambda t: up(0.25 * breath(t) + (0.0 if t < 40 else 1.2)), 75, pace=4.0)
    for begin, end in ((20, 40), (55, 75)):
        at, height = heights([(p, w) for p, w in told if begin < p.at < end])
        assert len(at) > 0.9 * (end - begin) * 4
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


def test_who_breathes_quickly_and_deeply_from_the_first_moment_does_not_seem_to_move() -> None:
    told = follow(lambda t: up(0.7 * breath(t, 2.0, 2.5)), 40)
    at, height = heights(told)
    assert at[0] < 7.5 and len(at) > 0.95 * (40 - at[0]) * PACE
    assert np.corrcoef(height, [breath(t, 2.0, 2.5) for t in at])[0, 1] > 0.95


def test_breaths_that_are_half_as_deep_are_drawn_half_as_high_until_they_are_the_usual_ones() -> None:
    """Whoever breathes less deeply for a while does not hold their breath."""

    told = follow(lambda t: up((0.3 if t < 40 else 0.15) * (breath(t) + 1)), 90)
    at, height = heights(told, begin=45)
    assert len(at) > 0.98 * 45 * PACE
    assert np.ptp(height[at < 58]) == pytest.approx(1.0, abs=0.35)
    assert np.ptp(height[at > 75]) == pytest.approx(2.0, abs=0.35)


def test_a_deeper_breath_goes_further_up() -> None:
    told = follow(lambda t: up((0.3 if t < 40 else 0.5) * breath(t)), 50)
    _, before = heights([(p, w) for p, w in told if 20 < p.at < 40])
    _, after = heights([(p, w) for p, w in told if 40 < p.at < 50])
    assert before.max() < 1.25 < after.max() <= 1.5


# -- a breath that is held, a sigh, and somebody who sits up -------------------------


def sway(pixels: float, *, seconds: float = 200.0, seed: int = 0) -> Callable[[float], float]:
    """A body that is never quite still: a random way with a memory of two seconds. In rows."""

    rng = np.random.default_rng(seed)
    way, keeps = np.zeros(int(seconds * PACE)), np.exp(-1 / PACE / 2)
    for k, push in enumerate(rng.normal(0, np.sqrt(1 - keeps**2), len(way) - 1)):
        way[k + 1] = keeps * way[k] + push
    soft = np.convolve(way, np.hanning(9) / np.hanning(9).sum(), "same") * pixels / 8
    return lambda t: float(np.interp(t * PACE, np.arange(len(soft)), soft))


def ways(height: np.ndarray) -> int:
    """How often it goes from above the middle to below it, or back."""

    side = np.sign(height[np.abs(height) > 0.3])
    return int(np.count_nonzero(np.diff(side)))


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize(("begin", "long"), [(64.0, 30.0), (64.0, 20.0), (70.0, 30.0)])
def test_somebody_who_holds_their_breath_does_not_seem_to_breathe(
    begin: float, long: float, seed: int
) -> None:
    """At the top or at the bottom. The body sways by a third of a pixel meanwhile."""

    body = sway(0.3, seed=seed)

    def chest(t: float) -> float:
        return breath(t if t < begin else begin if t < begin + long else t - long)

    told = follow(lambda t: up(0.25 * chest(t) + body(t)), begin + long + 25)
    at, height = heights(told, begin=begin)
    held = (at > begin + 1) & (at < begin + long)
    # For some seconds the line stays where the chest is. Then nothing is said.
    assert abs(height[held] - chest(begin)).max(initial=0.0) < 0.8
    assert ways(height[held]) == 0
    assert at[held].max(initial=0.0) < begin + 9
    # When it goes on, the line is there again before the breath is over, and right.
    after = at > begin + long
    assert at[after][0] < begin + long + 6 and after.sum() > 0.75 * 25 * 15
    assert np.corrcoef(height[after], [chest(t) for t in at[after]])[0, 1] > 0.95


@pytest.mark.parametrize("deep", [2.0, 3.0])
def test_a_sigh_does_not_make_the_breaths_after_it_small(deep: float) -> None:
    def chest(t: float) -> float:
        return breath(t) if not 40 <= t < 50 else (breath(t) + 1) * deep - 1

    told = follow(lambda t: up(0.2 * chest(t)), 75)
    at, height = heights(told, begin=51)
    assert len(at) > 0.95 * 24 * 15
    assert abs(height - [chest(t) for t in at]).max() < 0.45


def test_somebody_who_leans_forward_slowly_is_followed_again_after_a_breath() -> None:
    told = follow(lambda t: up(0.25 * breath(t) + 2.0 * min(1.0, max(0.0, (t - 40) / 4))), 80)
    assert not heights([(p, w) for p, w in told if 47 < p.at < 50])[0].size
    at, height = heights(told, begin=56)
    assert len(at) > 0.95 * 24 * 15
    assert np.corrcoef(height, [breath(t) for t in at])[0, 1] > 0.97


def test_who_sinks_down_in_the_chair_is_followed_all_the_time() -> None:
    told = follow(lambda t: up(0.25 * breath(t) - 0.006 * t), 90)
    at, height = heights(told, begin=20)
    assert len(at) > 0.98 * 70 * 15
    assert np.corrcoef(height, [breath(t) for t in at])[0, 1] > 0.97


def test_breaths_that_become_much_smaller_are_learned_anew() -> None:
    """It takes as long as nobody holds their breath."""

    told = follow(lambda t: up((0.7 if t < 40 else 0.1) * breath(t)), 130, grain=0.2)
    assert not heights([(p, w) for p, w in told if 55 < p.at < 75])[0].size
    at, height = heights(told, begin=105)
    assert len(at) > 0.9 * 25 * 15
    assert np.corrcoef(height, [breath(t) for t in at])[0, 1] > 0.95


@pytest.mark.parametrize("grain", [3.0, 12.0])
def test_the_grain_of_a_dark_room_does_not_breathe(grain: float) -> None:
    for seed in range(3):
        shown, _ = heights(follow(lambda t: up(0.0), 60, grain=grain, seed=seed))
        assert len(shown) <= 0.04 * 60 * 15


def test_the_line_never_jumps_while_somebody_breathes() -> None:
    """What a new breath says about the top and the bottom moves it a little at a time."""

    body = sway(0.3, seed=1)
    size = np.interp(np.arange(200), np.arange(0, 200, 10), 0.25 + 0.05 * np.sin(np.arange(20)))
    told = follow(lambda t: up(size[int(t)] * breath(t) + body(t)), 90)
    at, height = heights(told, begin=15)
    together = np.diff(at) < 0.1
    assert abs(np.diff(height)[together]).max() < 0.25
