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
from cortex.services.presentation.line import their_day
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar
from cortex.services.suggesting.breaks import Breaks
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
        self.hard: int | None = None
        """When they have said last that it is hard going, if that still holds."""
        self.looks_hard = False
        """What was learned from their answers says so."""
        self.taken = 0
        """So many times somebody heard that one was taken."""
        self.breaks = self.begins()

    def begins(self) -> Breaks:
        """A process, with what was written down before."""

        self.breaks = Breaks(
            self.shelf, self.clock, line=self, here="here",
            chosen=lambda: self.chosen, hard=lambda: self.hard,
            looks_hard=lambda: self.looks_hard, was_taken=self._was_taken,
        )  # fmt: skip
        return self.breaks

    async def _was_taken(self) -> None:
        self.taken += 1

    async def starts_again(self) -> None:
        await self.begins().load()

    # -- as the line -----------------------------------------------------

    @property
    def began(self) -> int:
        return their_day(self.line, self.now, Calendar(UTC)).began

    def stays(self) -> Sequence[Stay]:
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

    async def works_until_due(self, *, deep: bool = False, most: int = 400) -> int:
        """After how many minutes one is due that was not before."""

        for minutes in range(1, most):
            self.works(1)
            if await self.is_due(deep=deep):
                return minutes
        raise AssertionError("nobody was ever offered one")

    async def is_due(self, *, deep: bool = False) -> bool:
        return await self.breaks.due(deep=deep)

    async def is_offered(self, *, taken: bool = False) -> None:
        """One comes now. Whoever takes it goes away for ten minutes."""

        await self.breaks.offered()
        if taken:
            await self.breaks.agreed()
            self.rests(10)

    def says_that_it_is_hard(self) -> None:
        self.hard = self.now

    @property
    def worked(self) -> int:
        """Minutes since the last break."""

        return self.breaks.lately().worked // MINUTE_MS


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

    if hard:
        person.says_that_it_is_hard()
    assert await person.works_until_due(deep=deep) == minutes


async def test_what_was_learned_from_them_has_a_break_come_sooner_and_never_one_more(
    person: Person,
) -> None:
    """It is a guess, and not their word."""

    person.looks_hard = True
    assert await person.works_until_due(deep=True) == 50
    await person.is_offered()
    for _ in range(300):
        person.works(1)
        assert not await person.is_due()
    person.says_that_it_is_hard()
    assert await person.is_due()


async def test_five_minutes_away_are_a_break_and_four_are_none(person: Person) -> None:
    person.works(80)
    person.rests(4)
    assert await person.works_until_due() == 10, "the four minutes do not count as work"
    person.rests(5.1)
    assert not await person.is_due()
    assert person.worked == 0
    assert await person.works_until_due() == 90


async def test_whoever_goes_to_the_other_mac_has_had_no_break(person: Person) -> None:
    person.works(60)
    person.works(29, on="the other one")
    assert not await person.is_due()
    person.works(1, on="the other one")
    assert await person.is_due()
    assert person.worked == 90


@pytest.mark.parametrize(("walk", "taken"), [(6, False), (9.9, False), (10, True)])
async def test_the_way_to_the_other_mac_is_no_break_for_the_count_or_for_the_offer(
    person: Person, walk: float, taken: bool
) -> None:
    """There is one answer to what a break is, or the second card would say that they have had none
    after the first one had been taken for a break."""

    person.works(100, on="the other one")
    await person.breaks.offered()
    person.works(3, on="the other one")
    person.rests(walk)
    person.works(1)
    await person.is_due()
    assert (person.taken, person.worked) == ((1, 1) if taken else (0, 104))


async def test_both_macs_at_once_are_no_more_work_than_one(person: Person) -> None:
    person.works(60)
    person.line.append(Stay("the other one", person.now - 30 * MINUTE_MS, person.now))
    assert person.worked == 60


async def test_how_long_they_had_rested_before_is_known(person: Person) -> None:
    assert person.breaks.lately().rested == 0
    person.works(60)
    assert person.breaks.lately().rested == 0, "nobody knows of a break"
    person.rests(45)
    assert person.breaks.lately() == (0, 45 * MINUTE_MS), "in the moment in which they are back"
    person.works(20)
    assert person.breaks.lately() == (20 * MINUTE_MS, 45 * MINUTE_MS)


async def test_one_a_day_for_whoever_did_not_take_it(person: Person) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    for _ in range(300):
        person.works(1)
        assert not await person.is_due()
    person.rests(15 * 60)
    assert await person.works_until_due() == 90


