"""When a break is offered, and what counts as one that was taken."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from datetime import UTC, datetime

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.settings import Chosen
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar
from cortex.services.suggesting.breaks import Breaks, usual_end
from cortex.tests.support.shelf import Shelf

MORNING = round(datetime(2026, 12, 21, 9, tzinfo=UTC).timestamp() * 1000)
"""A Monday."""


class Person:
    """Somebody with a line of the day, on one Mac or on two."""

    def __init__(self, **chosen: object) -> None:
        self.clock = FakeClock(wall_unix_ms=MORNING, mono_ns=10**15)
        self.chosen = Chosen.model_validate(chosen)
        self.shelf = Shelf()
        self.line: list[Stay] = []
        self.said_there: list[int] = []
        """When Cortex has spoken at the other Mac."""
        self.read_all = 0
        self.taken = 0
        """So many times somebody heard that one was taken."""
        self.breaks = self.begins()

    def begins(self) -> Breaks:
        """A process, with what was written down before."""

        self.breaks = Breaks(
            self.shelf, self.clock, lambda: Calendar(UTC), line=self, chosen=lambda: self.chosen,
            was_taken=self._was_taken,
        )  # fmt: skip
        return self.breaks

    async def _was_taken(self) -> None:
        self.taken += 1

    async def starts_again(self) -> None:
        await self.begins().load()

    # -- as the line -----------------------------------------------------

    def stays(self) -> Sequence[Stay]:
        return self.line

    async def every_stay(self) -> Sequence[Stay]:
        self.read_all += 1
        return self.line

    def spoke_elsewhere(self) -> Sequence[int]:
        return self.said_there

    # -- what they do ----------------------------------------------------

    @property
    def now(self) -> int:
        return self.clock.unix_ms()

    def works(self, minutes: float, on: str = "here") -> None:
        last = self.line[-1] if self.line else None
        begin = self.now
        self.rests(minutes)
        if last is not None and last.mac == on and last.end == begin:
            self.line[-1] = Stay(on, last.start, self.now)
        else:
            self.line.append(Stay(on, begin, self.now))

    def rests(self, minutes: float) -> None:
        self.clock.advance(
            wall_ms=round(minutes * MINUTE_MS), monotonic_ns=round(minutes * MINUTE_MS) * 1_000_000
        )

    async def works_until_due(self, *, deep: bool = False, hard: bool = False, most: int = 400) -> int:
        """After how many minutes one is due that was not before."""

        for minutes in range(1, most):
            self.works(1)
            if await self.breaks.due(deep=deep, hard=hard):
                return minutes
        raise AssertionError("nobody was ever offered one")

    async def is_due(self, *, deep: bool = False, hard: bool = False) -> bool:
        return await self.breaks.due(deep=deep, hard=hard)


@pytest.fixture
def person() -> Person:
    return Person()


# -- now and then -----------------------------------------------------------


@pytest.mark.parametrize(
    ("deep", "hard", "minutes"),
    [(False, False, 90), (False, True, 50), (True, False, 150), (True, True, 50)],
)
async def test_it_is_due_after_long_work_and_sooner_if_it_is_hard_going(
    person: Person, deep: bool, hard: bool, minutes: int
) -> None:
    """Whoever is stuck is with one thing for long as well. Their own word goes before that."""

    assert await person.works_until_due(deep=deep, hard=hard) == minutes


async def test_five_minutes_away_are_a_break_and_four_are_none(person: Person) -> None:
    person.works(80)
    person.rests(4)
    assert await person.works_until_due() == 10, "the four minutes do not count as work"
    person.rests(5.1)
    assert not await person.is_due()
    assert person.breaks.worked() == 0
    assert await person.works_until_due() == 90


async def test_whoever_goes_to_the_other_mac_has_had_no_break(person: Person) -> None:
    person.works(60)
    person.works(29, on="the other one")
    assert not await person.is_due()
    person.works(1, on="the other one")
    assert await person.is_due()
    assert person.breaks.worked() == 90 * MINUTE_MS


async def test_both_macs_at_once_are_no_more_work_than_one(person: Person) -> None:
    person.works(60)
    person.line.append(Stay("the other one", person.now - 30 * MINUTE_MS, person.now))
    assert person.breaks.worked() == 60 * MINUTE_MS


async def test_one_a_day_for_whoever_did_not_take_it(person: Person) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    for _ in range(300):
        person.works(1)
        assert not await person.is_due()
    person.rests(12 * 60)
    assert await person.works_until_due() == 90


async def test_a_second_one_two_hours_after_one_that_was_taken_and_no_third(
    person: Person,
) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    await person.breaks.agreed()
    person.rests(10)
    # Ninety minutes of work are over sooner, but the first one was only a while ago.
    assert await person.works_until_due() == 110
    await person.breaks.offered()
    await person.breaks.agreed()
    person.rests(10)
    for _ in range(200):
        person.works(1)
        assert not await person.is_due()


async def test_whoever_was_offered_one_at_the_other_mac_is_not_offered_it_here_again(
    person: Person,
) -> None:
    """The other Mac tells when it spoke, and not what it said."""

    person.works(30, on="the other one")
    person.said_there.append(person.now)
    person.works(59, on="the other one")
    assert await person.works_until_due() == 1, "after half an hour that was something else"
    person.said_there.append(person.now)
    for _ in range(300):
        person.works(1)
        assert not await person.is_due()
    person.rests(12 * 60)
    assert await person.works_until_due() == 90, "tomorrow is another day"


async def test_a_second_one_may_come_here_if_the_first_was_taken_there(person: Person) -> None:
    person.works(95, on="the other one")
    person.said_there.append(person.now)
    person.works(4, on="the other one")
    person.rests(10)
    assert await person.works_until_due() == 106, "two hours after the first"


async def test_whoever_wants_ten_minutes_and_works_on_has_not_taken_it(person: Person) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    await person.breaks.agreed()
    for _ in range(300):
        person.works(1)
        assert not await person.is_due()


async def test_it_may_take_them_a_while_to_get_up(person: Person) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    await person.breaks.agreed()
    person.works(8)
    person.rests(6)
    person.works(120)
    assert await person.is_due()


@pytest.mark.parametrize(
    ("after", "away", "taken"), [(0, 5, True), (12, 50, True), (20, 5, True), (21, 50, False), (12, 4, False)]
)  # fmt: skip
async def test_whoever_gets_up_without_a_word_has_taken_it_as_well(
    person: Person, after: float, away: float, taken: bool
) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    if after:
        person.works(after)
    assert not await person.is_due()
    person.rests(away)
    person.works(1)
    assert not await person.is_due()
    assert (person.taken, person.breaks._offers[-1].taken) == (int(taken), taken)
    for _ in range(30):
        person.works(1)
        await person.is_due()
    assert (person.taken, person.breaks._offers[-1].until) == (int(taken), 0), "it is said once"


async def test_whoever_wants_none_and_goes_to_lunch_has_not_taken_it(person: Person) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    await person.breaks.turned_down()
    person.works(2)
    person.rests(40)
    person.works(1)
    assert not await person.is_due()
    assert person.taken == 0
    await person.starts_again()
    person.works(400)
    assert not await person.is_due(), "one a day"


async def test_a_break_on_the_breathing_screen_is_one_if_they_stayed(person: Person) -> None:
    """The hands lie still for as long as that takes, and the line may not even show it."""

    await person.works_until_due()
    await person.breaks.offered()
    person.works(4.9)
    await person.breaks.breathed(294)
    assert (person.breaks.worked(), person.taken) == (0, 1)
    assert await person.works_until_due() == 116, "two hours after the first"

    await person.breaks.offered()
    person.works(2)
    await person.breaks.breathed(120)
    assert person.breaks.worked() > 90 * MINUTE_MS, "whoever closed it at once has had none"


# -- when they stop ---------------------------------------------------------


def works_for_days(person: Person, *ends: float) -> None:
    """Days of work before this one, each from nine until then."""

    for ago, end in enumerate(reversed(ends), start=1):
        morning = MORNING - ago * 24 * HOUR_MS
        person.line.append(Stay("here", morning, morning + round((end - 9) * HOUR_MS)))
    person.line.sort(key=lambda stay: stay.start)


async def test_nobody_is_offered_one_shortly_before_they_usually_stop(person: Person) -> None:
    works_for_days(person, 17, 18, 18, 18, 23)
    person.rests(6.75 * 60)
    # It is a quarter to four. At a quarter past five they have worked for ninety minutes.
    for _ in range(150):
        person.works(1)
        at = datetime.fromtimestamp(person.now / 1000, UTC)
        due = await person.is_due()
        assert due == ((at.hour, at.minute) == (17, 15) or (at.hour, at.minute) >= (18, 45)), at
        if (at.hour, at.minute) == (17, 15):
            person.line[-1] = Stay("here", person.line[-1].start + MINUTE_MS, person.now)


async def test_four_days_do_not_say_when_somebody_stops(person: Person) -> None:
    works_for_days(person, 11, 11, 11, 11)
    assert await person.works_until_due() == 90


def test_the_last_ten_days_say_it_and_only_those_with_work() -> None:
    person = Person()
    works_for_days(person, *[12] * 10, *[18] * 6, *[17] * 4)
    today = datetime.fromtimestamp(MORNING / 1000, UTC).date()
    assert usual_end(person.line, today, Calendar(UTC)) == 18 * HOUR_MS
    short = [Stay("here", stay.start, stay.start + 30 * MINUTE_MS) for stay in person.line]
    assert usual_end(short, today, Calendar(UTC)) is None


async def test_the_whole_line_is_read_once_a_day(person: Person) -> None:
    await person.works_until_due()
    assert person.read_all == 1
    person.rests(24 * 60)
    await person.is_due()
    assert person.read_all == 2


# -- the other two answers --------------------------------------------------


async def test_whoever_has_asked_for_it_is_told_every_so_many_minutes() -> None:
    person = Person(offer_breaks="every", break_after_minutes=50)
    for _ in range(4):
        assert await person.works_until_due(deep=True) == 50
        await person.breaks.offered()
        assert not await person.is_due(), "once is enough, whatever they do"
    assert person.breaks.stopped is None


async def test_a_break_of_their_own_puts_it_off() -> None:
    person = Person(offer_breaks="every", break_after_minutes=50)
    person.works(49)
    person.rests(5.1)
    assert await person.works_until_due() == 50


async def test_a_break_on_the_breathing_screen_does_so_too() -> None:
    person = Person(offer_breaks="every", break_after_minutes=50)
    for _ in range(2):
        assert await person.works_until_due() == 50
        await person.breaks.offered()
        person.works(4)
        await person.breaks.breathed(290)


async def test_whoever_wants_none_is_never_offered_one() -> None:
    person = Person(offer_breaks="never")
    for _ in range(500):
        person.works(1)
        assert not await person.is_due(hard=True)
    person.chosen = Chosen()
    assert await person.is_due()


# -- ten that nobody took ---------------------------------------------------


async def offer_one_a_day(person: Person, *taken: bool) -> None:
    for takes in taken:
        await person.works_until_due()
        await person.breaks.offered()
        if takes:
            await person.breaks.agreed()
            person.rests(10)
            person.works(1)
            await person.is_due()
        else:
            person.works(30)
        person.rests(20 * 60)


async def test_after_ten_that_hardly_anybody_took_no_more_are_offered(person: Person) -> None:
    await offer_one_a_day(person, True, True, *[False] * 7)
    assert person.breaks.stopped is None
    await offer_one_a_day(person, False)
    assert person.breaks.stopped == (2, 10)
    for _ in range(300):
        person.works(1)
        assert not await person.is_due()
    await person.starts_again()
    assert person.breaks.stopped == (2, 10)
    await person.breaks.begin_anew()
    assert person.breaks.stopped is None
    person.rests(20 * 60)
    assert await person.works_until_due() == 90


async def test_three_of_ten_are_enough(person: Person) -> None:
    await offer_one_a_day(person, True, *[False] * 7, True, True)
    assert person.breaks.stopped is None


# -- what goes on around it -------------------------------------------------


async def test_a_restart_forgets_nothing(person: Person) -> None:
    person.works(60)
    await person.starts_again()
    assert await person.works_until_due() == 30
    await person.breaks.offered()
    await person.starts_again()
    for _ in range(200):
        person.works(1)
        assert not await person.is_due()


async def test_a_clock_that_is_set_back_makes_nobody_work_for_longer(person: Person) -> None:
    person.works(60)
    person.clock.jump_wall(-2 * HOUR_MS)
    # The line knows of a time that has yet to come.
    assert person.breaks.worked() == 0
    person.line.clear()
    assert await person.works_until_due() == 90


async def test_whoever_has_everything_erased_begins_anew(person: Person) -> None:
    await offer_one_a_day(person, *[False] * 10)
    async with person.breaks.forget():
        person.shelf.written.clear()
        person.line.clear()
        offering = asyncio.create_task(person.breaks.offered())
        await asyncio.sleep(0.01)
        assert person.shelf.written == {}, "whoever writes something waits until it is over"
    await offering
    assert json.loads(person.shelf.written["breaks"])["offers"] == []
    assert person.breaks.stopped is None
    assert await person.works_until_due() == 90
