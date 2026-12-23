"""Hold what the camera reads against people whose heart and breath were measured.

    python -m cortex.scripts.qualify_camera VIDEOS     the table, from public videos
    python -m cortex.scripts.qualify_camera --files     which videos these are
    python -m cortex.scripts.qualify_camera --cost VIDEO     what it costs on this Mac
    python -m cortex.scripts.qualify_camera --live     ten looks beside a pulse oximeter
    python -m cortex.scripts.qualify_camera --power     what the camera itself draws

The first ends with 1 if one of the marks is missed. The first three open no camera: their
pictures come from files, and go through the same code as in the app from there on. The last
two open the camera of this Mac. They say so, and ask before they do.

Reading videos needs PyAV, which is no part of Cortex:
``uv run --project cortex --with av python -m cortex.scripts.qualify_camera VIDEOS``.
Where the videos come from is written in ``docs/research/camera-qualification.md``.
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from cortex.application.clock import SYSTEM_CLOCK
from cortex.services.camera import Camera, Nothing, Reading, Refused, Value
from cortex.services.camera.breath import Breath
from cortex.services.camera.chest import FASTEST, SLOWEST
from cortex.services.camera.chest import FS as FIFTHS
from cortex.services.camera.frames import Cut, Frame, cut
from cortex.services.camera.rates import Rates
from cortex.services.camera.reading import (
    BREATHING_NEEDS,
    PULSE_NEEDS,
    Trace,
    rate_of_breathing,
    rate_of_pulse,
)
from cortex.services.camera.verbs import PULSE_EVERY, PULSE_OF
from cortex.services.camera.waves import Array, power

LONG = (40, 60, 90)
"""Seconds of a look. The marks are set at sixty."""
APART = 10.0
"""Seconds from the beginning of one look into a recording to the next."""
RIGHT, RIGHT_BREATHING = 5.0, 2.0
"""A minute. A rate that is further from the truth is wrong."""

SET_BY = frozenset(
    "1305 1601 1610 1981 2246 2446 2462 2823 3571 3735 3783 4482 4519 4936 5044 5526 5563 "
    "5719 5904 5921 5928 6340 6731 7176 7456 7519 7539 7568 7793 7983 8009 9115 9118 9309 "
    "9833 9980".split()
)
"""The people of MCD-rPPG with whose videos the numbers in the code were chosen. They cannot
judge them, and are left out if they are there."""
JUDGES = (
    "1113 1287 1541 1790 2153 2323 2646 2851 3000 3194 3364 3524 3683 3906 4187 4356 4557 "
    "4754 5003 5215 5353 5550 5796 6031 6255 6420 6698 6974 7185 7412 7604 7878 8262 8490 "
    "8664 8844 9105 9286 9629 9869"
).split()
"""Those whose videos were looked at only when nothing changed any more: every fourteenth of
the others, before some squats, and every fourth of these also after them."""
AFTER = JUDGES[3::4]


@dataclass(frozen=True, slots=True)
class Mark:
    """What has to be reached at sixty seconds."""

    group: str
    published: float = 0.0
    right: float = 0.0


EVERYBODY, BREATHING, LINE = "all", "breathing", "the line of the breath"
SESSION = "the pulse before and after"
"""As the breathing screen tells it, though here nobody breathes slowly."""
MARKS = (
    Mark(EVERYBODY, published=0.80, right=0.97),
    Mark(BREATHING, right=0.90),
)
SHOWN = 0.9
"""The line counts as shown if it is there for so much of the time."""


# -- the truth: beats and breaths of a sensor on the body -----------------------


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
        return cls(step * k + first - _frame_times(frames)[0], value)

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
    said = sorted(_rhythm(sign[first:last]) for sign in signs)
    apart, rate = min(
        (said[1] - said[0], (said[0] + said[1]) / 2), (said[2] - said[1], (said[1] + said[2]) / 2)
    )
    return rate if apart < 1.5 else None


def _rhythm(x: Array) -> float:
    """How often this goes up and down in a minute, by how fast it does so and not how far.

    The blood vessels have slow waves of their own, six to ten a minute and larger than what a
    breath does. By how far they go, two signs often agree about those.
    """

    f, p = power(np.gradient(x), FIFTHS, int(600 * FIFTHS))
    inside = (f >= SLOWEST) & (f <= FASTEST)
    return 60 * float(f[inside][int(np.argmax(p[inside]))])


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


def _frame_times(path: Path) -> Array:
    told = [line.split(None, 1) for line in path.read_text().splitlines()]
    return np.array([_moment(p[1]) for p in told if len(p) == 2])


def _moment(text: str) -> float:
    return datetime.fromisoformat(text.strip()).timestamp()


def _number(text: str) -> bool:
    return re.fullmatch(r"-?\d+(\.\d+)?", text) is not None


# -- the recordings ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Recording:
    """A video, and what a sensor on the body said meanwhile."""

    name: str
    """The person and when: ``1113 before`` the squats, or ``after`` them."""
    video: Path
    sensor: Path
    frames: Path
    """When each picture was taken."""

    def truth(self) -> Truth:
        return Truth(Contact.read(self.sensor, self.frames))


def files() -> list[str]:
    """What has to be fetched, as the public set names it."""

    names = [f"{person}_{when}" for when, some in (("before", JUDGES), ("after", AFTER))
             for person in some]
    videos = [name.replace("_", "_FullHDwebcam_") for name in names]
    return (
        [f"meta/{video}.txt" for video in videos] + [f"ppg/{name}.PW" for name in names]
        + [f"video/{video}.avi" for video in videos]
    )


def recordings(folder: Path) -> list[Recording]:
    """Those that are somewhere in this folder with everything they need, less the people who
    cannot judge."""

    found = []
    for video in sorted(folder.rglob("*_FullHDwebcam_*.avi")):
        person, _, when = video.stem.split("_")
        frames = video.parent.parent / "meta" / f"{video.stem}.txt"
        sensor = video.parent.parent / "ppg" / f"{person}_{when}.PW"
        if person not in SET_BY and frames.exists() and sensor.exists():
            found.append(Recording(f"{person} {when}", video, sensor, frames))
    return found


def pictures(recording: Recording) -> Iterator[Frame]:
    """The video as the camera of a laptop would have delivered it: 640 x 480, 420v, and as
    many pictures a second as Cortex asks for. The video has thirty."""

    import av

    from cortex.services.camera.capture import PACE

    times, step = _frame_times(recording.frames), round(30 / PACE)
    with av.open(str(recording.video)) as file:
        stream = file.streams.video[0]
        stream.thread_type = "AUTO"
        lane = _filter(stream, "format=nv12")
        last = -1.0
        for k, picture in enumerate(file.decode(stream)):
            if k >= len(times):
                return
            if k % step:
                continue
            lane.push(picture)
            luma, chroma = (np.frombuffer(p, np.uint8) for p in lane.pull().planes)
            last = max(float(times[k] - times[0]), last + 1e-4)
            yield Frame(last, luma.reshape(-1, 640)[:480], chroma.reshape(-1, 640)[:240])


def _filter(stream: Any, what: str) -> Any:
    import av

    graph = av.filter.Graph()
    lane = [graph.add_buffer(template=stream)]
    for each in what.split(";"):
        name, _, options = each.partition("=")
        lane.append(graph.add(name, options))
    lane.append(graph.add("buffersink"))
    for one, other in zip(lane, lane[1:], strict=False):
        one.link_to(other)
    graph.configure()
    return graph


def what_is_left(recording: Recording, keep: Path | None) -> dict[str, Array]:
    """The traces of a recording, from the app's own code, or as they were kept."""

    kept = None if keep is None else keep / f"{recording.name.replace(' ', '.')}.npz"
    if kept is not None and kept.exists():
        with np.load(kept) as told:
            return {key: told[key] for key in told.files}
    from cortex.services.camera.faces import Faces
    from cortex.services.camera.traces import Traces

    line = Breath()
    traces, window, batch = Traces(Faces(), watcher=line), None, list[Cut]()
    for frame in pictures(recording):
        batch.append(cut(frame, window))
        if frame.at - batch[0].at >= 0.98:
            window, batch = traces.add(batch), []
    traces.add(batch)
    drawn, trace = line.points(), traces.trace()
    if trace is None:
        raise SystemExit(f"no face was found in {recording.video.name}")
    left: dict[str, Any] = {
        "times": trace.times, "cells": trace.cells.astype(np.float32),
        "beside": trace.beside.astype(np.float32), "seen": trace.seen,
        "points": trace.points.astype(np.float32), "light": np.array(trace.light),
        "rises": np.zeros(0) if trace.rises is None else trace.rises,
        "drawn_at": np.array([point.at for point in drawn]),
        "drawn": np.array([np.nan if p.height is None else p.height for p in drawn]),
    }
    if kept is not None:
        kept.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(kept, **left)
    return left


