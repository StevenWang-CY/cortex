"""What a sensor on the finger says of a heart and a breath. It is the truth of the trial."""

from __future__ import annotations

import re
from datetime import datetime
from itertools import pairwise
from pathlib import Path

import numpy as np

from cortex.services.camera.chest import BEYOND, FASTEST, FIFTHS, SLOWEST
from cortex.services.camera.waves import Array, power


class Truth:
    """When the heart has beaten, on the clock of the video."""

    def __init__(self, contact: Contact) -> None:
        self.contact = contact
        beats = contact.beats()
        self.ends, self.lasted = beats[1:], np.diff(beats)
        lasted = self.lasted
        usual = np.array([np.median(lasted[max(0, i - 7) : i + 8]) for i in range(len(lasted))])
        self.good = (lasted > 0.3) & (lasted < 2.0) & (np.abs(lasted - usual) < 0.3 * usual)

    def rate(self, begin: float, end: float) -> float | None:
        """Beats a minute, or ``None`` if the sensor was not on the finger."""

        inside = (self.ends - self.lasted >= begin) & (self.ends <= end)
        lasted = self.lasted[inside & self.good]
        if inside.sum() < 4 or len(lasted) < 0.8 * inside.sum():
            return None
        if lasted.sum() < 0.6 * (end - begin):
            return None
        rate = 60.0 / float(lasted.mean())
        # The beats of a finger are found by a rule. The spectrum has to agree with it.
        return rate if self.contact.says(rate, begin, end) else None

    def breathing(self, seconds: float) -> list[Array]:
        """Three signs of breath, five times a second: how much light comes through, how high
        the beats are, and how long they last."""

        at = np.arange(0, seconds, 1 / FIFTHS)
        slow, high = self.contact.sway()
        middle = self.ends[self.good] - self.lasted[self.good] / 2
        return [
            np.interp(at, self.contact.times, slow), np.interp(at, self.contact.times, high),
            np.interp(at, middle, self.lasted[self.good]),
        ]


class Contact:
    """The light through a finger, a hundred times a second, on the clock of the video."""

    def __init__(self, times: Array, values: Array) -> None:
        self.times, self.values = times, values - values.mean()
        self.fs = 1 / float(np.mean(np.diff(times)))

    @classmethod
    def read(cls, values: Path, frames: Path) -> Contact:
        told = [line.split(None, 1) for line in values.read_text().splitlines()]
        pairs = [(float(p[0]), _moment(p[1])) for p in told if len(p) == 2 and _number(p[0])]
        value, at = np.array(pairs).T
        # The samples came in bursts: late, and never early. So the earliest have the clock.
        k = np.arange(len(at))
        step, first = np.polyfit(k, at, 1)
        for _ in range(3):
            late = at - (step * k + first)
            early = late < np.percentile(late, 60)
            step, first = np.polyfit(k[early], at[early], 1)
        return cls(step * k + first - frame_times(frames)[0], value)

    def beats(self) -> Array:
        """The steepest rise of each beat, to a part of a sample."""

        period = self._period()
        fast = np.gradient(_between(self.values, 0.5, 8.0, self.fs))
        around = np.ones(int(3 * self.fs)) / int(3 * self.fs)
        usual = np.sqrt(np.convolve(fast**2, around, "same"))
        top = np.flatnonzero((fast[1:-1] > fast[:-2]) & (fast[1:-1] >= fast[2:])) + 1
        found: list[int] = []
        for i in top[fast[top] > 0.6 * usual[top]]:
            # The second wave of a beat comes too soon to be another one.
            if found and i - found[-1] < 0.6 * period[i] * self.fs:
                if fast[i] > fast[found[-1]]:
                    found[-1] = int(i)
            else:
                found.append(int(i))
        k = np.array(found)
        bend = fast[k - 1] - 2 * fast[k] + fast[k + 1]
        part = 0.5 * (fast[k - 1] - fast[k + 1]) / np.where(np.abs(bend) > 1e-12, bend, 1.0)
        return np.asarray(self.times[0] + (k + np.clip(part, -0.5, 0.5)) / self.fs)

    def says(self, rate: float, begin: float, end: float) -> bool:
        inside = (self.times >= begin) & (self.times < end)
        part = _between(self.values[inside], 0.7, 3.5, self.fs)
        f, p = power(part, self.fs, int(120 * self.fs))
        f = f * 60
        near = np.abs(f - rate) <= 8
        middle = float((f[near] * p[near]).sum() / p[near].sum())
        share = float(p[near].sum() / p[(f > 42) & (f < 210)].sum())
        return share >= 0.35 and abs(middle - rate) <= 3.5

    def sway(self) -> tuple[Array, Array]:
        """How the light and the height of the beats go up and down at the pace of a breath."""

        beats = _envelope(_between(self.values, 0.6, 4.0, self.fs))
        return (
            _between(self.values, 0.08, 0.6, self.fs), _between(beats, 0.08, 0.6, self.fs)
        )

    def _period(self) -> Array:
        """Seconds from beat to beat, everywhere, from how the signal repeats itself."""

        x = _between(self.values, 0.6, 3.5, self.fs)
        n, hop = int(12 * self.fs), int(3 * self.fs)
        low, high = int(0.33 * self.fs), int(1.5 * self.fs)
        middle, found = [], []
        for s in range(0, max(1, len(x) - n + 1), hop):
            y = x[s : s + n]
            y = (y - y.mean()) * np.hanning(len(y))
            r = np.fft.irfft(np.abs(np.fft.rfft(y, 2 * len(y))) ** 2)[: high + 2]
            k = np.arange(low, high)
            tops = k[(r[k] > r[k - 1]) & (r[k] >= r[k + 1])]
            if len(tops) and r[tops].max() > 0.1 * r[0]:
                # The first strong one. Those after it are its multiples.
                found.append(tops[r[tops] >= 0.8 * r[tops].max()][0] / self.fs)
                middle.append((s + n / 2) / self.fs)
        if not found:
            return np.full(len(x), 0.8)
        calm = [float(np.median(found[max(0, i - 2) : i + 3])) for i in range(len(found))]
        return np.asarray(np.interp(np.arange(len(x)) / self.fs, middle, calm))


