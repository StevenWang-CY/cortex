"""What somebody's own answers teach about how the last half hour was for them, and whether that
is worth saying.

Numbers in, numbers out. This module knows nothing of cameras, clocks or files. It is given the
answers in the order in which they came, each with what was measured in the half hour before, and
goes through them from the first one each time. Before each answer it says what it expects, and only
then is it told. So what it says about how well it does was always foretold and never fitted.

Behind each answer it imagines a number, as in an ordered probit: what was measured, each times a
weight, a mood that comes and goes, and chance. How often this person gives each answer says where
on that number easy ends and hard begins. With weights and moods of nothing it is therefore exactly
the guess "as often as so far", and it can only move away from that guess by what the answers teach.

Several of these go side by side: with and without a mood, with weights of nothing, small ones and
large ones. Each counts by how well it has foretold so far. Those without weights are what the
others have to beat: they know how often each answer comes and how the last ones were, and nothing
of what was measured.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import erf, exp, isfinite, log, log1p, pi, sqrt
from statistics import NormalDist

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

EASY, USUAL, HARD = 0, 1, 2

NUMBERS: dict[str, float] = {
    "undivided": 0.05,
    "away": 0.05,
    "pulse": 2.0,
    "breathing": 0.7,
    "closed": 0.03,
    "stuck": 0.5,
    "worked": 0.25,
}
"""What may be known of a half hour, and the least that counts as a usual difference in it. Shares
are looked at by their roots and minutes by their logarithms, because both crowd near nothing."""
CAMERA = ("away", "pulse", "breathing", "closed")
"""Of these, what only an open camera can tell."""
ROOTS, LOGARITHMS = ("away", "closed"), ("worked",)
AS_IT_IS = ("stuck",)
"""It is there or not. A median says nothing about that, so its mean is taken away."""
HOURS = 2
"""The time of day comes last, as a line and as a bow around the early afternoon."""

BEFORE = 5
"""A number counts once it was there so often. Until then nobody knows what is usual for them."""
FAR = 3.0
"""Whatever lies further from the usual counts as this far."""

SO_FAR = np.array([0.25, 0.5, 0.25])
WORTH = 3.0
"""How often each answer is expected before there is one, and how many answers that is worth."""
FADES = 60.0
"""Days until a third is left of what the weights have learned. People change, and so do desks."""
MOODS: tuple[tuple[tuple[float, float], ...], ...] = (
    ((0.0, 1.0), (0.0, 1.0)),
    ((0.5, 0.2), (0.4, 3.0)),
    ((0.7, 0.2), (0.7, 7.0)),
)
"""None, a light one and a heavy one. Each is made of a fast and a slow part: how wide it swings,
beside chance with a width of one, and after how many days a third of it is left."""
WEIGHTS = (0.0, 0.1, 0.25)
"""How large the weight of a number is expected to be."""


@dataclass(frozen=True, slots=True)
class Bar:
    """What it takes to be proven, and to stay so."""

    enough: float
    """So many times as likely have the answers to be to the one as to the other,"""
    more: int
    """and it has to be right so many times more often"""
    counted: int
    """among so many of the last ones."""
    least: int
    """Before there are so many answers nothing is said."""
    lately: int
    """As soon as so many of the last answers together are no longer likelier to it, it falls
    silent, and has to prove itself anew. How often it was right does not decide that: such a
    count goes up and down by chance, and what is said would come and go with it."""


SHOWN = Bar(enough=20.0, more=1, counted=100, least=20, lately=60)
"""For showing what is expected. Of made-up people for whom the measurements say nothing, one in a
hundred gets there by chance within three months. Later each day falls away at the far end and all
the rest is gone through anew, which is another chance each time: then it is one in eighty a year."""
HELPS = Bar(enough=30.0, more=2, counted=100, least=30, lately=60)
"""For saying that the camera helps. Higher, because the camera's numbers have to add something to
the others. Where they add nothing, one in fifty is told so by chance within three months, and one
in twenty within six if its numbers are much like the others."""


@dataclass(frozen=True, slots=True)
class Case:
    """One answer, and what was known before it."""

    at: int
    """Unix time in milliseconds."""
    answer: int
    """0 easy, 1 as usual, 2 hard."""
    numbers: Mapping[str, float | None]
    """Raw, over the half hour before. Whatever is missing or ``None`` was not seen. ``hour`` is
    the local time of day, from 0 to 24."""


@dataclass(frozen=True, slots=True)
class Proof:
    """What it would have foretold, against something simpler."""

    open: bool
    """Whether it has proven itself, and still does."""
    answers: int
    """How many of the last answers were looked at,"""
    right: int
    """of how many of these it would have been right,"""
    baseline: int
    """and how many the simpler way would have got."""
    times: float
    """How many times as likely the answers were to it as to the simpler way, since the first one
    or since it was last taken back."""
    told: int
    """How many answers there are in all that say something about this."""


class Learned:
    """What is known after the last answer. Made by :func:`learn`."""

    def __init__(self, minds: _Minds, own: _Own, proof: Proof, camera: Proof | None) -> None:
        self._minds, self._own = minds, own
        self.proof = proof
        """Whether what is expected may be shown. The simpler way is the better of two that anybody
        could go: always the most frequent answer so far, or always the last one."""
        self.camera = camera
        """Whether the camera adds anything for this person. The simpler way is the same without
        the camera's numbers, and only answers count for which there were any. ``None``: these are
        too few to say anything."""

    def expects(
        self, at: int, numbers: Mapping[str, float | None], *, unproven: bool = False
    ) -> tuple[float, float, float] | None:
        """How likely easy, usual and hard are for the half hour that ends now. ``None`` as long as
        it has not proven itself, unless somebody wants to know all the same."""

        if not (self.proof.open or unproven):
            return None
        easy, usual, hard = self._minds.expects(self._own.scaled(numbers), at / DAY)
        return float(easy), float(usual), float(hard)


DAY = 86_400_000.0


def learn(cases: Sequence[Case]) -> Learned:
    """Go through all answers, the oldest first."""

    own, both = _Own(), _Both(len(NUMBERS) + HOURS, [list(NUMBERS).index(name) for name in CAMERA])
    for case in cases:
        if case.answer not in (EASY, USUAL, HARD):
            raise ValueError(f"no such answer: {case.answer}")
        both.told(own.scaled(case.numbers), case.at / DAY, case.answer)
        own.seen(case.numbers)
    return Learned(both.minds, own, both.shown.proof(), both.helps.proof_if_enough())


class _Both:
    """The same answers with and without the camera's numbers, and what each proves."""

    def __init__(self, numbers: int, camera: Sequence[int]) -> None:
        self._camera = np.isin(np.arange(numbers), camera)
        self.minds, self._less = _Minds(numbers), _Minds(numbers - len(camera))
        self.shown, self.helps = _Gate(SHOWN), _Gate(HELPS)
        self._came, self._last = [0, 0, 0], USUAL

    def told(self, x: Array, day: float, answer: int) -> None:
        chances, less = self.minds.expects(x, day), self._less.expects(x[~self._camera], day)
        most = max((USUAL, EASY, HARD), key=lambda each: self._came[each])
        self.shown.told(chances, self.minds.without, answer, (most, self._last))
        if np.isfinite(x[self._camera]).any():
            self.helps.told(chances, less, answer, (int(np.argmax(less)),))
        self.minds.told(answer)
        self._less.told(answer)
        self._came[answer] += 1
        self._last = answer


