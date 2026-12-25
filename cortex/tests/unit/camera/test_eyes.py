"""Which way a face is turned and what its lids do, told from its points.

A face here is 76 points in space, in distances between the eyes. It is turned, nods, comes nearer and
closes its lids, and is seen as Vision would see it, with the trembling that Vision has.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
import pytest

from cortex.services.camera import Lids, Outline
from cortex.services.camera.eyes import NOSE, Face, gap, way
from cortex.services.camera.skin import NOSE_TIP

OPEN = 0.14
CLOSING, LOOKING_DOWN = 0.85, 0.6
"""What the upper lid does of the way when an eye closes, and when it looks down."""
At = Callable[[float], np.ndarray | None]


def face(
    open: float = OPEN, *, eye: float = OPEN, upper: float = CLOSING,
    yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0,
    apart: float = 60.0, at: tuple[float, float] = (320.0, 220.0),
) -> np.ndarray:
    """The 76 points in pixels. The lids are ``open`` of an eye that opens as far as ``eye``. Angles in
    degrees: to the right, down, clockwise."""

    p = np.zeros((76, 3))
    for first, middle, inward in ((0, -0.5, 1.0), (7, 0.5, -1.0)):
        p[first + 0, :2] = middle - inward * 0.22, 0.0  # the outer corner
        p[first + 1, :2] = middle + inward * 0.22, 0.0
        for low, high, x in ((2, 4, -0.07), (3, 5, 0.07)):
            p[first + low, :2] = middle + inward * x, 0.4 * eye - (1 - upper) * (eye - open)
            p[first + high, :2] = middle + inward * x, upper * (eye - open) - 0.6 * eye
        p[first + 6, :2] = middle, 0.0
    p[14:26, 1] = -0.4
    p[NOSE_TIP] = 0.0, 0.6, NOSE
    a, b, c = np.radians([yaw, pitch, roll])
    p = p @ np.array([[np.cos(a), 0, 0], [0, 1, 0], [np.sin(a), 0, np.cos(a)]])
    y = p[:, 1] * np.cos(b) + p[:, 2] * np.sin(b)
    q = np.stack([p[:, 0], y], 1) @ np.array([[np.cos(c), np.sin(c)], [-np.sin(c), np.cos(c)]])
    return np.asarray(q * apart + np.array(at))


def told(
    moments: At, seconds: float, pace: float = 6.0, open: float | None = OPEN, trembles: float = 0.12
) -> list[Lids | None]:
    """Every word about somebody whose face at each moment is what ``moments`` says. ``None``: no
    face was found."""

    rng, seen = np.random.default_rng(1), Face(lambda _: None, open)
    words, since = [], 0.0
    for k in range(int(seconds * pace)):
        at = k / pace
        if at - since >= 5:
            words.append(seen.take()[1])
            since = at
        if (now := moments(at)) is not None:
            seen.add(at, now + rng.normal(0, trembles, (76, 2)))
    return [*words, seen.take()[1]]


def said(words: Sequence[Lids | None]) -> list[Lids]:
    return [word for word in words if word is not None]


def closed(words: Sequence[Lids | None]) -> float:
    """For what share of the time that could be told."""

    there = said(words)
    return sum(word.closed for word in there) / sum(word.seconds for word in there)


# -- which way -------------------------------------------------------------------------


def test_straight_ahead_is_in_the_middle() -> None:
    assert way(face()) == pytest.approx((0.0, 0.6), abs=0.02)
    assert way(face(yaw=20))[0] > 0.2 and way(face(yaw=-20))[0] < -0.2 and way(face(pitch=20))[1] > 0.75


@pytest.mark.parametrize("how", [{"apart": 35.0}, {"apart": 160.0}, {"roll": 20.0}, {"roll": -20.0}])
def test_it_is_the_same_near_and_far_and_with_the_head_at_a_slant(how: dict[str, float]) -> None:
    assert way(face(yaw=12, pitch=6, **how)) == pytest.approx(way(face(yaw=12, pitch=6)), abs=1e-6)


def test_a_moment_does_not_change_the_usual_way_and_every_face_is_shown() -> None:
    shown: list[Outline] = []
    kept = Face(shown.append)
    for k in range(30):
        kept.add(k / 6, face(yaw=40.0 if k in (4, 5, 6) else 0.0))
    assert kept.take()[0] == pytest.approx(way(face()), abs=1e-6)
    assert kept.take() == (None, None)  # and it begins anew
    assert len(shown) == 30 and all(len(points) == 76 for points in shown)
    assert shown[0][NOSE_TIP] == tuple(np.rint(face()[NOSE_TIP]).astype(int))


def test_no_face_can_break_it() -> None:
    assert way(np.zeros((76, 2))) == (0.0, 0.0)


# -- the lids --------------------------------------------------------------------------


@pytest.mark.parametrize("how", [
    {"apart": 35.0}, {"apart": 160.0}, {"roll": 25.0}, {"yaw": 25.0}, {"yaw": -25.0, "roll": -10.0},
])
def test_a_gap_is_the_same_near_and_far_at_a_slant_and_turned_a_little(how: dict[str, float]) -> None:
    assert gap(face(**how)) == pytest.approx(OPEN, abs=0.002)


def blinking(every: float, long: float, eye: float = OPEN) -> At:
    """Lids that are down for ``long`` seconds, once in ``every`` seconds."""

    return lambda at: face(eye * (0.1 if at % every < long else 1.0), eye=eye)


@pytest.mark.parametrize("pace", [6.0, 15.0])
def test_the_share_is_right_with_few_pictures_and_with_many(pace: float) -> None:
    words = told(blinking(4.03, 0.2), 300, pace)
    assert sum(word.seconds for word in said(words)) == pytest.approx(300, abs=0.5)
    assert closed(words) == pytest.approx(0.2 / 4.03, abs=0.01)


def test_eyes_that_stay_closed_are_counted_from_word_to_word() -> None:
    words = said(told(lambda at: face(0.02 if 58 <= at < 61.5 else OPEN), 120))
    assert sum(word.closed for word in words) == pytest.approx(3.5, abs=0.35)
    assert sum(word.closed > 0 for word in words) == 2


def test_whoever_looks_down_has_not_closed_their_eyes() -> None:
    """The head goes down by 25 degrees and the lids with it, for ten seconds, as at a keyboard."""

    def moment(at: float) -> np.ndarray:
        return face(0.06, upper=LOOKING_DOWN, pitch=25.0) if 40 <= at < 50 else face()

    words = told(moment, 120)
    assert sum(word.closed for word in said(words)) < 0.2 and None in words


def test_lids_that_are_only_lowered_are_not_closed() -> None:
    """The head stays as it is, and the eyes look at the keyboard for two seconds, again and again."""

    def moment(at: float) -> np.ndarray:
        return face(0.38 * OPEN, upper=LOOKING_DOWN) if 4 < at % 10 < 6.5 else face()

    assert closed(told(moment, 120)) < 0.02


def test_whoever_sits_another_way_from_now_on_is_told_again_soon() -> None:
    """After a minute the head is 25 degrees lower for good, and there the lids are less far apart."""

    def moment(at: float) -> np.ndarray:
        lids = 0.1 if at % 4 < 0.19 else 1.0
        return face(OPEN * lids) if at < 60 else face(0.1 * lids, eye=0.1, pitch=25.0)

    words = told(moment, 240, pace=15)
    assert words.count(None) <= 5
    assert closed(words[18:]) == pytest.approx(0.05, abs=0.01)


def test_a_nod_changes_nothing() -> None:
    assert closed(told(lambda at: face(pitch=8.0 * np.sin(2 * np.pi * at / 1.5)), 120)) == 0


def test_the_own_eye_is_learned_within_seconds_and_a_narrow_one_blinks_like_others() -> None:
    words = told(blinking(4.03, 0.2, eye=0.07), 300, pace=15, open=None)
    assert words[:3] == [None, None, None] and words[3] is not None
    assert closed(words) == pytest.approx(0.2 / 4.03, abs=0.005)


def test_what_was_learned_the_last_time_holds_from_the_first_word() -> None:
    kept = Face(lambda _: None)
    for k in range(300):
        kept.add(k / 6, face())
        if k % 30 == 29:
            kept.take()
    assert kept.open == pytest.approx(OPEN, abs=0.005)
    assert told(lambda at: face(), 20, open=kept.open)[0] is not None


def test_eyes_that_stay_closed_do_not_become_open() -> None:
    words = said(told(lambda at: face(OPEN if at < 120 else 0.02), 900))
    assert closed(words[-60:]) > 0.99


def test_lids_that_are_down_most_of_the_time_are_told_as_that() -> None:
    """Without knowing them from before: two seconds in three they are closed."""

    words = told(lambda at: face(OPEN if at % 15 < 5 else 0.02), 600, open=None)
    assert closed(words) == pytest.approx(2 / 3, abs=0.03)


def test_nothing_is_said_without_a_face_or_of_one_that_is_turned_away_or_far_off() -> None:
    def moment(at: float) -> np.ndarray | None:
        return None if at < 20 else face(yaw=50) if at < 40 else face(apart=25) if at < 60 else face()

    words = told(moment, 80)
    assert words[:3] == [None, None, None] and words[5:7] == [None, None]
    assert words[9:11] == [None, None] and words[-1] is not None
