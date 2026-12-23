"""From drawn pictures to what is left of them, whatever the camera does to their order."""

from __future__ import annotations

from collections.abc import Callable, Iterable

import numpy as np
import pytest

from cortex.services.camera import traces as traces_module
from cortex.services.camera.answers import Nothing, Value
from cortex.services.camera.boxes import Box
from cortex.services.camera.frames import SIDE, Cut, Frame, Window, cut
from cortex.services.camera.traces import Traces
from cortex.tests.unit.camera.double import PACE, Person, SkinFinder, Studio, somebody
from cortex.tests.unit.camera.signals import beats


def run(
    traces: Traces,
    picture: Callable[[float, int], tuple[np.ndarray, np.ndarray]],
    stamps: Iterable[float],
    batch: int = 15,
) -> list[Window | None]:
    """The way of the frames in the app, without the waiting."""

    window: Window | None = None
    windows: list[Window | None] = []
    cuts: list[Cut] = []
    for k, at in enumerate(stamps):
        cuts.append(cut(Frame(at, *picture(at, k)), window))
        if len(cuts) == batch:
            window = traces.add(cuts)
            windows.append(window)
            cuts = []
    windows.append(traces.add(cuts))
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


def test_what_is_left_is_no_picture(look: Traces) -> None:
    left = look.trace()
    assert left is not None and left.rises is not None
    assert left.cells.shape[1:] == (58, 3) and left.beside.shape[1:] == (12, 3)
    assert left.points.shape[1:] == (76, 2)
    assert left.rises.ndim == 1
    # The frames themselves are gone, except for those whose colours are not read yet.
    assert len(look._waiting) <= 0.5 * PACE + 4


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


def test_a_short_hole_is_bridged_and_a_long_one_begins_anew() -> None:
    short, long = Traces(SkinFinder()), Traces(SkinFinder())
    run(short, somebody(), even(4) + even(4, begin=1004.8))
    run(long, somebody(), even(4) + even(5, begin=1005.5))
    a, b = short.trace(), long.trace()
    assert a is not None and b is not None
    assert a.times[-1] - a.times[0] > 7.5
    assert b.times[0] >= 1005.5  # the longer of the two
    assert b.times[-1] - b.times[0] < 5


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


def test_who_goes_away_leaves_a_break_and_is_found_again() -> None:
    person = Person(here=lambda t: not 1004 <= t < 1007)
    traces = Traces(SkinFinder())
    windows = run(traces, Studio(person).picture, even(16))
    assert None in windows  # then whole frames are asked for, to find the face again
    left = traces.trace()
    assert left is not None
    assert left.times[0] >= 1007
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
    """A second face in the picture, so much as large as the first."""

    def __init__(self, share: float) -> None:
        super().__init__()
        self.share = share

    def find(self, luma: np.ndarray, chroma: np.ndarray) -> list[Box]:
        first = super().find(luma, chroma)
        width = first[0].width * self.share
        return [*first, Box(500, 100, width, width)]


def test_of_two_people_nobody_says_whose_pulse_it_is(look: Traces) -> None:
    beside, behind = Traces(Two(0.8)), Traces(Two(0.3))
    run(beside, somebody(), even(3))
    run(behind, somebody(), even(3))
    assert beside.crowded and not behind.crowded
    assert beside.reading().rate == Nothing("not sure")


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


def test_only_the_last_minute_is_kept_of_a_long_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(traces_module.skin, "BEHIND", 1.0)
    traces = Traces(SkinFinder(), keep=5.0)
    run(traces, somebody(), even(30))
    assert traces.seconds <= 10.1
    recent = traces.recent(4.0)
    assert recent is not None and recent.seconds == pytest.approx(4.0, abs=0.1)
    assert recent.seen[0] >= recent.times[0]
    assert len(traces._now.seen) < 12 * 7.5