# -- the table -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Look:
    """One look into a recording, and what the sensor said about the same seconds."""

    name: str
    seconds: int
    what: str
    """``pulse``, or one of the names above."""
    said: float | None
    true: float | None
    """``None``: the sensor gave no rate that its own signs agree on."""

    @property
    def right(self) -> bool:
        within = RIGHT_BREATHING if self.what in (BREATHING, LINE) else RIGHT
        return None not in (self.said, self.true) and abs(self.said - self.true) < within  # type: ignore[operator]


def looks(job: tuple[Recording, Path | None]) -> list[Look]:
    """Every look of every length into one recording."""

    recording, keep = job
    left, truth = what_is_left(recording, keep), recording.truth()
    times = left["times"]
    signs = truth.breathing(float(times[-1]))
    made = before_and_after(recording.name, left, truth)
    for seconds in LONG:
        for begin in np.arange(np.ceil(times[0]), times[-1] - seconds, APART):
            end = begin + seconds
            trace = part(left, begin, end)
            made.append(Look(
                recording.name, seconds, "pulse", _value(rate_of_pulse(trace)),
                truth.rate(begin, end),
            ))
            if seconds >= BREATHING_NEEDS:
                true = breaths(signs, begin, seconds)
                said = _value(rate_of_breathing(trace))
                made.append(Look(recording.name, seconds, BREATHING, said, true))
                said = rate_of_the_line(left["drawn_at"], left["drawn"], begin, seconds)
                made.append(Look(recording.name, seconds, LINE, said, true))
    return made


