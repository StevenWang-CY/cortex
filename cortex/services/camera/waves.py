"""Tools for signals that come a few times a second. Time runs along the first axis."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

HOLE = 1.0
"""Seconds. In a longer gap nobody was seen. Over each of them the values are joined by straight
lines, and in a straight line there is neither a pulse nor a breath."""


def seconds_seen(times: Array) -> float:
    """How long it is from the first moment to the last, without the holes."""

    steps = np.diff(times)
    return float(steps[steps <= HOLE].sum())


def even(times: Array, values: Array, fs: float) -> Array:
    """Straight lines between the values, read ``fs`` times a second."""

    at = np.arange(times[0], times[-1], 1 / fs)
    after = np.clip(np.searchsorted(times, at), 1, len(times) - 1)
    share = (at - times[after - 1]) / np.maximum(times[after] - times[after - 1], 1e-6)
    share = np.clip(share, 0, 1).reshape((-1,) + (1,) * (values.ndim - 1))
    return np.asarray(values[after - 1] * (1 - share) + values[after] * share)


def band(x: Array, low: float, high: float, fs: float, shoulder: float = 0.15) -> Array:
    """What lies between two frequencies, not shifted in time.

    The ends are tied to zero and turned over, so that they do not ring.
    """

    n, pad = len(x), min(len(x) - 1, int(3 * fs))
    along = (-1,) + (1,) * (x.ndim - 1)
    ramp = np.linspace(0, 1, n).reshape(along)
    y = x - x[:1] * (1 - ramp) - x[-1:] * ramp
    y = np.concatenate([-y[pad:0:-1], y, -y[-2 : -pad - 2 : -1]])
    f = np.fft.rfftfreq(len(y), 1 / fs)
    up = np.clip((f - (low - shoulder)) / (2 * shoulder), 0, 1)
    down = np.clip(((high + shoulder) - f) / (2 * shoulder), 0, 1)
    gain = (np.sin(np.pi / 2 * up) ** 2) * (np.sin(np.pi / 2 * down) ** 2)
    z = np.fft.irfft(np.fft.rfft(y, axis=0) * gain.reshape(along), len(y), axis=0)
    return np.asarray(z[pad : pad + n])


def power(x: Array, fs: float, size: int) -> tuple[Array, Array]:
    """Frequencies, and how much lies at each. ``size`` says how finely they are read."""

    taper = np.hanning(len(x)).reshape((-1,) + (1,) * (x.ndim - 1))
    p = np.abs(np.fft.rfft((x - x.mean(0)) * taper, size, axis=0)) ** 2
    return np.asarray(np.fft.rfftfreq(size, 1 / fs), np.float64), np.asarray(p, np.float64)


def pieces(n: int, length: int, hop: int) -> list[int]:
    """Where pieces of ``length`` begin that cover ``n`` samples to the last one."""

    starts = list(range(0, max(1, n - length + 1), max(1, hop)))
    if starts[-1] != max(0, n - length):
        starts.append(max(0, n - length))
    return starts