class _Own:
    """What is usual for this person, from everything before."""

    def __init__(self) -> None:
        self._seen: dict[str, list[float]] = {name: [] for name in NUMBERS}

    def seen(self, numbers: Mapping[str, float | None]) -> None:
        for name, values in self._seen.items():
            value = _value(name, numbers)
            if value is not None:
                values.append(value)

    def scaled(self, numbers: Mapping[str, float | None]) -> Array:
        """How far each number lies from the usual, or not a number."""

        out = np.full(len(NUMBERS) + HOURS, np.nan)
        for i, (name, least) in enumerate(NUMBERS.items()):
            value, before = _value(name, numbers), self._seen[name]
            if value is None or len(before) < BEFORE:
                continue
            if name in AS_IT_IS:
                middle, wide = sum(before) / len(before), least
            else:
                low, middle, high = (float(q) for q in np.percentile(before, (25, 50, 75)))
                wide = max((high - low) / 1.349, least)
            out[i] = min(max((value - middle) / wide, -FAR), FAR)
        hour = numbers.get("hour")
        if hour is not None and isfinite(hour):
            line = min(max((hour - 13.5) / 4.5, -FAR), FAR)
            out[-2:] = line, (line * line - 1) / 1.5
        return out


def _value(name: str, numbers: Mapping[str, float | None]) -> float | None:
    value = numbers.get(name)
    if value is None or not isfinite(value):
        return None
    if name in ROOTS:
        return sqrt(max(value, 0.0))
    if name in LOGARITHMS:
        return log1p(max(value, 0.0))
    return float(value)