def part(left: dict[str, Array], begin: float, end: float) -> Trace:
    """What is left of the frames between these two moments."""

    times, seen = left["times"], left["seen"]
    here, near = (times >= begin) & (times <= end), (seen >= begin) & (seen <= end)
    first = max(0, int((begin - seen[0]) * FIFTHS))
    rises = left["rises"][first : first + int((end - begin) * FIFTHS)]
    return Trace(
        times[here], left["cells"][here].astype(float), left["beside"][here].astype(float),
        seen[near], left["points"][near], rises if len(rises) else None, float(left["light"]),
    )


def before_and_after(name: str, left: dict[str, Array], truth: Truth) -> list[Look]:
    """The whole recording as if somebody had breathed along: two values, or none."""

    first, last = float(left["times"][0]), float(left["times"][-1])
    rates, when = Rates(), dict[int, tuple[float, float]]()
    readings = []
    for end in np.arange(first + PULSE_NEEDS, last, PULSE_EVERY):
        begin = max(first, float(end) - PULSE_OF)
        readings.append(rate_of_pulse(part(left, begin, float(end)), breathing_slowly=True))
        when[id(readings[-1])] = begin, float(end)
        rates.add(begin, float(end), readings[-1])
    told = rates.before_and_after()
    if isinstance(told[0], Nothing):
        return [Look(name, 60, SESSION, None, truth.rate(first, last))] * 2
    return [Look(name, 60, SESSION, _value(said), truth.rate(*when[id(said)])) for said in told]


def rate_of_the_line(at: Array, drawn: Array, begin: float, long: float) -> float | None:
    """How often the line goes up and down in these seconds, if it is there."""

    here = (at >= begin) & (at < begin + long)
    seen = here & np.isfinite(drawn)
    if seen.sum() < SHOWN * max(1, here.sum()):
        return None
    even = np.interp(np.arange(begin, begin + long, 1 / FIFTHS), at[seen], drawn[seen])
    return _rhythm(even)


def _value(said: Any) -> float | None:
    return said.value if isinstance(said, Value) else None


@dataclass(frozen=True, slots=True)
class Row:
    looks: int
    published: float
    right: float | None
    """Of those that were published."""


