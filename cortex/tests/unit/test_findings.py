"""What the last weeks have in common: told once, kept quiet, and looked up three weeks later."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.settings import Weekday
from cortex.libs.schemas.views import FindingAct
from cortex.services.estimate import Finding, Five, Told
from cortex.services.following import Findings
from cortex.services.keeping.week import DAYS, Week
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar
from cortex.tests.support.shelf import Shelf

MONDAY = date(2026, 11, 30)
NINE_TO_ELEVEN = "hours:9-11:found"
KEPT = "hours:9-11:kept"


def at(day: date, hour: float) -> int:
    return round(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000 + hour * HOUR_MS)


class Person:
    """Works from Monday to Friday, and is deeper from nine to eleven."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=at(MONDAY, 9), mono_ns=10**15)
        self.shelf = Shelf()
        self.wanted = True
        self.week: Week = {}
        self.finding: Finding | None = Finding(9, 11, 11, 13)
        self.asked = 0
        self.deeper_by: dict[date, float] = {}
        """For each day of work how much deeper these two hours were than the others."""
        self.line: list[Stay] = []
        self.begins()

    def begins(self) -> None:
        self.findings = Findings(
            self.shelf, self.clock, lambda: Calendar(UTC), estimate=self,  # type: ignore[arg-type]
            wanted=lambda: self.wanted, week=lambda: self.week, set_week=self.set_week,
            stays=self.stays,
        )  # fmt: skip

    async def starts_again(self) -> None:
        self.begins()
        await self.findings.load()

    # -- as the estimate, the settings and the line ----------------------

    def deepest_hours(self, zone: object) -> Finding | None:
        self.asked += 1
        return self.finding

    def day(self, start: int, end: int) -> Told:
        return Told(tuple(
            Five(at(day, 9 + place / 12), 0.5 + (more if place < 24 else 0.0))
            for day, more in self.deeper_by.items() for place in range(48)
            if at(day, 9 + place / 12) < end
        ))

    async def set_week(self, week: Week) -> None:
        self.week = week
        await self.findings.week_changed()

    async def stays(self) -> Sequence[Stay]:
        return self.line

    # -- the weeks -------------------------------------------------------

    @property
    def today(self) -> date:
        return datetime.fromtimestamp(self.clock.unix_ms() / 1000, UTC).date()

    async def goes_on_until(self, day: date, *, deeper_by: float = 0.2) -> None:
        """Day after day, with a look on each morning."""

        while self.today < day:
            if self.today.weekday() < 5:
                self.deeper_by[self.today] = deeper_by
                self.line.append(Stay("here", at(self.today, 9), at(self.today, 13)))
            self.clock.advance(wall_ms=24 * HOUR_MS, monotonic_ns=24 * HOUR_MS * 1_000_000)
            await self.findings.look()

    async def press(self, act: str, name: str = NINE_TO_ELEVEN) -> None:
        await self.findings.press(FindingAct(id=name, act=act))  # type: ignore[arg-type]

    @property
    def told(self) -> str:
        finding = self.findings.told()
        return "" if finding is None else finding.title


@pytest.fixture
def person() -> Person:
    return Person()


async def test_it_is_asked_once_a_week_and_told_until_the_next(person: Person) -> None:
    assert await person.findings.look()
    for _ in range(100):
        assert not await person.findings.look()
    assert person.told == "9 to 11 is your deepest time."
    await person.starts_again()
    await person.goes_on_until(MONDAY + timedelta(days=6))
    assert (person.asked, person.told) == (1, "9 to 11 is your deepest time.")
    person.finding = None
    await person.goes_on_until(MONDAY + timedelta(days=7))
    assert (person.asked, person.told) == (2, "")


async def test_the_first_look_of_a_week_may_come_on_a_wednesday(person: Person) -> None:
    person.clock.advance(wall_ms=2 * 24 * HOUR_MS)
    await person.findings.look()
    assert person.told


async def test_most_people_are_told_nothing(person: Person) -> None:
    person.finding = None
    await person.goes_on_until(MONDAY + timedelta(days=60))
    assert (person.told, person.findings.quiet) == ("", None)


async def test_what_was_put_away_is_not_told_for_four_weeks(person: Person) -> None:
    await person.findings.look()
    await person.press("close")
    assert person.told == ""
    await person.goes_on_until(MONDAY + timedelta(days=27))
    assert person.told == ""
    await person.goes_on_until(MONDAY + timedelta(days=28))
    assert person.told


