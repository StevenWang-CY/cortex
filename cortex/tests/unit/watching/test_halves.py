"""The numbers of half an hour, from the rows of its five minutes."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cortex.services.presentation.words import Calendar
from cortex.services.watching.halves import Halves
from cortex.storage.seen_store import SeenRow

FIVE = 300_000
TWO = round(datetime(2026, 12, 22, 14, tzinfo=UTC).timestamp() * 1000)


class Rows:
    def __init__(self) -> None:
        self.by_five: dict[int, tuple[int, bool]] = {}
        self.hard_ones: list[tuple[int, int, str, int]] = []
        self.seen: list[SeenRow] = []

    def works(self, start: int, fives: int, percent: int = 80, aside: bool = False) -> None:
        self.by_five.update({start + k * FIVE: (percent, aside) for k in range(fives)})

    def fives(self, start_ms: int, end_ms: int) -> list[tuple[int, int, bool]]:
        return [(at, *row) for at, row in sorted(self.by_five.items()) if start_ms < at + FIVE and at < end_ms]

    def hard(self, start_ms: int, end_ms: int) -> list[tuple[int, int, str, int]]:
        return [row for row in self.hard_ones if row[0] < end_ms and row[1] > start_ms]

    def between(self, start_ms: int, end_ms: int) -> list[SeenRow]:
        return [row for row in self.seen if start_ms <= row.start_ms < end_ms]


@pytest.fixture
def rows() -> Rows:
    return Rows()


def before(rows: Rows, moment: int = TWO) -> dict[str, float] | None:
    return Halves(rows, rows, lambda: Calendar(UTC)).before(moment)


def test_without_work_there_is_nothing_to_say(rows: Rows) -> None:
    assert before(rows) is None
    rows.works(TWO - 2 * FIVE, 2)
    assert before(rows) is None


def test_what_was_not_measured_is_not_in_it(rows: Rows) -> None:
    rows.works(TWO - 6 * FIVE, 6, 60)
    assert before(rows) == {"hour": 14.0, "worked": 30.0, "undivided": 0.6, "stuck": 0.0}


def test_the_camera_adds_the_middle_of_what_it_saw(rows: Rows) -> None:
    rows.works(TWO - 6 * FIVE, 6, 60)
    rows.seen = [
        SeenRow(TWO - 3 * FIVE, 300, 100, 90, 700, 140, 20),
        SeenRow(TWO - 2 * FIVE, 300, 100, 70, 760, None, 40),
        SeenRow(TWO - FIVE, 300, 100, None, 720, None, 30),
        SeenRow(TWO, 300, 100, 0, 1200, 300, 500),
    ]
    found = before(rows)
    assert found is not None
    assert {name: found.get(name) for name in ("away", "pulse", "breathing", "closed")} == {
        "away": pytest.approx(0.2), "pulse": 72.0, "breathing": None, "closed": 0.03,
    }


def test_whoever_was_only_seen_has_worked_too(rows: Rows) -> None:
    rows.seen = [SeenRow(TWO - k * FIVE, 300, 100, 95) for k in range(1, 5)]
    assert before(rows) == {"hour": 14.0, "worked": 0.0, "stuck": 0.0, "away": pytest.approx(0.05)}


def test_mail_is_no_part_of_how_undivided_it_was(rows: Rows) -> None:
    rows.works(TWO - 6 * FIVE, 3, 90)
    rows.works(TWO - 3 * FIVE, 3, 10, aside=True)
    found = before(rows)
    assert found is not None and found["undivided"] == pytest.approx(0.9)


def test_the_work_is_counted_back_to_the_last_break(rows: Rows) -> None:
    rows.works(TWO - 20 * FIVE, 20)
    del rows.by_five[TWO - 9 * FIVE], rows.by_five[TWO - 10 * FIVE]
    assert before(rows) == {"hour": 14.0, "worked": 90.0, "undivided": 0.8, "stuck": 0.0}, "ten minutes are none"
    del rows.by_five[TWO - 11 * FIVE]
    found = before(rows)
    assert found is not None and found["worked"] == 40.0


def test_an_error_that_did_not_go_away_is_in_it(rows: Rows) -> None:
    rows.works(TWO - 6 * FIVE, 6)
    rows.hard_ones = [(TWO - 5 * FIVE, TWO - 3 * FIVE, "same error", 15)]
    found = before(rows)
    assert found is not None and found["stuck"] == 1.0