def row(some: Sequence[Look]) -> Row | None:
    some = [look for look in some if look.true is not None]
    if not some:
        return None
    said = [look for look in some if look.said is not None]
    right = sum(look.right for look in said) / len(said) if said else None
    return Row(len(some), len(said) / len(some), right)


def table(all_: Sequence[Look]) -> dict[str, dict[int, Row | None]]:
    """A line for each group, with a cell for each length."""

    groups: dict[str, Callable[[Look], bool]] = {
        "at rest": lambda look: look.what == "pulse" and look.name.endswith("before"),
        "after some squats": lambda look: look.what == "pulse" and look.name.endswith("after"),
        EVERYBODY: lambda look: look.what == "pulse",
        BREATHING: lambda look: look.what == BREATHING,
        LINE: lambda look: look.what == LINE,
        SESSION: lambda look: look.what == SESSION,
    }
    return {
        group: {
            long: row([look for look in all_ if look.seconds == long and belongs(look)])
            for long in LONG
        }
        for group, belongs in groups.items()
    }


def missed(lines: dict[str, dict[int, Row | None]]) -> list[str]:
    """The marks that were not reached. What cannot be judged was not reached."""

    told = []
    for mark in MARKS:
        found = lines.get(mark.group, {}).get(60)
        if found is None:
            told.append(f"{mark.group}: there are no recordings to judge it by")
            continue
        if found.published < mark.published:
            told.append(f"{mark.group}: {found.published:.2f} published, not {mark.published:.2f}")
        if mark.right and (found.right is None or found.right < mark.right):
            share = "none" if found.right is None else f"{found.right:.3f}"
            told.append(f"{mark.group}: {share} of these right, not {mark.right:.2f}")
    return told


def as_text(lines: dict[str, dict[int, Row | None]]) -> str:
    """For a page of Markdown: published / of these right."""

    def cell(found: Row | None) -> str:
        if found is None:
            return "-"
        right = "-" if found.right is None else f"{found.right:.3f}"
        return f"{found.published:.2f} / {right}"

    head = "| published / of these right | looks of 60 s | " + " | ".join(f"{n} s" for n in LONG)
    text = [head + " |", "| --- | ---: |" + " ---: |" * len(LONG)]
    for group, line in lines.items():
        sixty = line.get(60)
        count = sixty.looks if sixty else 0
        text.append(f"| {group} | {count} | " + " | ".join(cell(line[n]) for n in LONG) + " |")
    return "\n".join(text)


def qualify(folder: Path, keep: Path | None, workers: int) -> int:
    found = recordings(folder)
    if not found:
        print(f"There are no recordings in {folder}.")
        return 1
    print(f"{len(found)} recordings. Each takes ten to thirty seconds the first time.", flush=True)
    all_: list[Look] = []
    with ProcessPoolExecutor(workers) as pool:
        for some in pool.map(looks, [(each, keep) for each in found]):
            all_ += some
            print(".", end="", flush=True)
    lines = table(all_)
    print("\n\n" + as_text(lines) + "\n\n" + about_the_pulse(all_))
    told = missed(lines)
    print("\n" + ("\n".join(f"MISSED  {each}" for each in told) or "All marks are reached."))
    return 1 if told else 0


def about_the_pulse(all_: Sequence[Look]) -> str:
    """What the table does not tell of the looks of sixty seconds."""

    some = [look for look in all_ if look.what == "pulse" and look.seconds == 60]
    without = [look for look in some if look.true is None]
    told = [
        f"{len(without)} more looks of 60 s were left out, for the sensor on the finger gave no "
        f"rate that its own signs agree on. {sum(look.said is not None for look in without)} of "
        "them would have been published."
    ]
    each = {
        name: row([look for look in some if look.name == name])
        for name in sorted({look.name for look in some})
    }
    silent = [name for name, found in each.items() if found and not found.published]
    told.append(f"Nothing was ever read of {len(silent)} of {len(each)} recordings.")
    apart = np.array([
        look.said - look.true for look in some if look.said is not None and look.true is not None
    ])
    if len(apart):
        far = np.abs(apart)
        told.append(
            f"The published rates are {far.mean():.1f} a minute wrong, {apart.mean():+.1f} on "
            f"average, 95 of 100 by less than {np.percentile(far, 95):.1f}, the worst by "
            f"{far.max():.0f}."
        )
    return "\n".join(told)


