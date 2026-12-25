"""The line a day leaves behind."""

from __future__ import annotations

from cortex.link.strokes import BREAK_MS, TELL_EVERY_MS, Strokes

MINUTE = 60_000


def test_a_stay_is_one_stroke_from_first_to_last_touch() -> None:
    strokes = Strokes()
    for minute in range(0, 12, 2):
        assert strokes.touched(minute * MINUTE, idle_ms=0) == []
    assert strokes.current() == (0, 10 * MINUTE)
    # Four minutes of reading do not end it, and the idle time is not in it.
    assert strokes.touched(14 * MINUTE, idle_ms=4 * MINUTE) == []
    assert strokes.stop() == [(0, 10 * MINUTE)]
    assert strokes.stop() == []


def test_a_touch_that_several_looks_have_seen_is_one() -> None:
    """The time and how long ago it was are read one after the other, so it lies some milliseconds apart
    from look to look, and now and then before itself."""

    strokes, at, told = Strokes(), 60 * MINUTE, []
    for late, idle_ms in ((3, 3), (10_004, 10_003), (20_002, 20_003), (30_000, 30_007), (40_010, 40_001)):
        told += strokes.touched(at + late, idle_ms)
    assert told == [] and strokes.current() == (at, at + 9)


def test_a_break_ends_the_stroke_and_begins_a_new_one() -> None:
    strokes = Strokes()
    strokes.touched(0, 0)
    strokes.touched(2 * MINUTE, 0)
    assert strokes.touched(2 * MINUTE + BREAK_MS, 0) == [(0, 2 * MINUTE)]
    assert strokes.current() == (2 * MINUTE + BREAK_MS, 2 * MINUTE + BREAK_MS)


def test_an_idle_mac_draws_nothing() -> None:
    strokes = Strokes()
    assert strokes.touched(10 * BREAK_MS, idle_ms=BREAK_MS) == []
    assert strokes.current() is None
    assert strokes.stop() == []


def test_a_long_stay_is_told_now_and_then() -> None:
    strokes = Strokes()
    told = []
    for minute in range(0, 61):
        told += strokes.touched(minute * MINUTE, 0)
    quarters = TELL_EVERY_MS // MINUTE
    assert told == [(0, minute * MINUTE) for minute in range(quarters, 61, quarters)]


def test_a_clock_set_back_does_not_bend_the_line() -> None:
    strokes = Strokes()
    strokes.touched(100 * MINUTE, 0)
    strokes.touched(103 * MINUTE, 0)
    assert strokes.touched(40 * MINUTE, 0) == [(100 * MINUTE, 103 * MINUTE)]
    assert strokes.current() == (40 * MINUTE, 40 * MINUTE)