class _Minds:
    """Several ways to look at the same answers, side by side."""

    def __init__(self, numbers: int) -> None:
        ways = [(weight, mood) for weight in WEIGHTS for mood in MOODS]
        e, moods = len(ways), len(MOODS[0])
        self._numbers = numbers
        self._prior = np.array(
            [[weight**2] * numbers + [width**2 for width, _ in mood] for weight, mood in ways]
        )
        self._pace = np.array([[FADES] * numbers + [days for _, days in mood] for _, mood in ways])
        self._mean = np.zeros((e, numbers + moods))
        self._doubt = np.zeros((e, numbers + moods, numbers + moods))
        self._diagonal = np.arange(numbers + moods)
        self._doubt[:, self._diagonal, self._diagonal] = self._prior
        self._blind = np.array([weight == 0 for weight, _ in ways])
        """Those that know nothing of what was measured. Together they count as much as the rest."""
        self._odds = np.where(self._blind, 0.5 / self._blind.sum(), 0.5 / (~self._blind).sum())
        self._came = SO_FAR * WORTH
        self._at: float | None = None
        self._before: _Before | None = None
        self.without = SO_FAR
        """What those that know nothing of the measurements expected of the same answer."""

    def expects(self, x: Array, day: float) -> Array:
        """How likely each answer is. Nothing is learned by asking."""

        mean, doubt = self._let_go(day)
        there = np.isfinite(x)
        known = np.concatenate([np.where(there, x, 0.0), np.ones(mean.shape[1] - len(x))])
        toward = doubt @ known
        at = mean @ known
        # A number that is missing is about as usual, give or take. How much that matters is what
        # its weight may be.
        size = mean**2 + doubt[:, self._diagonal, self._diagonal]
        blind_to = size[:, : self._numbers] @ (~there).astype(float)
        spread = np.sqrt(1.0 + toward @ known + blind_to)
        # So that somebody who is never asked at any special moment gets each answer as often as
        # it came, the borders move apart by as much as the numbers behind them spread.
        moods = self._prior[:, self._numbers :].sum(1)
        apart = np.sqrt(1.0 + size[:, : self._numbers].sum(1) + moods)
        shares = self._came / self._came.sum()
        low, high = _NORMAL.inv_cdf(shares[0]), _NORMAL.inv_cdf(shares[0] + shares[1])
        borders = np.stack([(low * apart - at) / spread, (high * apart - at) / spread], 1)
        below = _below(borders)
        chances = np.stack([below[:, 0], below[:, 1] - below[:, 0], 1.0 - below[:, 1]], 1)
        chances = np.maximum(chances, 1e-6)
        chances /= chances.sum(1, keepdims=True)
        self._before = _Before(day, mean, doubt, toward, spread, borders, chances)
        self.without = _mixed(chances[self._blind], self._odds[self._blind])
        return _mixed(chances, self._odds)

    def told(self, answer: int) -> None:
        """The answer to what was expected last."""

        b = self._before
        assert b is not None
        got = b.chances[:, answer]
        self._odds = self._odds * got
        self._odds /= self._odds.sum()
        # The first two moments of a normal of which only what lies between two borders is left.
        left, right = b.borders[:, 0], b.borders[:, 1]
        low = left if answer == USUAL else right
        high = left if answer == EASY else right
        at_low = _height(low) if answer != EASY else np.zeros_like(got)
        at_high = _height(high) if answer != HARD else np.zeros_like(got)
        pull = (at_low - at_high) / got
        sure = np.clip(pull**2 + (high * at_high - low * at_low) / got, 0.0, 1.0)
        self._mean = b.mean + b.toward * (pull / b.spread)[:, None]
        less = (sure / b.spread**2)[:, None, None]
        self._doubt = b.doubt - b.toward[:, :, None] * b.toward[:, None, :] * less
        self._came = self._came.copy()
        self._came[answer] += 1.0
        self._at = b.day

    def _let_go(self, day: float) -> tuple[Array, Array]:
        """What is left after the time since the last answer. A mood is soon forgotten."""

        if self._at is None or day <= self._at:
            return self._mean, self._doubt
        left = np.exp(-(day - self._at) / self._pace)
        doubt = self._doubt * left[:, :, None] * left[:, None, :]
        doubt[:, self._diagonal, self._diagonal] += (1.0 - left**2) * self._prior
        return self._mean * left, doubt