# -- what it costs --------------------------------------------------------------------


class Meter:
    """The energy of this process, and of the parts of the chip, between two moments.

    macOS counts both by itself and tells them to anybody: for a process with
    ``proc_pid_rusage``, for the chip with the counters called "Energy Model".
    """

    def __init__(self) -> None:
        self._chip = _Chip()

    def __enter__(self) -> Meter:
        self._chip.since()
        self._begin, self._used = time.perf_counter(), _usage()
        return self

    def __exit__(self, *_: object) -> None:
        used = _usage()
        self.seconds = time.perf_counter() - self._begin
        spent = {key: used[key] - self._used[key] for key in used}
        self.processor = spent["energy_nj"] * 1e-9
        """Joules, of this process."""
        self.share = (spent["user_time"] + spent["system_time"]) * _tick() / self.seconds
        """Of one core."""
        self.wakes = (spent["pkg_idle_wkups"] + spent["interrupt_wkups"]) / self.seconds
        self.chip = self._chip.since()
        """Joules, of every part of the chip and all programs."""
        self.engine = sum(joules for part, joules in self.chip.items() if part.startswith("ANE"))
        self.load = os.getloadavg()[0]

    @property
    def joules(self) -> float:
        return self.processor + self.engine


_USED = (
    "user_time system_time pkg_idle_wkups interrupt_wkups pageins wired_size resident_size "
    "phys_footprint proc_start_abstime proc_exit_abstime child_user_time child_system_time "
    "child_pkg_idle_wkups child_interrupt_wkups child_pageins child_elapsed_abstime "
    "diskio_bytesread diskio_byteswritten qos_default qos_maintenance qos_background "
    "qos_utility qos_legacy qos_user_initiated qos_user_interactive billed_system_time "
    "serviced_system_time logical_writes lifetime_max_phys_footprint instructions cycles "
    "billed_energy serviced_energy interval_max_phys_footprint runnable_time flags user_ptime "
    "system_ptime pinstructions pcycles energy_nj penergy_nj"
).split()


def _usage() -> dict[str, int]:
    """``rusage_info_v6`` of this process."""

    room = (ctypes.c_uint64 * 80)()
    library = ctypes.CDLL("/usr/lib/libproc.dylib")
    if library.proc_pid_rusage(os.getpid(), 6, ctypes.byref(room)):
        raise SystemExit("macOS does not say how much energy this takes. It needs macOS 13.")
    # The first two numbers are the identifier of the program.
    return dict(zip(_USED, room[2:], strict=False))


def _tick() -> float:
    """Seconds in one unit of processor time."""

    numbers = (ctypes.c_uint32 * 2)()
    ctypes.CDLL(None).mach_timebase_info(ctypes.byref(numbers))
    return float(numbers[0]) / float(numbers[1]) * 1e-9


