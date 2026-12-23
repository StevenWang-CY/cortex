"""Three minutes of three people whose pulse and breath a sensor on the finger has measured.

They are taken from MCD-rPPG by K. Egorov, S. Botman, P. Blinov, G. Zubkova, A. Ivaschenko,
A. Kolsanov and A. Savchenko (2025, doi:10.1145/3746027.3758255), which they give away under
CC BY 4.0 at https://huggingface.co/datasets/kyegorov/mcd_rppg.

Of the videos nothing is here but what the app itself keeps of a frame: the mean colours of 58
patches of skin and twelve beside the head, to half a level, eight points of the face, and how
far the chest has moved.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from cortex.services.camera import pulse
from cortex.services.camera.answers import Nothing, Value
from cortex.services.camera.reading import Trace, evenly, read

FOLDER = Path(__file__).with_name("excerpts")
ASKED = [46, 47, 48, 49, 0, 7]
"""Six of the eight points are these. The others are the edges of the face."""


def excerpt(name: str) -> tuple[Trace, float, float]:
    """What is left of a minute, the pulse that was measured, and the breathing."""

    with np.load(FOLDER / f"{name}.npz") as kept:
        def whole(key: str) -> np.ndarray:
            first, then = kept[f"{key}_first"], kept[f"{key}_then"]
            return np.cumsum(np.concatenate([first[None], then.astype(np.int64)]), 0)

        eight = whole("points") / 4
        points = np.repeat(eight.mean(1, keepdims=True), 76, 1)
        points[:, ASKED], points[:, [60, 74]] = eight[:, :6], eight[:, 6:]
        trace = Trace(
            whole("at") / 1000, whole("cells") / 2, whole("beside") / 2,
            whole("seen") / 1000, points, kept["rises"].astype(float), float(kept["light"]),
        )
        return trace, float(kept["pulse"]), float(kept["breathing"])


@pytest.mark.parametrize("name", ["5563_before", "5044_after"])
def test_pulse_and_breathing_agree_with_the_sensor(name: str) -> None:
    """One at rest under a lamp that trembles, with 53 beats a minute, and one after some
    squats, with 95."""

    trace, beats, breaths = excerpt(name)
    said = read(trace)
    assert isinstance(said.rate, Value) and isinstance(said.breathing, Value)
    assert said.rate.value == pytest.approx(beats, abs=1.5)
    assert said.breathing.value == pytest.approx(breaths, abs=0.5)


def test_of_somebody_who_cannot_be_read_nothing_is_said() -> None:
    trace, beats, _ = excerpt("9118_after")
    assert beats > 40  # the sensor on the finger did read them
    assert isinstance(read(trace).rate, Nothing)


def test_the_same_minute_with_a_nod_in_it_is_refused() -> None:
    """The points of a real face tremble. Added to that, four pixels up and down in time."""

    trace, beats, _ = excerpt("5044_after")
    nod = 4 * np.sin(2 * np.pi * beats / 60 * trace.seen)
    points = trace.points + np.stack([0 * nod, nod], 1)[:, None]
    assert read(replace(trace, points=points)).rate == Nothing("you moved")


def test_what_a_camera_adds_to_skin_and_wall_alike_is_told_from_a_heart() -> None:
    """The same minute as if the camera had a rhythm of its own, 114 times a minute."""

    trace, _, _ = excerpt("9118_after")
    tone = 1 + 0.004 * np.sin(2 * np.pi * 1.9 * trace.times)[:, None, None] * [0.2, 1.0, 0.6]
    filmed = replace(trace, cells=trace.cells * tone, beside=trace.beside * tone)
    signal = pulse.wave(evenly(filmed.times, filmed.cells))
    found = pulse.rate(signal)
    assert found.per_minute == pytest.approx(114, abs=1) and found.sure > 0.9
    assert pulse.beats_beside(signal, evenly(filmed.times, filmed.beside), found)
    assert not pulse.beats_beside(signal, evenly(trace.times, trace.beside), found)
    assert isinstance(read(filmed).rate, Nothing)


def test_there_is_no_picture_in_them_and_they_are_small() -> None:
    files = sorted(FOLDER.glob("*.npz"))
    assert [file.stem for file in files] == ["5044_after", "5563_before", "9118_after"]
    assert sum(file.stat().st_size for file in files) < 400_000
    for file in files:
        with np.load(file) as kept:
            assert all(kept[key].ndim <= 3 and max(kept[key].shape, default=0) < 1000 for key in kept)
            assert kept["cells_then"].shape[1:] == (58, 3) and kept["points_then"].shape[1:] == (8, 2)
