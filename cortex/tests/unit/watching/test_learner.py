"""The arithmetic of learning from somebody's answers, tried on people who were made up.

With each of them it is known whether what was measured says something about their answers. And each
check is tried on the mistake that it is there for: a check that cannot fail is none.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from math import exp, isclose, sqrt

import numpy as np
import pytest

from cortex.services.watching import learner
from cortex.services.watching.learner import CAMERA, EASY, HARD, NUMBERS, USUAL, Case, learn

BEGIN, HOUR = 1_770_000_000_000, 3_600_000
TELLING = {"undivided": -1.2, "stuck": 0.8, "worked": 0.8}
SEEN = {"away": 1.0, "closed": 0.9, "pulse": 0.7}


def somebody(
    seed: int,
    answers: int = 120,
    *,
    by: Mapping[str, float] | None = None,
    moody: float = 0.0,
    holes: float = 0.1,
    turns: int | None = None,
    without: Sequence[str] = (),
) -> list[Case]:
    """Three answers a day. ``by``: how much each number tells, beside chance with a width of one.
    ``turns``: after so many answers everything means the opposite."""

    rng, cases, mood = random.Random(seed), [], 0.0
    wide = sqrt(1 + sum(each**2 for each in (by or {}).values()) + moody**2)
    for i in range(answers):
        hour = 9 + 3 * (i % 3) + 3 * rng.random()
        z = {name: rng.gauss(0, 1) for name in NUMBERS}
        mood = 0.7 * mood + sqrt(1 - 0.49) * rng.gauss(0, 1)
        way = -1 if turns is not None and i >= turns else 1
        told = way * sum(much * z[name] for name, much in (by or {}).items())
        told = (told + moody * mood + rng.gauss(0, 1)) / wide
        numbers: dict[str, float | None] = {
            "undivided": 0.6 + 0.12 * z["undivided"],
            "away": max(0.15 + 0.06 * z["away"], 0.0),
            "pulse": 70 + 6 * z["pulse"],
            "breathing": 15 + 2 * z["breathing"],
            "closed": max(0.06 + 0.02 * z["closed"], 0.0),
            "stuck": float(z["stuck"] > 0.8),
            "worked": exp(3.3 + 0.7 * z["worked"]),
        }
        numbers = {
            name: None if name in without or rng.random() < holes else value
            for name, value in numbers.items()
        }
        at = BEGIN + round((24 * (i // 3) + hour) * HOUR)
        answer = EASY if told < -0.6 else HARD if told > 0.6 else USUAL
        cases.append(Case(at, answer, numbers | {"hour": hour}))
    return cases


def ever(cases: Sequence[Case], *, camera: bool = False) -> bool:
    """Whether it was open at any of some moments on the way."""

    for upto in range(30, len(cases) + 1, 15):
        known = learn(cases[:upto])
        proof = known.camera if camera else known.proof
        if proof is not None and proof.open:
            return True
    return False


def test_where_the_numbers_say_something_it_proves_itself() -> None:
    for seed in range(4):
        cases = somebody(seed, by=TELLING)
        known = learn(cases)
        assert known.proof.open and known.proof.right > known.proof.baseline
        usual = {"undivided": 0.6, "stuck": 0.0, "worked": exp(3.3), "hour": 13.0}
        bad = known.expects(cases[-1].at + HOUR, usual | {"undivided": 0.4, "stuck": 1.0})
        good = known.expects(cases[-1].at + HOUR, usual | {"undivided": 0.8})
        assert bad is not None and good is not None
        assert bad[HARD] > good[HARD] + 0.2 and good[EASY] > bad[EASY] + 0.2
        assert isclose(sum(bad), 1.0) and isclose(sum(good), 1.0)


def test_where_they_say_nothing_it_is_silent() -> None:
    """Also if the answers come in moods. To foretell those takes no measurement."""

    for seed in range(8):
        cases = somebody(100 + seed, moody=1.0 if seed % 2 else 0.0)
        assert not ever(cases)
        assert learn(cases).expects(cases[-1].at, cases[-1].numbers) is None


def test_it_counts_only_what_it_said_before_the_answer() -> None:
    cases = somebody(1, 40, by=TELLING)
    for i, case in enumerate(cases):
        before = learn(cases[:i])
        chances = before.expects(case.at, case.numbers, unproven=True)
        assert chances is not None
        said = int(np.argmax(chances)) == case.answer
        assert learn(cases[: i + 1]).proof.right == before.proof.right + said


def test_it_falls_silent_when_somebody_changes() -> None:
    for seed in range(4):
        cases = somebody(200 + seed, 170, by=TELLING, turns=120)
        assert learn(cases[:120]).proof.open
        assert not learn(cases).proof.open


def test_it_does_not_come_and_go_with_the_oldest_day() -> None:
    """The rows of a day are erased after half a year, and then all the rest is gone through anew."""

    for seed in range(3):
        cases = somebody(500 + seed, 200, by=TELLING)
        assert all(learn(cases[3 * day :]).proof.open for day in range(10))


def test_what_is_missing_was_not_seen() -> None:
    """It is neither nothing nor usual: there is only more doubt."""

    cases = somebody(3, by=TELLING, holes=0.4)
    known = learn(cases)
    gone = [
        replace(c, numbers={k: v for k, v in c.numbers.items() if v is not None}) for c in cases
    ]
    nan = [
        replace(c, numbers={k: float("nan") if v is None else v for k, v in c.numbers.items()})
        for c in cases
    ]
    for other in (learn(gone), learn(nan)):
        assert other.proof == known.proof
    assert known.proof.open
    at = cases[-1].at + 100 * 24 * HOUR
    chances = known.expects(at, {})
    shares = [sum(c.answer == each for c in cases) / len(cases) for each in (EASY, USUAL, HARD)]
    assert chances is not None and np.allclose(chances, shares, atol=0.06)


def test_each_is_measured_by_their_own_usual() -> None:
    """The same person with a pulse that is faster by thirty beats, day and night."""

    cases = somebody(4, by=SEEN)
    faster = [
        replace(
            c,
            numbers={
                k: v + 30 if k == "pulse" and v is not None else v for k, v in c.numbers.items()
            },
        )
        for c in cases
    ]
    one, other = learn(cases), learn(faster)
    assert one.proof.right == other.proof.right and isclose(one.proof.times, other.proof.times)


def test_what_is_usual_comes_from_five_times_before() -> None:
    """Not from the half hour itself, or everything would be a little more usual than it is."""

    four, five = (learn(somebody(8, answers, holes=0.0)) for answers in (4, 5))
    at = BEGIN + 48 * HOUR

    def at_a_pulse_of(known: learner.Learned, pulse: float) -> tuple[float, float, float] | None:
        return known.expects(at, {"pulse": pulse}, unproven=True)

    assert at_a_pulse_of(four, 70.0) == at_a_pulse_of(four, 130.0)
    assert at_a_pulse_of(five, 70.0) != at_a_pulse_of(five, 130.0)


def test_a_mood_passes() -> None:
    cases = somebody(5, moody=1.5)
    known, last = learn(cases), cases[-1].at
    hard = learn([*cases, Case(last + HOUR, HARD, {}), Case(last + 2 * HOUR, HARD, {})])

    def soon_and_later(what: learner.Learned) -> tuple[float, float]:
        soon = what.expects(last + 3 * HOUR, {}, unproven=True)
        later = what.expects(last + 90 * 24 * HOUR, {}, unproven=True)
        assert soon is not None and later is not None
        return soon[HARD], later[HARD]

    (before, usual), (soon, later) = soon_and_later(known), soon_and_later(hard)
    assert soon > before + 0.1 and soon > later + 0.1
    assert abs(later - usual) < 0.03


def test_the_camera_helps_only_where_it_does() -> None:
    for seed in range(3):
        helped = learn(somebody(300 + seed, 150, by=TELLING | SEEN)).camera
        assert helped is not None and helped.open and helped.right > helped.baseline
        assert not ever(somebody(400 + seed, 150, by=TELLING), camera=True)
    shut = learn(somebody(1, by=TELLING, without=CAMERA))
    assert shut.proof.open and shut.camera is None


def test_only_answers_with_the_camera_count_for_it() -> None:
    cases = somebody(6, 80, by=TELLING)
    off = [
        replace(c, numbers={**c.numbers, **dict.fromkeys(CAMERA)}) if i % 2 else c
        for i, c in enumerate(cases)
    ]
    camera = learn(off).camera
    assert camera is not None and camera.told <= 40 and learn(off).proof.told == 80


def test_the_two_simple_ways() -> None:
    """Most frequent so far: right, right, then wrong three times. As the last one: once wrong."""

    cases = [Case(BEGIN + i * HOUR, each, {}) for i, each in enumerate((1, 1, 2, 2, 2))]
    proof = learn(cases).proof
    assert (proof.told, proof.answers, proof.baseline, proof.open) == (5, 5, 4, False)
    assert learn([]).proof.told == 0
    with pytest.raises(ValueError, match="no such answer"):
        learn([Case(BEGIN, 3, {})])


@pytest.mark.to_the_moment
def test_half_a_year_takes_no_time() -> None:
    """It is done in a thread, once for each answer. GitHub's Intel Mac is the slowest of all."""

    cases = somebody(7, 500, by=TELLING | SEEN)
    begin = time.perf_counter()
    first = learn(cases)
    assert time.perf_counter() - begin < 4
    assert learn(cases).proof == first.proof and learn(cases).camera == first.camera