class _Chip:
    """The counters of the chip, through ``libIOReport``."""

    _UNITS = {"mJ": 1e-3, "uJ": 1e-6, "nJ": 1e-9}

    def __init__(self) -> None:
        import Foundation  # noqa: F401 - so that dictionaries of macOS are Python's
        import objc

        def python(at: int) -> Any:
            return objc.objc_object(c_void_p=at)

        self._python = python
        self._address = objc.pyobjc_id
        report = self._report = ctypes.CDLL("/usr/lib/libIOReport.dylib")
        core = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        pointer, number = ctypes.c_void_p, ctypes.c_uint64
        for library, name, gives, takes in (
            (core, "CFStringCreateWithCString", pointer, [pointer, ctypes.c_char_p, ctypes.c_uint32]),
            (core, "CFDictionaryCreateMutableCopy", pointer, [pointer, ctypes.c_long, pointer]),
            (core, "CFRelease", None, [pointer]),
            (report, "IOReportCopyChannelsInGroup", pointer, [pointer, pointer, *[number] * 3]),
            (report, "IOReportCreateSubscription", pointer,
             [pointer, pointer, ctypes.POINTER(pointer), number, pointer]),
            (report, "IOReportCreateSamples", pointer, [pointer] * 3),
            (report, "IOReportCreateSamplesDelta", pointer, [pointer] * 3),
            (report, "IOReportSimpleGetIntegerValue", ctypes.c_int64, [pointer, pointer]),
            (report, "IOReportChannelGetChannelName", pointer, [pointer]),
            (report, "IOReportChannelGetUnitLabel", pointer, [pointer]),
        ):
            function = getattr(library, name)
            function.restype, function.argtypes = gives, takes
        self._release = core.CFRelease
        group = core.CFStringCreateWithCString(None, b"Energy Model", 0x08000100)
        listed = report.IOReportCopyChannelsInGroup(group, None, 0, 0, 0)
        if not listed:
            raise SystemExit("this Mac does not count the energy of its parts")
        self._parts = core.CFDictionaryCreateMutableCopy(None, 0, listed)
        self._asked = report.IOReportCreateSubscription(
            None, self._parts, ctypes.byref(pointer()), 0, None
        )
        self._last = report.IOReportCreateSamples(self._asked, self._parts, None)

    def since(self) -> dict[str, float]:
        """Joules of each part since the last call."""

        report = self._report
        now = report.IOReportCreateSamples(self._asked, self._parts, None)
        between = report.IOReportCreateSamplesDelta(self._last, now, None)
        self._release(self._last)
        self._last = now
        spent: dict[str, float] = {}
        for each in self._python(between)["IOReportChannels"]:
            part = self._address(each)
            unit = str(self._python(report.IOReportChannelGetUnitLabel(part))).strip()
            name = str(self._python(report.IOReportChannelGetChannelName(part)))
            joules = report.IOReportSimpleGetIntegerValue(part, None) * self._UNITS.get(unit, 0.0)
            spent[name] = spent.get(name, 0.0) + joules
        self._release(between)
        return spent


class _FromAFile:
    """A camera that shows pictures of a file at their own pace, forwards and backwards."""

    def __init__(self, shown: Sequence[Frame], now: Callable[[], float]) -> None:
        self._shown, self._now = shown, now
        self._enough = threading.Event()

    def prepare(self, enough: threading.Event) -> None:
        pass

    def start(self, deliver: Callable[[Frame], None]) -> None:
        threading.Thread(target=self._run, args=(deliver,), daemon=True).start()

    def trouble(self) -> None:
        return None

    def stop(self) -> None:
        self._enough.set()

    def _run(self, deliver: Callable[[Frame], None]) -> None:
        from cortex.services.camera.capture import PACE

        there, back = list(range(len(self._shown))), list(range(len(self._shown) - 2, 0, -1))
        order, begun, k = there + back, self._now(), 0
        while not self._enough.wait(max(0.0, begun + k / PACE - self._now())):
            shown = self._shown[order[k % len(order)]]
            deliver(Frame(begun + k / PACE, shown.luma, shown.chroma))
            k += 1


async def cost(video: Path, seconds: float) -> None:
    """What the three uses cost, with pictures from a file and without a camera."""

    from cortex.services.camera.camera import OfThisMac

    of_a_set = [each for each in recordings(video.parent.parent) if each.video.samefile(video)]
    if not of_a_set:
        raise SystemExit(f"{video} is none of the recordings that --files names")
    shown = []
    for frame in pictures(of_a_set[0]):
        shown.append(Frame(frame.at, frame.luma.copy(), frame.chroma.copy()))
        if len(shown) == 150:
            break

    class Mac(OfThisMac):
        def device(self, chosen: str | None, now: Callable[[], float]) -> Any:
            return _FromAFile(shown, now)

    camera, meter = Camera(_Willing(), SYSTEM_CLOCK, hardware=Mac()), Meter()

    def tell(what: str, times: int = 1) -> None:
        each = meter.joules / times
        print(
            f"{what:26s} {meter.seconds / times:5.1f} s  {each:7.3f} J  "
            f"{meter.joules / meter.seconds * 1000:5.0f} mW "
            f"({meter.engine / meter.seconds * 1000:.0f} of it the Neural Engine)  "
            f"{meter.share * 100:4.1f} % of a core  {meter.wakes:4.0f} wake-ups a second  "
            f"load {meter.load:.0f}",
            flush=True,
        )

    with meter:
        await camera.there()
    tell("there, the first time")
    with meter:
        for _ in range(10):
            await camera.there()
    tell("there, after that", 10)
    with meter:
        await camera.look(seconds)
    tell("look")
    with meter:
        await camera.follow(lambda _: None, seconds)
    tell("follow")


