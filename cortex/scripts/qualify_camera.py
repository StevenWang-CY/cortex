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
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from cortex.application.clock import SYSTEM_CLOCK
from cortex.scripts.camera_trial.cost import cost
from cortex.scripts.camera_trial.finger import FIFTHS, Truth, breaths, rhythm
from cortex.scripts.camera_trial.live import Ask, camera_power, live, now
from cortex.scripts.camera_trial.videos import Recording, part, recordings, what_is_left
from cortex.services.camera import Camera, Nothing, Value
from cortex.services.camera.camera import Hardware, OfThisMac
from cortex.services.camera.rates import Rates
from cortex.services.camera.reading import (
    BREATHING_NEEDS,
    PULSE_NEEDS,
    rate_of_breathing,
    rate_of_pulse,
)
from cortex.services.camera.verbs import PULSE_EVERY, PULSE_OF
from cortex.services.camera.waves import Array

LONG = (40, 60, 90)
"""Seconds of a look. The marks are set at sixty."""
APART = 10.0
"""Seconds from the beginning of one look into a recording to the next."""
RIGHT, RIGHT_BREATHING = 5.0, 2.0
"""A minute. A rate that is further from the truth is wrong."""

SEEN = frozenset(
    "1020 1091 1113 1287 1305 1513 1541 1581 1601 1609 1610 1785 1790 1981 2153 2246 "
    "2323 2446 2462 2508 2638 2646 2755 2823 2851 3000 3133 3142 3194 3245 3345 3364 "
    "3375 3385 3524 3571 3683 3732 3735 3783 3797 3906 4179 4187 4356 4397 4479 4482 "
    "4488 4493 4519 4557 4754 4929 4932 4936 5003 5044 5207 5215 5353 5526 5550 5563 "
    "5587 5719 5796 5904 5921 5928 6031 6097 6137 6255 6281 6329 6340 6368 6397 6420 "
    "6503 6698 6731 6974 7176 7185 7412 7456 7519 7539 7568 7570 7604 7736 7793 7878 "
    "7983 8009 8262 8432 8490 8603 8664 8844 9039 9105 9115 9118 9286 9309 9629 9720 "
    "9833 9869 9891 9980".split()
)
"""The people of MCD-rPPG with whose videos the numbers in the code were chosen or tried. They
cannot judge them, and are left out if they are there."""
JUDGES = (
    "1024 1149 1838 1973 2003 2802 2818 2964 2967 3016 3394 3465 3508 3581 3833 4295 "
    "4311 4698 4704 4822 4952 5138 5223 5237 6411 6425 6678 6880 6993 7576 7596 7997 "
    "8290 8331 8364 8370 8541 9425 9464 9938"
).split()
"""Those whose videos were looked at only when nothing changed any more: drawn by lot from the
others, before some squats, and a quarter of them, also by lot, after them as well."""
AFTER = "3465 4295 4704 6880 6993 7997 8290 8370 9425 9464".split()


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


def files() -> list[str]:
    """What has to be fetched, as the public set names it."""

    names = [f"{person}_{when}" for when, some in (("before", JUDGES), ("after", AFTER))
             for person in some]
    videos = [name.replace("_", "_FullHDwebcam_") for name in names]
    return (
        [f"meta/{video}.txt" for video in videos] + [f"ppg/{name}.PW" for name in names]
        + [f"video/{video}.avi" for video in videos]
    )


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
    return rhythm(even)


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
    found = recordings(folder, SEEN)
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


# -- the command ------------------------------------------------------------------------------


def of_this_mac(hardware: Hardware) -> Camera:
    from cortex.libs.utils import this_mac
    from cortex.services.camera.mac import FactsOfThisMac

    facts = FactsOfThisMac(lambda: False, this_mac.ThisMac().microphone_in_use)
    return Camera(facts, SYSTEM_CLOCK, hardware=hardware)


def main(
    argv: Sequence[str] | None = None,
    *,
    ask: Ask = input,
    camera: Callable[[Hardware], Camera] = of_this_mac,
    mac: Hardware | None = None,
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
    parser.add_argument("--seconds", type=float, default=60.0, help="of each use, for --cost")
    parser.add_argument("--live", action="store_true", help="opens the camera, and asks before")
    parser.add_argument("--times", type=int, default=10, help="looks for --live")
    parser.add_argument("--power", action="store_true", help="opens the camera, and asks before")
    parser.add_argument("--rounds", type=int, default=2, help="for --power")
    parser.add_argument("--minutes", type=int, default=3, help="that count each time, for --power")
    options = parser.parse_args(argv)
    hardware = mac or OfThisMac()
    if options.files:
        print("\n".join(files()))
        return 0
    if options.live:
        return asyncio.run(live(options.times, ask, camera, hardware))
    if options.power:
        return camera_power(options.rounds, options.minutes, ask, _at_a_pace)
    if options.cost:
        asyncio.run(cost(options.cost, options.seconds))
        return 0
    if options.videos is None:
        parser.print_help()
        return 1
    return qualify(options.videos, options.keep, options.workers)


def _at_a_pace(pace: int) -> Any:
    from cortex.services.camera.capture import Capture

    return Capture(None, now, pace)


if __name__ == "__main__":
    sys.exit(main())