async def test_kept_quiet_are_these_hours_on_the_days_on_which_they_work(person: Person) -> None:
    for week in range(4):
        for weekday, times in ((0, 4), (1, 2), (2, 1), (5, 3)):
            if week < times:
                day = MONDAY - timedelta(weeks=week + 1) + timedelta(days=weekday)
                person.line.append(Stay("here", at(day, 9), at(day, 12)))
    person.week = {"monday": ((10, 12),), "sunday": ((0, 24),)}
    await person.findings.look()
    await person.press("keep")
    assert person.week == {
        "monday": ((9, 12),), "tuesday": ((9, 11),), "saturday": ((9, 11),), "sunday": ((0, 24),),
    }  # fmt: skip
    finding = person.findings.told()
    assert finding is not None
    assert (finding.text, finding.act, finding.label) == ("Cortex says nothing then.", "let_go", "Undo")
    assert person.findings.quiet == (9, 11)

    await person.starts_again()
    await person.press("let_go", KEPT)
    assert person.week == {"monday": ((10, 12),), "sunday": ((0, 24),)}, "theirs are as they were"
    assert (person.findings.quiet, person.told) == (None, "")


async def test_somebody_new_works_from_monday_to_friday(person: Person) -> None:
    await person.findings.look()
    await person.press("keep")
    assert list(person.week) == list(DAYS[:5])


async def test_hours_that_somebody_has_set_meanwhile_stay_theirs(person: Person) -> None:
    await person.findings.look()
    await person.press("keep")
    fewer: dict[Weekday, tuple[tuple[int, int], ...]] = {**person.week, "friday": ((14, 15),)}
    await person.set_week(fewer)
    assert person.findings.quiet == (9, 11)
    await person.press("let_go", KEPT)
    assert person.week == {"friday": ((14, 15),)}


async def test_whoever_clears_the_hours_has_ended_it(person: Person) -> None:
    await person.findings.look()
    await person.press("keep")
    await person.set_week({"monday": ((14, 15),)})
    assert (person.findings.quiet, person.told) == (None, "")
    await person.starts_again()
    assert person.findings.quiet is None


async def test_the_hours_stay_quiet_after_the_words_were_put_away(person: Person) -> None:
    await person.findings.look()
    await person.press("keep")
    await person.press("close", KEPT)
    assert (person.told, person.findings.quiet) == ("", (9, 11))
    assert person.week


@pytest.mark.parametrize(
    ("deeper_by", "told"),
    [(0.3, "9 to 11 is your deepest time."), (0.1, "9 to 11 is as deep as before.")],
)
async def test_three_weeks_later_it_is_looked_up_whether_it_has_helped(
    person: Person, deeper_by: float, told: str
) -> None:
    for ago in range(1, 40):
        if (day := MONDAY - timedelta(days=ago)).weekday() < 5:
            person.deeper_by[day] = 0.2
    await person.findings.look()
    await person.press("keep")
    await person.goes_on_until(MONDAY + timedelta(days=20), deeper_by=deeper_by)
    assert person.told == "9 to 11 is your deepest time."
    await person.goes_on_until(MONDAY + timedelta(days=21), deeper_by=deeper_by)
    assert person.told == told
    if deeper_by < 0.2:
        finding = person.findings.told()
        assert finding is not None and (finding.act, finding.label) == ("let_go", "Undo")
        # Whoever presses may still see the words from before.
        await person.press("let_go", KEPT)
        assert person.week == {}


async def test_two_weeks_with_a_holiday_in_them_say_nothing_yet(person: Person) -> None:
    person.deeper_by = {MONDAY - timedelta(days=ago): 0.2 for ago in (3, 4, 5, 6, 7)}
    await person.findings.look()
    await person.press("keep")
    await person.goes_on_until(MONDAY + timedelta(days=10), deeper_by=0.0)
    person.clock.advance(wall_ms=11 * 24 * HOUR_MS)
    await person.findings.look()
    assert person.told == "9 to 11 is your deepest time."


async def test_a_press_on_something_else_does_nothing(person: Person) -> None:
    await person.findings.look()
    for name in ("hours:14-16:found", "x", ""):
        for act in ("keep", "close", "let_go"):
            await person.press(act, name)
    assert (person.week, person.told) == ({}, "9 to 11 is your deepest time.")


async def test_without_an_estimate_nobody_is_asked_and_quiet_hours_stay(person: Person) -> None:
    await person.findings.look()
    await person.press("keep")
    person.wanted = False
    await person.goes_on_until(MONDAY + timedelta(days=30))
    assert (person.asked, person.told, person.findings.quiet) == (1, "", (9, 11))


async def test_once_everything_is_erased_it_is_not_known(person: Person) -> None:
    await person.findings.look()
    await person.press("keep")
    async with person.findings.forget():
        person.shelf.written.clear()
    assert (person.told, person.findings.quiet) == ("", None)
    assert person.week, "what is set is seen where it is set"
    await person.findings.begin_anew()
    assert json.loads(person.shelf.written["findings"])["kept"] is None


def test_the_measure_of_the_test_is_a_day_of_work() -> None:
    assert len(Person().day(0, at(MONDAY, 24)).fives) == 0
    person = Person()
    person.deeper_by[MONDAY] = 0.2
    fives = person.day(0, at(MONDAY, 24)).fives
    assert (len(fives), fives[-1].end_ms) == (48, at(MONDAY, 13)), 4 * 60 * MINUTE_MS
