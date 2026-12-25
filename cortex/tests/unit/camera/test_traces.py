"""From drawn pictures to what is left of them, whatever the camera does to their order."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable
from typing import Any

import numpy as np
import pytest

from cortex.services.camera.answers import Nothing, Reading, Value
from cortex.services.camera.boxes import Box
from cortex.services.camera.frames import SIDE, Frame, Ring, Window
from cortex.services.camera.traces import Traces
from cortex.tests.unit.camera.double import PACE, WIDE, Person, SkinFinder, Studio, somebody
from cortex.tests.unit.camera.signals import beats


def run(
    traces: Traces,
    picture: Callable[[float, int], tuple[np.ndarray, np.ndarray]],
    stamps: Iterable[float],
    batch: int = 15,
) -> list[Window | None]:
    """The way of the frames in the app, without the waiting."""

    ring, windows = Ring(), list[Window | None]()
    for k, at in enumerate(stamps):
        ring.put(Frame(at, *picture(at, k)))
        if k % batch == batch - 1:
            ring.window = traces.add(ring.take(0.0, 0.0))
            windows.append(ring.window)
    windows.append(traces.add(ring.take(0.0, 0.0)))
    return windows


def even(seconds: float, begin: float = 1000.0) -> list[float]:
    return [begin + k / PACE for k in range(round(seconds * PACE))]


@pytest.fixture(scope="module")
def look() -> Traces:
    """Somebody with a pulse of 72 and 15 breaths a minute, drawn for a minute."""

    t = np.arange(0, 61, 1 / PACE)
    heart = beats(t, 72, seed=1, drift=4.0)
    person = Person(
        heart=lambda at: float(np.interp(at - 1000, t, heart)),
        chest=lambda at: 2.0 * float(np.sin(2 * np.pi * 0.25 * (at - 1000))),
    )
    traces = Traces(SkinFinder(tremble=0.4))
    run(traces, Studio(person).picture, even(60))
    return traces


def test_from_pictures_to_two_numbers(look: Traces) -> None:
    said = look.reading()
    assert isinstance(said.rate, Value) and isinstance(said.breathing, Value)
    assert said.rate.value == pytest.approx(72, abs=1.5)
    assert said.breathing.value == pytest.approx(15, abs=0.5)


def test_what_is_left_is_no_picture_and_no_face(look: Traces) -> None:
    left = look.trace()
    assert left is not None and left.rises is not None
    assert left.cells.shape[1:] == (58, 3) and left.beside.shape[1:] == (12, 3)
    assert left.head.shape[1:] == (3,)  # where it is, and how wide
    assert left.head[0] == pytest.approx([320, 190, 170], abs=30)
    assert left.rises.ndim == 1
    # Of the frames themselves only those wait whose colours are not read yet, and the points
    # of the face are there for no longer than a frame needs them.
    assert len(look._waiting) <= 0.5 * PACE + 4
    assert len(look._now.points) <= (0.5 + 1.8 + 1.0) * 6 + 2


def test_in_the_whole_memory_of_a_long_use_there_is_no_shape_of_a_face_that_is_old() -> None:
    """Whatever it is called: nothing with 76 points in it that is older than a few seconds."""

    traces = Traces(SkinFinder(tremble=0.4), keep=60.0)
    run(traces, somebody(), even(40), batch=3)
    held = [
        each for each in vars(traces).values()
        for each in ([each] if not dataclasses.is_dataclass(each) else
                     [getattr(each, field.name) for field in dataclasses.fields(each)])
    ]
    shapes = [
        np.shape(one) for some in held if isinstance(some, list | tuple) for one in some
        if isinstance(one, np.ndarray)
    ]
    assert len(shapes) > 600
    assert sum(76 in shape for shape in shapes) <= 20


@pytest.mark.parametrize("batch", [3, 22])
def test_the_size_of_the_batches_leaves_no_trace(batch: int) -> None:
    person = Person(where=lambda t: (320.0 + 6 * np.sin(t), 190.0 + 4 * np.cos(1.3 * t)))
    picture = Studio(person).picture
    one, other = Traces(SkinFinder(tremble=0.3)), Traces(SkinFinder(tremble=0.3))
    run(one, picture, even(8))
    run(other, picture, even(8), batch=batch)
    a, b = one.trace(), other.trace()
    assert a is not None and b is not None
    n = min(len(a.times), len(b.times))
    assert n > 100
    assert np.array_equal(a.times[:n], b.times[:n])
    assert a.cells[:n] == pytest.approx(b.cells[:n], abs=1e-9)


def test_frames_that_come_late_or_twice_are_left_out() -> None:
    stamps = even(6)
    stamps[30], stamps[31] = stamps[31], stamps[30]
    stamps[60] = stamps[59]
    traces = Traces(SkinFinder())
    run(traces, somebody(), stamps)
    left = traces.trace()
    assert left is not None
    assert (np.diff(left.times) > 0).all()
    assert traces.frames == len(stamps) - 2


def test_frames_that_are_missing_for_some_seconds_do_no_harm_and_for_longer_it_begins_anew() -> None:
    short, long = Traces(SkinFinder()), Traces(SkinFinder())
    run(short, somebody(), even(4) + even(4, begin=1007.0))
    run(long, somebody(), even(4) + even(5, begin=1010.0))
    a, b = short.trace(), long.trace()
    assert a is not None and b is not None
    assert a.times[0] < 1001 and a.times[-1] > 1010
    assert a.seconds == pytest.approx(7.5, abs=0.3)  # what was seen, without the hole
    assert b.times[0] >= 1010.0  # the longer of the two
    assert b.seconds < 5


@pytest.mark.parametrize("jump", [-3000.0, -5.0, 3000.0])
def test_a_clock_that_is_set_costs_a_stretch_and_not_the_look(jump: float) -> None:
    stamps = even(3) + [at + jump for at in even(6, begin=1003.0)]
    traces = Traces(SkinFinder())
    run(traces, somebody(), stamps)
    left = traces.trace()
    assert left is not None
    assert (np.diff(left.times) > 0).all()
    assert left.times[-1] - left.times[0] == pytest.approx(5.5, abs=0.4)


def test_a_hand_before_the_face_for_a_moment_is_no_break() -> None:
    class Blinded(SkinFinder):
        def points(self, luma: np.ndarray, chroma: np.ndarray, box: Box) -> np.ndarray | None:
            found = super().points(luma, chroma, box)
            return None if 30 < self.asked <= 33 else found

    traces = Traces(Blinded())
    run(traces, somebody(), even(8))
    assert traces.seconds > 7


@pytest.mark.parametrize("gone", [1.2, 3.0])
def test_who_looks_away_for_a_moment_is_the_same_person_afterwards(gone: float) -> None:
    person = Person(here=lambda t: not 1004 <= t < 1004 + gone)
    traces = Traces(SkinFinder())
    windows = run(traces, Studio(person).picture, even(12))
    assert None in windows  # then whole frames are asked for, to find the face again
    left = traces.trace()
    assert left is not None and left.rises is not None
    assert left.times[0] < 1001 and left.times[-1] > 1011
    assert traces.seconds == pytest.approx(12 - gone, abs=1.6)
    # Nothing was read of a wall.
    assert not ((left.times > 1004) & (left.times < 1004 + gone)).any()
    assert left.cells.std(0).max() < 3
    # The chest is looked at where it was. What it did after the first second nobody knows.
    assert len({window.chest for window in windows if window is not None}) == 1
    assert np.isnan(left.rises[1:]).sum() == pytest.approx(5 * (gone - 0.9), abs=2)


def test_who_is_gone_for_longer_may_be_somebody_else_when_they_are_back() -> None:
    person = Person(here=lambda t: not 1004 <= t < 1011)
    traces = Traces(SkinFinder())
    run(traces, Studio(person).picture, even(20))
    left = traces.trace()
    assert left is not None and left.times[0] >= 1011
    assert traces.longest == pytest.approx(3.4, abs=0.4)
    assert traces.reading().rate == Nothing("too short")


def test_nobody_and_darkness_have_names() -> None:
    nobody = Traces(SkinFinder())
    run(nobody, Studio(Person(here=lambda t: False)).picture, even(3))
    assert nobody.trace() is None
    assert nobody.reading().rate == nobody.reading().breathing == Nothing("no face")
    dark = Traces(SkinFinder())
    run(dark, Studio(Person(here=lambda t: False, light=lambda t: 0.2)).picture, even(3))
    assert dark.reading().rate == Nothing("too dark")


class Two(SkinFinder):
    """A second face in the picture, so much as large as the first, in some of the seconds."""

    def __init__(self, share: float, begin: float = 0.0, end: float = 1e9) -> None:
        super().__init__(tremble=0.3)
        self.share, self.begin, self.end = share, begin, end
        self.now = 0.0

    def find(self, luma: np.ndarray, chroma: np.ndarray) -> list[Box]:
        first = super().find(luma, chroma)
        width = first[0].width * self.share if first else 0.0
        there = first and luma.shape[1] == WIDE and self.begin <= self.now < self.end
        return [*first, Box(500, 100, width, width)] if there else first

    def seen_by(self, picture: Callable[[float, int], Any]) -> Callable[[float, int], Any]:
        """The same pictures. With each of them time goes on."""

        def show(at: float, k: int) -> Any:
            self.now = at - 1000.0
            return picture(at, k)

        return show


def test_of_two_people_nobody_says_whose_pulse_it_is() -> None:
    beside, behind = Two(0.8), Two(0.45)  # that is still large enough to sit at this Mac
    crowd, alone = Traces(beside), Traces(behind)
    run(crowd, beside.seen_by(somebody()), even(12))
    run(alone, behind.seen_by(somebody()), even(12))
    assert crowd.crowded and not alone.crowded
    assert crowd.trace() is None and crowd.recent(60) is None
    assert crowd.reading() == Reading(Nothing("not sure"), Nothing("not sure"))
    assert alone.seconds > 11


def test_somebody_who_comes_later_is_seen_within_seconds() -> None:
    """Only a frame now and then is kept whole. That is enough for it."""

    finder, watched = Two(0.9, begin=20.0), list[bool]()

    class Watcher:
        def add(self, at: float, picture: object) -> None:
            watched.append(picture is not None)

    traces = Traces(finder, watcher=Watcher())
    run(traces, finder.seen_by(somebody()), even(40))
    assert traces.crowded and traces.recent(60) is None
    left = traces.trace()
    assert left is not None and 19 < left.times[-1] - 1000 < 26
    assert not any(watched[26 * 15 :])  # and nobody's breath is drawn either


def test_what_was_seen_before_somebody_came_or_after_they_went_counts() -> None:
    finder = Two(0.9, begin=4.0, end=14.0)
    traces = Traces(finder)
    run(traces, finder.seen_by(somebody()), even(40))
    left = traces.trace()
    assert left is not None and left.times[0] > 1013
    assert left.seconds > 24 and traces.crowded
    # It is too short, but whoever sat there all the time need not be told that.
    assert traces.reading().rate == Nothing("not sure")


def test_a_face_far_away_does_not_sit_at_this_mac() -> None:
    far = Traces(SkinFinder())
    run(far, Studio(Person(width=44.0)).picture, even(3))
    assert far.reading().rate == Nothing("no face")


def test_the_cut_out_follows_the_face_and_the_chest_stays_where_it_is() -> None:
    person = Person(where=lambda t: (250.0 + 20 * (t - 1000), 190.0))
    traces = Traces(SkinFinder())
    windows = [w for w in run(traces, Studio(person).picture, even(8)) if w is not None]
    first, last = windows[0], windows[-1]
    assert last.corner[0] - first.corner[0] > 100
    assert all(0 <= w.corner[0] <= 640 - SIDE and w.corner[0] % 8 == 0 for w in windows)
    assert {w.chest for w in windows} == {first.chest}
    left = traces.trace()
    assert left is not None
    assert left.cells.std(0).max() < 3  # it is the skin that was read all the time


def test_the_face_stays_near_the_middle_of_the_cut_out() -> None:
    """At its edge the forehead or the chin would be missing."""

    person = Person(where=lambda t: (320.0 + 90 * np.sin(0.7 * (t - 1000)), 190.0))
    draw, traces, away = Studio(person).picture, Traces(SkinFinder()), list[float]()

    def show(at: float, k: int) -> tuple[np.ndarray, np.ndarray]:
        if traces._window is not None:
            away.append(abs(person.where(at)[0] - traces._window.corner[0] - SIDE / 2))
        return draw(at, k)

    run(traces, show, even(12), batch=3)
    assert len(away) > 150 and max(away) < 45


def test_a_picture_that_ends_at_the_chin_has_no_shoulders() -> None:
    person = Person(where=lambda t: (320.0, 330.0), width=200.0)
    traces = Traces(SkinFinder())
    windows = run(traces, Studio(person).picture, even(3))
    assert windows[-1] is not None and windows[-1].chest is None
    left = traces.trace()
    assert left is not None and left.rises is None


def test_a_picture_that_is_less_high_is_no_trouble() -> None:
    """Some cameras know only wide pictures."""

    show = somebody()
    traces = Traces(SkinFinder())
    windows = run(traces, lambda t, k: (show(t, k)[0][:360], show(t, k)[1][:180]), even(4))
    assert windows[-1] is not None and windows[-1].corner[1] <= 360 - SIDE
    assert traces.seconds > 3


def test_only_the_last_minute_is_kept_of_a_long_use() -> None:
    traces = Traces(SkinFinder(), keep=5.0)
    run(traces, somebody(), even(30))
    assert traces.seconds <= 10.1
    recent = traces.recent(4.0)
    assert recent is not None and recent.seconds == pytest.approx(4.0, abs=0.1)
    assert recent.seen[0] >= recent.times[0]
    assert len(traces._now.seen) == len(traces._now.head) < 12 * 7.5


def test_whoever_sits_lower_after_a_while_is_still_seen_to_breathe() -> None:
    """The chest is looked for anew then. What it did in the hours before is not that of now."""

    person = Person(where=lambda t: (320.0, 150.0 if t < 1016 else 210.0), width=120.0)
    traces = Traces(SkinFinder(), keep=5.0)
    run(traces, Studio(person).picture, even(24))
    recent = traces.recent(4.0)
    assert recent is not None and recent.rises is not None
    assert np.isfinite(recent.rises).sum() == pytest.approx(4 * 5, abs=2)
    assert len(traces._now.chests) == 1 and len(traces._now.chests[0].rises) <= 11 * 5