def breaths(signs: list[Array], begin: float, long: float) -> float | None:
    """Breaths a minute, if two of the three signs agree."""

    first, last = int(begin * FIFTHS), int((begin + long) * FIFTHS)
    told = [rhythm(sign[first:last]) for sign in signs]
    said = sorted(rate for rate in told if rate is not None)
    close = [(two - one, (one + two) / 2) for one, two in pairwise(said)]
    apart, rate = min(close, default=(np.inf, 0.0))
    return rate if apart < 1.5 else None


def rhythm(x: Array) -> float | None:
    """How often this goes up and down in a minute, by how fast it does so and not how far.
    ``None``: more or less often than Cortex tells.

    The blood vessels have slow waves of their own, six to ten a minute and larger than what a
    breath does. By how far they go, two signs often agree about those. And if the strongest
    lies outside of what is told, the edge is no truth.
    """

    f, p = power(np.gradient(x), FIFTHS, int(600 * FIFTHS))
    looked_at = (f >= BEYOND[0]) & (f <= BEYOND[1])
    top = float(f[looked_at][int(np.argmax(p[looked_at]))])
    return 60 * top if SLOWEST <= top <= FASTEST else None


def _between(x: Array, low: float, high: float, fs: float) -> Array:
    """What lies between two frequencies, as a Butterworth filter of the third order lets it
    through that runs once forwards and once backwards."""

    n = len(x)
    y = np.concatenate([2 * x[0] - x[::-1], x, 2 * x[-1] - x[::-1]])
    f = np.maximum(np.fft.rfftfreq(len(y), 1 / fs), 1e-9)
    gain = 1 / (1 + ((f**2 - low * high) / (f * (high - low))) ** 6)
    return np.asarray(np.fft.irfft(np.fft.rfft(y - y.mean()) * gain, len(y))[n : 2 * n])


def _envelope(x: Array) -> Array:
    n = len(x)
    both = np.fft.fft(x)
    both[1 : (n + 1) // 2] *= 2
    both[n // 2 + 1 :] = 0
    return np.asarray(np.abs(np.fft.ifft(both)))


def frame_times(path: Path) -> Array:
    told = [line.split(None, 1) for line in path.read_text().splitlines()]
    return np.array([_moment(p[1]) for p in told if len(p) == 2])


def _moment(text: str) -> float:
    return datetime.fromisoformat(text.strip()).timestamp()


def _number(text: str) -> bool:
    return re.fullmatch(r"-?\d+(\.\d+)?", text) is not None
