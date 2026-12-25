"""How often somebody breathes, from a coarse grey picture that goes up and down."""

from __future__ import annotations

import numpy as np
import pytest

from cortex.services.camera import chest
from cortex.services.camera.answers import Nothing, Value
from cortex.services.camera.chest import Chest
from cortex.services.camera.reading import rate_of_breathing
from cortex.tests.unit.camera.signals import skin, times, trace

CLOTH = np.random.default_rng(0).uniform(40, 200, (40, 40))


def up(rows: float) -> np.ndarray:
    """A shirt, twenty rows of it, gone up by so many."""

    at = 10 + np.arange(20) + rows
    low = at.astype(int)
    part = (at - low)[:, None]
    smooth = (CLOTH + np.roll(CLOTH, 1, 0) + np.roll(CLOTH, -1, 0)) / 3
    return np.asarray(smooth[low] * (1 - part) + smooth[low + 1] * part, np.float32)


def rises(height: np.ndarray, t: np.ndarray, grain: float = 0.3, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    watched = Chest()
    for at, h in zip(t, height, strict=True):
        watched.add(float(at), (up(h) + rng.normal(0, grain, (20, 40))).astype(np.float32))
    return np.array(watched.rises)


def test_up_in_the_picture_is_up() -> None:
    assert chest.rise(up(0.0).astype(float), up(0.2).astype(float)) == pytest.approx(0.2, abs=0.03)
    assert chest.rise(up(0.0).astype(float), up(-0.2).astype(float)) == pytest.approx(-0.2, abs=0.03)


@pytest.mark.parametrize("rate", [10, 12, 15, 18, 22, 28])
def test_breathing_is_read_from_10_to_28_a_minute(rate: int) -> None:
    t = times(60, 15.0)
    found = rises(0.15 * np.sin(2 * np.pi * rate / 60 * t), t)
    said = rate_of_breathing(trace(t, skin(t), rises=found))
    assert isinstance(said, Value)
    assert said.value == pytest.approx(rate, abs=0.7)


@pytest.mark.parametrize("rate", [4.0, 5.0, 6.0, 7.0])
@pytest.mark.parametrize("into", [0.4, 0.5])
def test_somebody_who_breathes_very_slowly_is_not_told_the_double(rate: float, into: float) -> None:
    """Their chest does not move like a sine, and its overtones look like a quicker breath."""

    t = times(60)
    at = (t * rate / 60) % 1
    way = np.where(at < into, -np.cos(np.pi * at / into), np.cos(np.pi * (at - into) / (1 - into)))
    said = rate_of_breathing(trace(t, skin(t), rises=rises(0.2 * way, t)))
    assert said == Nothing("not sure")


def test_who_only_fidgets_or_holds_still_does_not_breathe_at_any_rate() -> None:
    t = times(60, 15.0)
    rng = np.random.default_rng(1)
    fidgets = np.cumsum(rng.normal(0, 0.02, len(t)))
    for height in (fidgets - fidgets.mean(), np.zeros(len(t))):
        said = [
            rate_of_breathing(trace(t, skin(t), rises=rises(height, t, seed=seed)))
            for seed in range(3)
        ]
        assert said == [Nothing("not sure")] * 3


def test_the_reasons_for_nothing() -> None:
    t = times(60, 15.0)
    breath = rises(0.15 * np.sin(2 * np.pi * t / 4), t)
    assert rate_of_breathing(trace(t, skin(t), rises=None)) == Nothing("no shoulders")
    assert rate_of_breathing(trace(t, skin(t), rises=breath[: 40 * 5])) == Nothing("too short")
    assert rate_of_breathing(trace(t, skin(t), rises=0 * breath, light=20.0)) == Nothing("too dark")


@pytest.mark.parametrize("rate", [7.0, 7.6, 8.0, 8.5, 8.8, 31.0, 32.5, 35.0])
def test_just_outside_of_what_can_be_told_nothing_is_said(rate: float) -> None:
    """And not the nearest rate that could be."""

    t = times(60, 15.0)
    for seed in range(3):
        height = 0.15 * np.sin(2 * np.pi * rate / 60 * t + seed)
        said = rate_of_breathing(trace(t, skin(t), rises=rises(height, t, seed=seed)))
        assert said == Nothing("not sure"), seed


def test_moments_that_nobody_has_seen_keep_the_time() -> None:
    watched = Chest()
    for at in (0.0, 0.1, 0.25, 1.05, 1.25, 1.45):
        watched.add(at, up(at))
    # The fifths from 0 to 1.4 that are over. Before the first there is none, and of the third
    # to the fifth there is no picture.
    seen = np.isfinite(watched.rises)
    assert seen.tolist() == [False, True, False, False, False, True, True]
    assert watched.rises[5] > 0.6  # all that it has gone up since
    assert np.array_equal(watched.since(1.0), watched.rises[5:])


def test_what_was_forgotten_leaves_the_time_of_the_rest_as_it_was() -> None:
    kept, forgot = Chest(), Chest()
    for k in range(120):
        for watched in (kept, forgot):
            watched.add(100 + k / 10, up(np.sin(k / 9)))
        if k in (40, 77, 78):
            forgot.forget(100 + k / 10 - 2.05)
    assert len(forgot.rises) == len(kept.rises) - 29
    for since in (106.0, 107.3, 111.5, 130.0):
        assert np.array_equal(forgot.since(since), kept.since(since), equal_nan=True)
    forgot.forget(500.0)
    assert not forgot.rises and not len(forgot.since(0.0))


def test_where_a_chest_has_gone_while_somebody_was_away_is_no_breath() -> None:
    watched = Chest()
    for at in (0.0, 0.25, 2.05, 2.25, 2.45):
        watched.add(at, up(3.0 if at > 1 else 0.0))
    assert np.nanmax(np.abs(watched.rises)) < 0.01


def test_a_short_absence_does_not_spoil_a_minute() -> None:
    t = times(66)
    height = 0.15 * np.sin(2 * np.pi * 14 / 60 * t)
    away = (t > 30) & (t < 33)
    watched = Chest()
    for at, h in zip(t[~away], (height + 2.0 * (t >= 33))[~away], strict=True):
        watched.add(float(at), up(h))
    said = rate_of_breathing(trace(t, skin(t), rises=watched.since(0.0)))
    assert isinstance(said, Value) and said.value == pytest.approx(14, abs=0.7)
    # What was not seen does not count, though the time has gone by.
    short = np.where(np.arange(66 * 5) % 5 == 0, np.nan, 0.1)
    assert rate_of_breathing(trace(t, skin(t), rises=short)) == Nothing("too short")


@pytest.mark.parametrize("height", [0.001, 0.2])
def test_a_chest_that_moves_is_told_from_a_picture_that_trembles(height: float) -> None:
    """At any pace of a breath, and be it by a hundredth of a pixel."""

    t = times(60)
    for rate in (5.0, 9.0, 15.0, 25.0):
        breath = height * np.sin(2 * np.pi * rate / 60 * t)
        assert chest.moves(rises(breath, t, seed=int(rate)))
        assert not chest.moves(rises(0 * breath, t, seed=int(rate)))
