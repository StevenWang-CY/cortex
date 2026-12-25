"""The lines of what the camera has read today."""

from __future__ import annotations

from datetime import UTC, datetime

from cortex.libs.schemas.views import SeenDay
from cortex.services.presentation.seen_day import FIVE_MS, SeenFacts, compose_seen
from cortex.services.presentation.words import Calendar

CALENDAR = Calendar(UTC)


def at(hour: int, minute: int = 0) -> int:
    return round(datetime(2026, 12, 21, hour, minute, tzinfo=UTC).timestamp() * 1000)


def day_of(points: dict[int, float], usual: float | None = 70.0, kind: str = "pulse") -> SeenDay | None:
    """By how many times five minutes after nine."""

    read = [(at(9) + place * FIVE_MS, value) for place, value in points.items()]
    return compose_seen(SeenFacts(at(12), at(4), {kind: read}, {} if usual is None else {kind: usual}), CALENDAR)


def test_ten_minutes_are_no_line() -> None:
    assert compose_seen(SeenFacts(at(12), at(4)), CALENDAR) is None
    assert day_of({0: 70, 1: 71}) is None
    assert day_of({0: 70, 1: 71, 2: 72}) is not None


def test_the_usual_is_in_the_middle_and_fifteen_more_are_at_the_top() -> None:
    day = day_of(dict.fromkeys(range(4), 85.0) | dict.fromkeys(range(4, 8), 62.5) | dict.fromkeys(range(8, 12), 120.0))
    assert day is not None
    [curve] = day.curves
    assert curve.usual == 50 and curve.heights == (100,) * 4 + (25,) * 4 + (100,) * 4
    assert curve.said == "62 to 120 a minute, usually 70"
    assert (CALENDAR.clock(day.first), day.first) == ("9:00", at(9))


def test_one_five_minutes_that_stand_out_were_misread() -> None:
    day = day_of(dict.fromkeys(range(12), 70.0) | {5: 118.0})
    assert day is not None and day.curves[0].said == "70 a minute, usually 70"
    assert set(day.curves[0].heights) == {50}


def test_where_nobody_could_tell_there_is_nothing() -> None:
    day = day_of(dict.fromkeys((0, 1, 2, 8, 9, 10), 70.0))
    assert day is not None and day.curves[0].heights == (50, 50, 50, *[None] * 5, 50, 50, 50)


def test_before_anybody_knows_what_is_usual_the_line_is_the_middle_of_today() -> None:
    day = day_of({0: 60, 1: 60, 2: 64, 3: 68, 4: 68}, usual=None)
    assert day is not None and day.curves[0].usual == 50 and day.curves[0].said == "60 to 68 a minute"
    assert day.note == "The thin line is the middle of today. After five days it is your usual."


def test_closed_eyes_are_a_share_and_can_go_up_further_than_down() -> None:
    day = day_of(dict.fromkeys(range(3), 0.02) | dict.fromkeys(range(3, 6), 0.08), usual=0.02, kind="closed")
    assert day is not None
    [curve] = day.curves
    assert (curve.name, curve.said) == ("Eyes closed", "2 to 8% of the time, usually 2%")
    assert curve.usual == 25 and max(height or 0 for height in curve.heights) == 75


def test_the_hours_are_those_of_a_day_and_more_if_it_was_longer() -> None:
    day = day_of(dict.fromkeys(range(3), 70.0))
    assert day is not None and (day.start, day.end) == (at(8), at(18))
    assert [tick.label for tick in day.ticks] == ["8", "10", "12", "14", "16", "18"]
    late = compose_seen(
        SeenFacts(at(23), at(4), {"pulse": [(at(6) + k * FIVE_MS, 70.0) for k in range(230)]}), CALENDAR
    )
    assert late is not None and late.start == at(6) and late.end == at(18) + 8 * 3_600_000


def test_a_kind_without_enough_is_not_there_and_the_others_keep_their_order() -> None:
    points = [(at(9) + k * FIVE_MS, 14.0) for k in range(6)]
    day = compose_seen(
        SeenFacts(at(12), at(4), {"closed": [(at, 0.02) for at, _ in points], "breathing": points, "pulse": points[:2]}),
        CALENDAR,
    )
    assert day is not None and [curve.name for curve in day.curves] == ["Breathing", "Eyes closed"]


def _said_of_eyes(shares: list[float], *, now: int = at(10), usual: float | None = 0.02) -> str:
    """The last of these five minutes was over at ten."""

    begins = at(10) - len(shares) * FIVE_MS
    read = {"closed": [(begins + k * FIVE_MS, share) for k, share in enumerate(shares)]}
    day = compose_seen(SeenFacts(now, at(4), read, {} if usual is None else {"closed": usual}), CALENDAR)
    assert day is not None
    return day.note.partition("little.")[2].strip()


def test_eyes_that_are_closed_more_than_usual_for_a_quarter_of_an_hour_are_a_fact() -> None:
    assert _said_of_eyes([0.02] * 5 + [0.08] * 3) == "Your eyes have been closed more than usual since 9:45."
    assert _said_of_eyes([0.02] * 5 + [0.08] * 2) == "", "ten minutes are none"
    assert _said_of_eyes([0.02] * 5 + [0.06] * 9) == "", "and neither are four points"
    assert _said_of_eyes([0.02] * 5 + [0.08] * 3 + [0.03]) == "", "it is over"
    assert _said_of_eyes([0.08] * 8, now=at(10, 20)) == "", "nobody has seen them since"
    assert _said_of_eyes([0.08] * 8, usual=None) == "", "nobody knows what is usual for them"