# -- each mistake, and the check that has to see it ------------------------------------------------


def _learns_first(both: learner._Both, x: learner.Array, day: float, answer: int) -> None:
    both.minds.expects(x, day)
    both.minds.told(answer)
    _told(both, x, day, answer)


def _nothing_for_missing(name: str, numbers: Mapping[str, float | None]) -> float | None:
    return _value(name, {name: numbers.get(name) or 0.0})


def _against_everybody(own: learner._Own, numbers: Mapping[str, float | None]) -> learner.Array:
    everybody = {"undivided": (0.6, 0.12), "pulse": (70.0, 6.0), "breathing": (15.0, 2.0)}
    out = _scaled(own, numbers)
    for i, name in enumerate(NUMBERS):
        value = numbers.get(name)
        if name in everybody and value is not None:
            out[i] = (value - everybody[name][0]) / everybody[name][1]
    return out


def _with_the_case_itself(own: learner._Own, numbers: Mapping[str, float | None]) -> learner.Array:
    own.seen(numbers)
    return _scaled(own, numbers)


_told, _value, _scaled = learner._Both.told, learner._value, learner._Own.scaled
Plant = Callable[[pytest.MonkeyPatch], None]
MISTAKES: dict[str, tuple[Plant, Callable[[], None]]] = {
    "it is told the answer before it is asked": (
        lambda put: put.setattr(learner._Both, "told", _learns_first),
        test_it_counts_only_what_it_said_before_the_answer,
    ),
    "and then it proves itself to everybody": (
        lambda put: put.setattr(learner._Both, "told", _learns_first),
        test_where_they_say_nothing_it_is_silent,
    ),
    "a half hour is its own usual": (
        lambda put: put.setattr(learner._Own, "scaled", _with_the_case_itself),
        test_what_is_usual_comes_from_five_times_before,
    ),
    "what is missing is nothing": (
        lambda put: put.setattr(learner, "_value", _nothing_for_missing),
        test_what_is_missing_was_not_seen,
    ),
    "everybody has the same usual": (
        lambda put: put.setattr(learner._Own, "scaled", _against_everybody),
        test_each_is_measured_by_their_own_usual,
    ),
    "a little is enough": (
        lambda put: put.setattr(
            learner, "SHOWN", replace(learner.SHOWN, enough=1.0, more=0, least=0)
        ),
        test_where_they_say_nothing_it_is_silent,
    ),
    "once open it stays open": (
        lambda put: put.setattr(learner, "SHOWN", replace(learner.SHOWN, lately=10_000)),
        test_it_falls_silent_when_somebody_changes,
    ),
    "a few bad answers silence it": (
        lambda put: put.setattr(learner, "SHOWN", replace(learner.SHOWN, lately=5)),
        test_it_does_not_come_and_go_with_the_oldest_day,
    ),
    "a mood stays": (
        lambda put: put.setattr(
            learner, "MOODS", (((0.0, 1e9), (0.0, 1e9)), ((0.5, 1e9), (0.4, 1e9)))
        ),
        test_a_mood_passes,
    ),
    "nothing is learned": (
        lambda put: put.setattr(learner, "WEIGHTS", (0.0, 1e-6)),
        test_where_the_numbers_say_something_it_proves_itself,
    ),
    "the camera is taken for something else": (
        lambda put: put.setattr(learner, "CAMERA", ("undivided", "stuck", "worked")),
        test_the_camera_helps_only_where_it_does,
    ),
}


@pytest.mark.parametrize("mistake", MISTAKES)
def test_each_mistake_is_seen(mistake: str, monkeypatch: pytest.MonkeyPatch) -> None:
    plant, check = MISTAKES[mistake]
    plant(monkeypatch)
    with pytest.raises(AssertionError):
        check()
