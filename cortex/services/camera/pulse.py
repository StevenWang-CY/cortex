"""The rate of the pulse, from the colours of the skin.

With each beat a little more blood takes a little more green out of the light. In good
light the green swings by a few thousandths, on dark skin by less than one. What is read
here is therefore not a wave but a rate that has to stay about the same for a minute, and
with it goes the probability that it is right.

The numbers that shape this were chosen on 36 people of a public set, so that the probability
is honest: high where a sensor on the finger agrees, and low for the same faces if their
cells are added up so that the pulse cancels out and only the noise is left. How well it
reads was then measured on others: ``docs/research/camera-qualification.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from cortex.services.camera.waves import HOLE, Array, band, even, pieces, power

FS = 15.0
"""How many samples a second are looked at."""
LOW, HIGH = 0.7, 3.5
"""Hertz. No heart that sits at a desk is slower or faster."""
RATES: Array = np.arange(42.0, 181.0, dtype=np.float64)

STRETCH, HOP = 15.0, 5.0
"""Seconds: what one spectrum is made of, and the step to the next."""
LINE = 0.10
"""Hertz to each side: how wide a heart's line is within one stretch."""
OVERTONE = 0.5
"""An overtone counts for at most so much of its fundamental. Otherwise half the true rate
would be confirmed by the true one."""
KAPPA = 0.20
"""How much one sample counts. The noise of a face is not white, so it is not one whole. With
0.3 one look in fourteen that holds no pulse would be given one, with this one in seventy."""
CHANGE = 1.4
"""Beats a minute by which a heart changes from one stretch to the next."""
USUAL: Array = np.exp(-0.5 * ((RATES - 80.0) / 18.0) ** 2) + 1e-4
"""What is expected of somebody who sits, before looking. The hearts of 555 people at rest
beat 82 times a minute, give or take 12. This is half as wide again."""
QUIET, MOST = 10.0, 4.0
"""Every so many seconds it is seen anew how quiet each cell is, and none counts for more than
so many times the usual one."""
SWINGS, PHASES = (4.0, 8.0, 12.0, 16.0, 20.0), 8
"""Beats a minute to each side by which a heart may swing with a slow breath, and in how many
places of the breath it may be the fastest."""
GUESSED = tuple(float(each) for each in np.geomspace(6.5, 20, 14))
"""Seconds. How long a slow breath may be, for somebody whose chest cannot be seen."""
CLEAR, CLEARER = 0.3, 1.4
"""It is believed that a heart has swung if its line holds so much of the signal once the swing
is turned back, and so many times what it held before. In noise some swing always makes some
line, but hardly ever one that holds a quarter."""
AROUND, LINE_OF_ONE = 0.42, 0.05
"""Hertz to each side, 25 and three beats a minute: what a heart that swings is spread over, and
where it is once its swing is turned back."""
SLOWER, HALF = 0.5, 0.55
"""Hertz. For the look at half the rate that was found the signal begins at the first, and no
heart beats less often than the second, 33 times a minute."""
AT_HALF = 3.5
"""How far a line has to stand out there to be one."""
MACHINE, NARROW = 0.4, 0.8
"""Beats a minute. A line that moves by no more than this, and holds so much of what is around
it, is one of a machine."""
STANDS_OUT = 2.5
"""How far a rate may stand out beside the head, as a mean over the patches there. In noise it
is 1, and with 99 of 100 hearts below 2."""


@dataclass(frozen=True, slots=True)
class Rate:
    per_minute: float
    sure: float
    """How likely it is that the truth is within five."""


def wave(cells: Array) -> Array:
    """One pulse signal, ``FS`` times a second, from (samples, cells, 3) mean colours.

    Each cell is read by itself. Then it counts by how quiet it is: skin in the shade, or that
    moves over an edge, silences itself.
    """

    return _weighed(_each(cells))