class _Willing:
    """There is no camera, so there is nothing against it."""

    def paused(self) -> bool:
        return False

    locked = lid_closed = on_a_call = in_use = saving_power = too_warm = paused

    def battery(self) -> None:
        return None

    def permission(self) -> Any:
        return "granted"


# -- with the camera of this Mac ----------------------------------------------------------


def agreed(what: str, ask: Callable[[str], str]) -> bool:
    """Say that the camera is about to be opened, and wait for the word ``yes``."""

    print(what)
    return ask("Open the camera of this Mac now? Type yes: ").strip().lower() == "yes"


def of_this_mac() -> Camera:
    from cortex.libs.utils import this_mac
    from cortex.services.camera.mac import ThisMac

    return Camera(ThisMac(lambda: False, this_mac.ThisMac().microphone_in_use), SYSTEM_CLOCK)


@dataclass(frozen=True, slots=True)
class Beside:
    """A look, and what another instrument showed meanwhile."""

    said: Reading
    shown: float | None


async def live(times: int, ask: Callable[[str], str], camera: Callable[[], Camera]) -> int:
    """Looks of a minute beside a pulse oximeter or a watch."""

    if not agreed(
        f"This opens the camera {times} times for a minute each, and the green light is on "
        "meanwhile.\nPut a pulse oximeter on a finger, or a watch on, that shows the pulse. "
        "Sit as you always do.\nLook at the number in the middle of each minute, and type it "
        "in afterwards. Nothing is kept: copy the table if you need it.",
        ask,
    ):
        print("The camera was not opened.")
        return 1
    owner, beside = camera(), list[Beside]()
    for number in range(1, times + 1):
        print(f"\nLook {number} of {times}. It takes a minute.", flush=True)
        earlier = [rate for each in beside if (rate := _value(each.said.rate)) is not None]
        try:
            said = await owner.look(earlier=earlier[-10:])
        except Refused as refused:
            print(refused.why)
            continue
        told = ask("What did the other one show? (a number, or nothing) ").strip()
        beside.append(Beside(said, float(told) if _number(told) else None))
    print("\n" + as_a_list(beside))
    return 0


def as_a_list(beside: Sequence[Beside]) -> str:
    """The looks one by one, and what they say together."""

    def words(said: Any, more: str = "") -> str:
        if isinstance(said, Value):
            return f"{said.value:5.1f} ({said.sure:.2f}{more})"
        return str(said.why)

    lines = [f"{'pulse (how sure)':26s} {'the other':>10s} {'apart':>7s}   breathing (how sure)"]
    apart: list[float] = []
    for each in beside:
        rate = _value(each.said.rate)
        far = "" if rate is None or each.shown is None else f"{rate - each.shown:+.1f}"
        if rate is not None and each.shown is not None:
            apart.append(rate - each.shown)
        shown = "" if each.shown is None else f"{each.shown:.0f}"
        pulse = words(each.said.rate, "" if each.said.witnessed else ", first")
        lines.append(f"{pulse:26s} {shown:>10s} {far:>7s}   {words(each.said.breathing)}")
    rates = [_value(each.said.rate) for each in beside]
    read = [rate for rate in rates if rate is not None]
    lines.append(f"\n{len(read)} of {len(beside)} looks gave a rate.")
    if apart:
        near = sum(abs(each) < RIGHT for each in apart)
        lines.append(
            f"{near} of {len(apart)} were within {RIGHT:.0f} of the other instrument, and "
            f"{statistics.mean(apart):+.1f} away on average."
        )
    in_a_row = zip(rates, rates[1:], rates[2:], strict=False)
    if any(None not in three and max(three) - min(three) <= 0.3 for three in in_a_row):  # type: ignore[type-var, operator]
        lines.append(
            "Three looks in a row gave the same rate to a third of a beat. No heart does that: "
            "this camera has a rhythm of its own, and that has to be looked into."
        )
    return "\n".join(lines)


def _now() -> float:
    return SYSTEM_CLOCK.continuous_ns() / 1e9


