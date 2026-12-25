"""What is usual for somebody of what the camera reads."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex.services.presentation.words import Calendar
from cortex.services.watching.usual import DAY_MS, KINDS, Usual, known
from cortex.storage.seen_store import SeenRow

FIVE = 300_000
FOUR = round(datetime(2026, 12, 21, 4, tzinfo=UTC).timestamp() * 1000)
"""When a day begins."""
NINE = FOUR + 5 * 3_600_000


class Rows:
    def __init__(self) -> None:
        self.rows: list[SeenRow] = []
        self.asked = 0

    def a_day(self, ago: int, pulse: int | None, fives: int = 20, closed: int | None = None) -> None:
        start = NINE - ago * DAY_MS
        self.rows += [SeenRow(start + k * FIVE, 300, 100, pulse=pulse, eyes_closed=closed) for k in range(fives)]
        self.rows.sort()

    def between(self, start_ms: int, end_ms: int) -> list[SeenRow]:
        self.asked += 1
        return [row for row in self.rows if start_ms <= row.start_ms < end_ms]


@pytest.fixture
def rows() -> Rows:
    return Rows()


def before(rows: Rows) -> dict[str, float]:
    return dict(Usual(rows, lambda: Calendar(UTC)).before(FOUR))


def test_nothing_is_usual_before_there_are_five_days(rows: Rows) -> None:
    for ago in range(1, 5):
        rows.a_day(ago, 700)
    rows.a_day(5, 700, fives=5)  # not even half an hour
    assert before(rows) == {}
    rows.a_day(6, 700)
    assert before(rows) == {"pulse": 70.0}


def test_each_day_counts_as_much_as_another(rows: Rows) -> None:
    """Whoever was at it for ten hours on one of them has not changed for that."""

    rows.a_day(1, 900, fives=100)
    for ago, pulse in enumerate((690, 700, 710, 720), start=2):
        rows.a_day(ago, pulse, closed=20)
    assert before(rows) == {"pulse": 71.0}, "of closed eyes there are four days"


def test_today_is_no_part_of_it_and_neither_is_last_summer(rows: Rows) -> None:
    for ago in range(1, 6):
        rows.a_day(ago, 700)
    rows.a_day(0, 1200)
    for ago in range(30, 40):
        rows.a_day(ago, 500)
    assert before(rows) == {"pulse": 70.0}


def test_it_is_worked_out_once_a_day_and_anew_when_something_was_erased(rows: Rows) -> None:
    for ago in range(1, 7):
        rows.a_day(ago, 600 + 10 * ago)
    usual = Usual(rows, lambda: Calendar(UTC))
    first = usual.before(FOUR)
    assert usual.before(FOUR) is first
    rows.rows = [row for row in rows.rows if row.start_ms < FOUR - 2 * DAY_MS]
    assert usual.before(FOUR) == {}


def test_what_could_not_be_read_is_left_out() -> None:
    rows = [SeenRow(NINE, 300, 100, pulse=716, eyes_closed=24), SeenRow(NINE + FIVE, 300, 100)]
    assert {kind: known(rows, kind) for kind in KINDS} == {
        "pulse": [(NINE, 71.6)], "breathing": [], "closed": [(NINE, 0.024)],
    }