@dataclass(frozen=True, slots=True)
class _Before:
    """Everything that was worked out before an answer, for the moment in which it comes."""

    day: float
    mean: Array
    doubt: Array
    toward: Array
    spread: Array
    borders: Array
    chances: Array


class _Gate:
    """Whether one way to foretell has proven itself against a simpler one.

    How many times as likely each answer was to the one as to the other multiplies up. If the one
    knows nothing that the other does not, that product is expected to stay where it is, however
    often one looks. So it seldom becomes large by chance (Ville, 1939), and still less often while
    the last answers also say so.
    """

    def __init__(self, bar: Bar) -> None:
        self._bar = bar
        self._gains: list[float] = []
        self._right: list[bool] = []
        self._simple: list[tuple[bool, ...]] = []
        self._proven = 0.0
        self._open = False

    def told(self, chances: Array, simpler: Array, answer: int, simply: tuple[int, ...]) -> None:
        """An answer, how likely it was to either, and what each simple way would have said."""

        gain = log(chances[answer]) - log(simpler[answer])
        self._gains.append(gain)
        self._right.append(int(np.argmax(chances)) == answer)
        self._simple.append(tuple(each == answer for each in simply))
        self._proven += gain
        bar = self._bar
        lately = sum(self._gains[-bar.lately :]) > 0
        if self._open and not lately:
            self._open, self._proven = False, 0.0
        elif len(self._gains) >= bar.least and self._proven >= log(bar.enough) and lately:
            right, baseline = self._counts()
            self._open = self._open or right >= baseline + bar.more

    def _counts(self) -> tuple[int, int]:
        ways = zip(*self._simple[-self._bar.counted :], strict=True)
        return sum(self._right[-self._bar.counted :]), max((sum(way) for way in ways), default=0)

    def proof(self) -> Proof:
        right, baseline = self._counts()
        return Proof(
            open=self._open,
            answers=min(len(self._right), self._bar.counted),
            right=right,
            baseline=baseline,
            times=exp(min(self._proven, 700.0)),
            told=len(self._right),
        )

    def proof_if_enough(self) -> Proof | None:
        return self.proof() if len(self._right) >= self._bar.least else None


_NORMAL = NormalDist()


def _below(at: Array) -> Array:
    """How much of a normal lies below."""

    flat = [0.5 * (1.0 + erf(value / sqrt(2.0))) for value in at.ravel().tolist()]
    return np.array(flat).reshape(at.shape)


def _height(at: Array) -> Array:
    return np.asarray(np.exp(-0.5 * np.minimum(at * at, 1400.0)) / sqrt(2.0 * pi))


def _mixed(chances: Array, odds: Array) -> Array:
    return np.asarray(odds @ chances / odds.sum())


__all__ = ["CAMERA", "EASY", "HARD", "NUMBERS", "USUAL", "Case", "Learned", "Proof", "learn"]