def _each(cells: Array, low: float = LOW) -> Array:
    """How the colour of each cell changes at the pace of a heart, by the projection POS (Wang
    et al., 2017): light that becomes stronger or weaker changes nothing in it."""

    n, length = len(cells), int(round(1.6 * FS))
    total, count, taper = np.zeros(cells.shape[:2]), np.zeros(n), np.hanning(length)
    starts = pieces(n, length, length // 2)
    for i, s in enumerate(starts):
        colour = cells[s : s + length]
        z = colour / np.maximum(colour.mean(0, keepdims=True), 1e-6)
        a, b = z[..., 1] - z[..., 2], z[..., 1] + z[..., 2] - 2 * z[..., 0]
        h = a + a.std(0) / np.maximum(b.std(0), 1e-10) * b
        weight = taper.copy()
        if i == 0:
            weight[: length // 2] = 1
        if i == len(starts) - 1:
            weight[length // 2 :] = 1
        total[s : s + length] += (h - h.mean(0)) * weight[:, None]
        count[s : s + length] += weight
    return band(total / np.maximum(count, 1e-9)[:, None], low, HIGH, FS)


def guessed(at: Array) -> NDArray[np.complex128]:
    """Slow breaths of every length, as :func:`~cortex.services.camera.chest.turning` gives
    the one that was seen."""

    return np.array([np.exp(2j * np.pi * at / breath) for breath in GUESSED])


def without_the_swing(pulse: Array, breaths: NDArray[np.complex128]) -> Array:
    """The same signal as if the heart had not swung with a slow breath.

    It is faster while somebody breathes in, and slower while they breathe out. At six breaths
    a minute that can be ten beats and more to each side. Then most of the signal lies at the
    turning points and little at the mean, and the upper one would be taken for the rate, with
    hardly a doubt. So the signal is turned back by swings of several sizes that follow the
    breath, or each of some breaths. If one of them makes one clear line of it, that was the
    swing.
    """

    n = len(pulse)
    half = np.fft.fft(pulse)
    half[1 : n // 2] *= 2
    half[n // 2 + 1 :] = 0
    turning = np.fft.ifft(half)
    begins = np.exp(2j * np.pi * np.arange(PHASES) / PHASES)
    way = (np.atleast_2d(breaths)[:, None] * begins[None, :, None]).real.reshape(-1, n)
    gone = 2 * np.pi / 60 / FS * np.cumsum(way - way.mean(1, keepdims=True), 1)
    back = (np.array(SWINGS)[:, None, None] * gone[None]).reshape(-1, n)
    tried = turning * np.exp(-1j * back)
    clear = _clearness(np.concatenate([turning[None], tried]))
    best = int(np.argmax(clear[1:]))
    if clear[1 + best] < max(CLEAR, CLEARER * clear[0]):
        return pulse
    return np.asarray(tried[best].real)


def _clearness(turning: NDArray[np.complex128]) -> Array:
    """How much of each of these signals lies on its strongest line."""

    size = 2048
    f = np.fft.fftfreq(size, 1 / FS)
    p = np.abs(np.fft.fft(turning * np.hanning(turning.shape[1]), size)) ** 2
    p = p[:, (f >= 0) & (f <= HIGH)]
    sums = np.cumsum(np.concatenate([np.zeros((len(p), 1)), p], 1), 1)
    wide = 2 * round(0.037 / f[1]) + 1
    return np.asarray((sums[:, wide:] - sums[:, :-wide]).max(1) / sums[:, -1])


def rate(pulse: Array) -> Rate:
    """The mean rate. The stretches are tied together by how fast a heart can change."""

    length = int(min(len(pulse), STRETCH * FS))
    starts = pieces(len(pulse), length, int(HOP * FS))
    m = len(starts)
    # Neighbouring stretches share most of their samples. Each counts for what is new in it.
    share = HOP / STRETCH + (1 - HOP / STRETCH) / m
    fall = _fall_of_noise(pulse)
    said = share * np.array([_evidence(pulse[s : s + length], fall) for s in starts])
    e = np.exp(said - said.max(1, keepdims=True))
    step = np.exp(-0.5 * ((RATES[:, None] - RATES[None]) / CHANGE) ** 2) + 1e-6
    step /= step.sum(1, keepdims=True)
    ahead, behind = np.empty_like(e), np.ones_like(e)
    ahead[0] = USUAL * e[0]
    ahead[0] /= ahead[0].sum()
    for i in range(1, m):
        ahead[i] = (ahead[i - 1] @ step) * e[i]
        ahead[i] /= ahead[i].sum()
    for i in range(m - 2, -1, -1):
        behind[i] = step @ (e[i + 1] * behind[i + 1])
        behind[i] /= behind[i].sum()
    p = ahead * behind
    p /= p.sum(1, keepdims=True)
    near = np.abs(RATES[None] - RATES[p.argmax(1)][:, None]) <= 5
    at = (p * near * RATES).sum(1) / (p * near).sum(1)
    sure = (p * (np.abs(RATES[None] - at[:, None]) <= 5)).sum(1)
    return Rate(float(at.mean()), float(sure.min() if m < 3 else sure.mean()))


def on_one_line(pulse: Array, found: Rate) -> float:
    """How much of the heart lies at the rate that was found, and not around it."""

    f, p = power(pulse, FS, int(600 * FS))
    middle = found.per_minute / 60
    apart = np.abs(f - middle)
    top = float(f[int(np.argmax(np.where(apart <= 0.12, p, 0.0)))])
    elsewhere = (apart > AROUND) & (np.abs(f - 2 * middle) > AROUND)
    noise = np.median(p[elsewhere & (f > LOW + 0.1) & (f < HIGH - 0.2)]) / np.log(2)
    above = np.maximum(p - noise, 0)
    return float(above[np.abs(f - top) <= LINE_OF_ONE].sum() / max(above[apart <= AROUND].sum(), 1e-30))


def is_an_overtone(cells: Array, found: Rate) -> bool:
    """Whether the heart beats half as often, and what was found is its second tone.

    The hearts of some trained people beat 40 times a minute and less. So slowly there is more
    that is no heart, and it is not read. But if a line stands out at half the rate and is
    stronger than the one at the rate, that is the heart.
    """

    half = found.per_minute / 120
    if half < HALF:
        return False
    wide = _weighed(_each(cells, SLOWER))
    f, p = power(wide, FS, int(600 * FS))
    there, here = np.abs(f - half) <= LINE_OF_ONE, np.abs(f - 2 * half) <= LINE_OF_ONE
    around = (f > SLOWER) & (f < 1.2) & (np.abs(f - half) > 0.08) & (np.abs(f - 2 * half) > 0.1)
    noise = np.median(p[around]) / np.log(2)
    return bool(p[there].mean() > AT_HALF * noise and p[there].sum() > p[here].sum())


def regular_as_a_machine(pulse: Array, found: Rate) -> bool:
    """Whether the line stands still, as no heart does.

    It is looked up in three overlapping halves. A heart's moves between them, or is broad.
    The rhythm of a lamp, a sensor or a video coder does neither. One heart in fifty is as
    even as that, and is lost by this.
    """

    def line(x: Array) -> tuple[float, float]:
        f, p = power(x, FS, int(1200 * FS))
        p = np.where(np.abs(f - found.per_minute / 60) <= 0.1, p, 0.0)
        top = float(f[int(np.argmax(p))])
        narrow = p[np.abs(f - top) <= 1.5 * FS / len(x)].sum()
        return 60 * top, float(narrow / max(p.sum(), 1e-30))

    n = len(pulse)
    at = [line(pulse[i : i + n // 2])[0] for i in (0, n // 4, n // 2)]
    return max(at) - min(at) <= MACHINE and line(pulse)[1] >= NARROW


def beats_beside(pulse: Array, beside: Array, found: Rate) -> bool:
    """Whether the same rate is seen beside the head, where no heart beats.

    A camera, a lamp or a video coder has its rhythm everywhere in the picture, and also a
    head that nods takes the patches beside it along.
    """

    size, seconds = int(600 * FS), len(pulse) / FS
    f, p = power(pulse, FS, size)
    top = float(f[int(np.argmax(np.where(np.abs(f - found.per_minute / 60) <= LINE, p, 0.0)))])
    f, p = power(_each(beside), FS, size)
    apart = np.abs(f - top)
    around = (apart > 2 / seconds + 0.03) & (apart <= 0.6) & (f > LOW + 0.05) & (f < HIGH - 0.05)
    usual = np.median(p[around], 0) / np.log(2)  # the mean of noise, whatever else is there
    stands = p[apart <= 0.75 / seconds].mean(0) / np.maximum(usual, 1e-30)
    return float(np.minimum(stands, 20).mean()) > STANDS_OUT


def movement(seen: Array, head: Array, found: Rate) -> tuple[float, float]:
    """How much the head moves at the pace of a heart, and how much of that at this rate.

    The first is a share of the face's width. A head that nods in time looks like a pulse.
    """

    steps = np.diff(seen)
    fs = float(1 / steps[steps <= HOLE].mean())
    middle = head[:, :2] / np.median(head[:, 2])
    xy = band(even(seen, middle, fs), LOW, min(HIGH, 0.45 * fs), fs)
    f, q = power(xy, fs, int(120 * fs))
    each = np.where((f >= LOW) & (f <= HIGH), q.sum(1), 0.0)
    here = max(
        each[np.abs(f - k * found.per_minute / 60) <= 0.12].sum() for k in (0.5, 1.0, 2.0)
    )
    return float(np.sqrt(xy.var(0).sum())), float(here / max(each.sum(), 1e-30))


def _weighed(each: Array) -> Array:
    """The cells added up, each by how quiet it is."""

    n = len(each)
    length = min(n, int(QUIET * FS))
    total, count, taper = np.zeros(n), np.zeros(n), np.hanning(length) + 1e-3
    for s in pieces(n, length, length // 2):
        y = each[s : s + length]
        w = 1 / np.maximum(y.var(0), 1e-20)
        w = np.minimum(w, MOST * np.median(w))
        total[s : s + length] += taper * (y @ (w / w.sum()))
        count[s : s + length] += taper
    return np.asarray(total / count)


def _fall_of_noise(pulse: Array) -> float:
    """With which power of the frequency the noise of this look falls.

    The band is cut into eight. The quiet quarter of each is noise, for a heart fills less
    than that, and the straight line through them, in logarithms, has the slope. It differs
    from look to look, and noise that falls more steeply than expected is taken for a slow
    heart. One look tells it only roughly, so what counts is half way from the usual one.
    """

    f, p = power(pulse, FS, int(120 * FS))
    edge = np.linspace(LOW + 0.15, HIGH - 0.15, 9)
    quiet = [np.percentile(p[(f >= a) & (f < b)], 25) for a, b in pairwise(edge)]
    middle = np.log((edge[1:] + edge[:-1]) / 2)
    slope = -np.polyfit(middle, np.log(np.array(quiet) + 1e-30), 1)[0]
    return float(np.clip((1 + slope) / 2, 0, 3))


def _evidence(stretch: Array, fall: float) -> Array:
    """How well each rate explains one stretch, as the logarithm of a likelihood.

    For a sine of unknown strength in noise of unknown strength this is (1 - r2) ** (-n / 2),
    with r2 the share of the power that it explains and n the number of independent samples
    (Bretthorst, 1988). The spectrum is lifted by as much as the noise falls.
    """

    f, p = power(stretch, FS, int(120 * FS))
    p = np.where((f >= LOW - 0.05) & (f <= HIGH + 0.05), p * f**fall, 0.0)
    c = np.concatenate([[0.0], np.cumsum(p)])

    def around(at: Array) -> Array:
        a = np.clip(np.round((at - LINE) / f[1]).astype(int), 0, len(p))
        b = np.clip(np.round((at + LINE) / f[1]).astype(int) + 1, 0, len(p))
        return np.asarray(c[b] - c[a])

    line = around(RATES / 60)
    over = np.where(RATES / 30 <= HIGH, around(RATES / 30), 0.0)
    r2 = np.clip((line + np.minimum(over, OVERTONE * line)) / max(c[-1], 1e-30), 0, 0.98)
    return np.asarray(-KAPPA * (HIGH - LOW) * len(stretch) / FS * np.log1p(-r2))