def system_load() -> float | None:
    """What the whole Mac draws, in watts, as the battery's own electronics measure it."""

    told = subprocess.run(
        ["/usr/sbin/ioreg", "-rn", "AppleSmartBattery", "-d", "1"],
        capture_output=True, text=True, timeout=10, check=False,
    ).stdout
    found = re.search(r'"SystemLoad"=(\d+)', told)
    return int(found.group(1)) / 1000 if found else None


def camera_power(rounds: int, seconds: float, ask: Callable[[str], str]) -> int:
    """The camera off and on by turns, at two paces, and what the whole Mac draws."""

    if not agreed(
        f"This opens the camera {2 * rounds} times for {seconds:.0f} seconds each, and the "
        "green light is on meanwhile.\nPull the plug, set the brightness of the display to a "
        "fixed value, close what you can, and leave the Mac alone until it is through "
        f"({4 * rounds * (seconds + 5) / 60:.0f} minutes).",
        ask,
    ):
        print("The camera was not opened.")
        return 1
    if system_load() is None:
        print("This Mac has no battery that could measure it.")
        return 1
    from cortex.services.camera.capture import Capture
    from cortex.services.camera.session import Session

    chip, drawn = _Chip(), dict[str, list[float]]()
    for _ in range(rounds):
        for name, pace in (("off", None), ("30 a second", 30), ("off", None), ("15 a second", 15)):
            session, frames = None, [0]
            if pace is not None:
                def count(_: Frame, frames: list[int] = frames) -> None:
                    frames[0] += 1

                session = Session(
                    Capture(None, _now, pace), count, longest=seconds + 10, clock=_now
                )
                session.open()
            time.sleep(4)
            chip.since()
            watts = []
            for _ in range(int(seconds)):
                time.sleep(1)
                watts.append(system_load() or 0.0)
            parts = chip.since()
            if session is not None and not session.close(2.0):
                print("The camera was not released.")
                return 1
            if session is not None and session.lost is not None:
                print(f"The camera was lost: {session.lost}")
                return 1
            drawn.setdefault(name, []).append(statistics.mean(watts))
            shown = {k: round(v / seconds, 2) for k, v in parts.items() if k in _PARTS}
            print(f"{name:12s} {drawn[name][-1]:6.2f} W  {frames[0]:5d} pictures  {shown}", flush=True)
    idle = statistics.mean(drawn["off"])
    for name in ("30 a second", "15 a second"):
        more = [each - idle for each in drawn[name]]
        print(f"{name} costs {statistics.mean(more):.2f} W more, by round "
              + ", ".join(f"{each:.2f}" for each in more))
    return 0


_PARTS = ("ISP", "DRAM", "CPU Energy", "ANE0", "DCS")


# -- the command ------------------------------------------------------------------------------


def main(
    argv: Sequence[str] | None = None,
    *,
    ask: Callable[[str], str] = input,
    camera: Callable[[], Camera] = of_this_mac,
) -> int:
    parser = argparse.ArgumentParser(
        prog="qualify_camera", description=(__doc__ or "").split("\n\n")[0],
        epilog="docs/research/camera-qualification.md says where the videos come from.",
    )
    parser.add_argument("videos", nargs="?", type=Path, help="a folder with the public videos")
    parser.add_argument("--files", action="store_true", help="name the files of the public set")
    parser.add_argument("--keep", type=Path, help="a folder for what is left of each video, so "
                        "that the next run is faster")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--cost", type=Path, metavar="VIDEO", help="measure the energy. No camera")
    parser.add_argument("--seconds", type=float, default=60.0, help="for --cost and --power")
    parser.add_argument("--live", action="store_true", help="opens the camera, and asks before")
    parser.add_argument("--power", action="store_true", help="opens the camera, and asks before")
    parser.add_argument("--times", type=int, default=10, help="looks for --live")
    parser.add_argument("--rounds", type=int, default=4, help="for --power")
    options = parser.parse_args(argv)
    if options.files:
        print("\n".join(files()))
        return 0
    if options.live:
        return asyncio.run(live(options.times, ask, camera))
    if options.power:
        return camera_power(options.rounds, options.seconds, ask)
    if options.cost:
        asyncio.run(cost(options.cost, options.seconds))
        return 0
    if options.videos is None:
        parser.print_help()
        return 1
    return qualify(options.videos, options.keep, options.workers)


if __name__ == "__main__":
    sys.exit(main())
