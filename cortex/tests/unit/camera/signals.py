"""Signals made up for the tests: what a face, a chest and a room do to the colours.

The hearts are not machines. Their rate drifts, breathes and wanders, as those of people do.
Without that they would be refused, and rightly.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from cortex.services.camera import skin as skin_of
from cortex.services.camera.reading import Trace
from cortex.tests.unit.camera.double import PACE, TALL, Person, Studio, template

SKIN = np.array([170.0, 120.0, 100.0])
BLOOD = np.array([0.33, 0.77, 0.53])
"""By how much a beat darkens red, green and blue, in relation to each other."""


def times(seconds: float, pace: float = PACE) -> np.ndarray:
    return np.arange(int(seconds * pace)) / pace


def beats(
    t: np.ndarray, rate: float, *, seed: int = 0, drift: float = 2.0, swing: float = 0.0,
    breath: float | np.ndarray = 10.0,
) -> np.ndarray:
    """The wave of a heart. ``drift`` is by how much its rate changes in a minute, ``swing`` by
    how much it is faster and slower with each slow breath. That is one of so many seconds, up
    while they breathe in for four tenths of it and down for the rest, or how high the chest is
    at each of these moments."""

    rng = np.random.default_rng(seed)
    sway = rng.uniform(1.0, 2.0) * np.sin(2 * np.pi * (rng.uniform(0.2, 0.3) * t + rng.random()))
    slow = np.cumsum(rng.normal(0, 0.03, len(t)))
    now = rate + drift * (t - t.mean()) / 60 * rng.choice((-1, 1)) + sway + slow - slow.mean()
    if isinstance(breath, np.ndarray):
        way = breath
    else:
        at = (t / breath + rng.random()) % 1
        way = np.where(at < 0.4, -np.cos(np.pi * at / 0.4), np.cos(np.pi * (at - 0.4) / 0.6))
    now += swing * (way - way.mean())
    turn = 2 * np.pi * np.cumsum(now / 60 * np.gradient(t)) + rng.uniform(0, 2 * np.pi)
    return np.asarray(0.85 * np.sin(turn) + 0.3 * np.sin(2 * turn + 0.8))


def alive(
    *, rate: float = 66.0, swing: float = 0.0, breath: float = 4.0, **more: Any
) -> Callable[[float, int], tuple[np.ndarray, np.ndarray]]:
    """Two minutes of somebody with this pulse, who breathes in so many seconds in and out.
    ``more`` is for :class:`Person`."""

    t = times(131)
    heart = beats(t, rate, seed=2, drift=4.0, swing=swing, breath=breath)
    person: dict[str, Any] = {
        "heart": lambda at: float(np.interp(at, t, heart)),
        "chest": lambda at: 3.0 * float(np.sin(2 * np.pi * at / breath)),
    }
    return Studio(Person(**(person | more))).picture


def noise(shape: tuple[int, ...], *, fall: float = 0.0, seed: int = 0) -> np.ndarray:
    """Its power falls with this power of the frequency. The standard deviation is 1."""

    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, shape)
    if fall:
        f = np.fft.rfftfreq(shape[0])
        f[0] = f[1]
        gain = (f / f[-1]) ** (-fall / 2)
        x = np.fft.irfft(np.fft.rfft(x, axis=0) * gain.reshape((-1,) + (1,) * (x.ndim - 1)), shape[0], axis=0)
    return np.asarray((x - x.mean(0)) / x.std())


def skin(
    t: np.ndarray,
    wave: np.ndarray | float = 0.0,
    *,
    swing: float = 0.003,
    grain: float = 0.004,
    fall: float = 1.0,
    light: np.ndarray | float = 1.0,
    seed: int = 0,
) -> np.ndarray:
    """The colours of 58 patches. ``swing``: how much of the green light a beat takes.
    ``grain``: how much each patch trembles by itself."""

    rng = np.random.default_rng(seed + 1000)
    shade = rng.uniform(0.75, 1.1, (1, 58, 1))
    pulse = 1 - swing / BLOOD[1] * np.asarray(wave).reshape(-1, 1, 1) * BLOOD
    own = 1 + grain * noise((len(t), 58, 3), fall=fall, seed=seed)
    room = np.broadcast_to(np.asarray(light, float), (len(t),)).reshape(-1, 1, 1)
    return np.asarray(SKIN * shade * pulse * own * room)


def wall(
    t: np.ndarray, wave: np.ndarray | float = 0.0, *, swing: float = 0.003, grain: float = 0.004,
    seed: int = 0,
) -> np.ndarray:
    """The colours of twelve patches beside the head. ``wave``: what beats there, too."""

    rng = np.random.default_rng(seed + 3000)
    paint = np.array([140.0, 138.0, 130.0]) * rng.uniform(0.6, 1.2, (1, 12, 1))
    beat = 1 - swing / BLOOD[1] * np.asarray(wave).reshape(-1, 1, 1) * BLOOD
    return np.asarray(paint * beat * (1 + grain * noise((len(t), 12, 3), fall=1.0, seed=seed + 3)))


def head(seen: np.ndarray, **more: object) -> np.ndarray:
    """What is kept of the points of such a face."""

    return np.array([skin_of.head(points) for points in face(seen, **more)])  # type: ignore[arg-type]


def face(
    seen: np.ndarray, *, nod: np.ndarray | float = 0.0, tremble: float = 0.3, seed: int = 0
) -> np.ndarray:
    """The points of a face 170 pixels wide. ``nod``: how far it goes down, in pixels."""

    rng = np.random.default_rng(seed + 2000)
    points = np.array([235.0, 75.0]) + template() * [170.0, 170.0 * TALL]
    down = np.broadcast_to(np.asarray(nod, float), (len(seen),))
    all_ = np.repeat(points[None], len(seen), 0) + rng.normal(0, tremble, (len(seen), 76, 2))
    all_[:, :, 1] += down[:, None]
    return np.asarray(all_)


def trace(t: np.ndarray, cells: np.ndarray, where: np.ndarray | None = None, **more: object) -> Trace:
    seen = t[:: max(1, round(len(t) / (t[-1] - t[0]) / 7.5))]
    known = {"beside": wall(t), "rises": None, "light": 120.0} | more
    return Trace(  # type: ignore[arg-type]
        t, cells, seen=seen, head=head(seen) if where is None else where, **known
    )