async def test_whoever_is_still_up_at_four_is_offered_no_second_one(person: Person) -> None:
    person.rests(16 * 60 + 30)
    assert await person.works_until_due() == 90, "at three in the morning"
    await person.breaks.offered()
    for _ in range(150):
        person.works(1)
        assert not await person.is_due()


async def test_another_one_two_hours_after_each_that_was_taken(person: Person) -> None:
    await person.works_until_due()
    for _ in range(3):
        await person.is_offered(taken=True)
        # Ninety minutes of work are over sooner, but the last one was only a while ago.
        assert await person.works_until_due() == 110
    await person.is_offered()
    for _ in range(300):
        person.works(1)
        assert not await person.is_due()


async def test_their_own_word_makes_room_for_one_more_whatever_was_offered_before(
    person: Person,
) -> None:
    """The page promises it: "and offers a break earlier"."""

    await person.works_until_due()
    await person.is_offered()
    person.works(20)
    person.rests(30)
    person.works(40)
    assert not await person.is_due()
    person.says_that_it_is_hard()
    assert not await person.is_due(deep=True)
    assert await person.works_until_due(deep=True) == 10, "after fifty minutes without one"
    await person.is_offered()
    for _ in range(100):
        person.works(1)
        assert not await person.is_due(), "and one is enough"
    person.says_that_it_is_hard()
    assert await person.is_due(), "but whoever says it once more reads the same promise"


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
    person.rests(15 * 60)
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
    assert (person.worked, person.taken) == (0, 1)
    assert await person.works_until_due() == 116, "two hours after the first"

    await person.breaks.offered()
    person.works(2)
    await person.breaks.breathed(120)
    assert person.worked > 90, "whoever closed it at once has had none"


async def test_whoever_breathes_of_themselves_in_the_evening_has_not_taken_the_one_of_the_morning(
    person: Person,
) -> None:
    await person.works_until_due()
    await person.is_offered()
    for _ in range(60):
        person.works(1)
        await person.is_due()
    await person.breaks.breathed(300)
    assert (person.worked, person.taken) == (0, 0)


# -- the other two answers --------------------------------------------------


async def test_whoever_has_asked_for_it_is_told_every_so_many_minutes() -> None:
    person = Person(offer_breaks="every", break_after_minutes=50)
    for _ in range(4):
        assert await person.works_until_due(deep=True) == 50
        await person.breaks.offered()
        assert not await person.is_due(), "once is enough, whatever they do"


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
    person.says_that_it_is_hard()
    for _ in range(500):
        person.works(1)
        assert not await person.is_due()
    person.chosen = Chosen()
    assert await person.is_due()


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
    assert person.worked == 0
    person.line.clear()
    assert await person.works_until_due() == 90


async def test_whoever_has_everything_erased_begins_anew(person: Person) -> None:
    await person.works_until_due()
    await person.breaks.offered()
    async with person.breaks.forget():
        person.shelf.written.clear()
        person.line.clear()
        offering = asyncio.create_task(person.breaks.offered())
        await asyncio.sleep(0.01)
        assert person.shelf.written == {}, "whoever writes something waits until it is over"
    await offering
    assert json.loads(person.shelf.written["breaks"])["offers"] == []
    assert await person.works_until_due() == 90


async def test_of_a_day_that_was_erased_no_break_counts(person: Person) -> None:
    offered = []
    for _ in range(3):
        await person.works_until_due()
        offered.append(person.now)
        await person.is_offered(taken=True)
        await person.breaks.breathed(300)
        person.rests(24 * 60)
    first, until = offered[1] - 60 * MINUTE_MS, offered[1] + 60 * MINUTE_MS
    await person.breaks.forget_between(first, until)
    for _ in range(2):
        assert [offer.at for offer in person.breaks._offers] == [offered[0], offered[2]]
        assert person.breaks._rested > until
        await person.starts_again()
    await person.breaks.forget_between(until, person.now + 1)
    kept = json.loads(person.shelf.written["breaks"])
    assert (len(kept["offers"]), kept["rested"]) == (1, 0)


async def test_whoever_wants_it_forgotten_what_became_of_them_begins_anew(person: Person) -> None:
    person.works(60)
    await person.breaks.offered()
    await person.breaks.breathed(300)
    await person.breaks.begin_anew()
    assert json.loads(person.shelf.written["breaks"]) == {"offers": [], "rested": 0}
    assert await person.works_until_due() == 30, "the days stay"
