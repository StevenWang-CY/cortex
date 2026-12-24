"""Stays are drawn from touches, and none is lost or invented over a restart."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

import pytest

from cortex.services.keeping.day import AWAY, IN_USE, Day
from cortex.storage.database import StorageError
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import HERE, Time, Told, at

TODAY = date(2026, 12, 22)


class Person:
    """Touches the Mac, or does not."""

    def __init__(self, clock: Time) -> None:
        self._clock = clock
        self.touched = clock.continuous_ns()
        self.there = True
        self.paused = False
        self.asked = 0

    def touches(self) -> None:
        self.touched = self._clock.continuous_ns()

    def idle(self) -> float | None:
        self.asked += 1
        return (self._clock.continuous_ns() - self.touched) / 1e9 if self.there else None


@pytest.fixture
def person(clock: Time) -> Person:
    return Person(clock)


async def begin(shelf: Shelf, clock: Time, person: Person, told: Told | None = None) -> Day:
    day = Day(
        shelf, clock, lambda: HERE,
        idle=person.idle, paused=lambda: person.paused, changed=told or Told(),
    )  # fmt: skip
    await day.load()
    return day


async def works(day: Day, clock: Time, person: Person, minutes: int) -> None:
    """Touches the Mac all the time, and Cortex looks as often as it says it will."""

    for _ in range(minutes * 6):
        clock.passes(1 / 6)
        person.touches()
        day.look()
        await day.keep()


def stays(day: Day) -> list[tuple[int, int]]:
    return [stay for page in day.pages().values() for stay in page.stays]


async def test_a_stay_goes_from_the_first_touch_to_the_last(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 30)
    clock.passes(3)
    day.look()
    assert day.stay == (at(14), at(14, 30))
    assert stays(day) == [(at(14), at(14, 30))]


async def test_a_break_of_five_minutes_ends_it(shelf: Shelf, clock: Time, person: Person) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 30)
    clock.passes(5)
    await works(day, clock, person, 10)
    assert stays(day) == [(at(14), at(14, 30)), (at(14, 35) + 10_000, at(14, 45))]


@pytest.mark.parametrize("why", ["locked", "paused"])
async def test_a_locked_screen_and_a_pause_end_it(
    shelf: Shelf, clock: Time, person: Person, why: str
) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 10)
    person.there, person.paused = why != "locked", why == "paused"
    clock.passes(1)
    assert day.look() == AWAY
    assert (day.stay, stays(day)) == (None, [(at(14), at(14, 10))])


async def test_while_paused_nobody_is_looked_after(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    person.paused = True
    day = await begin(shelf, clock, person)
    await works(day, clock, person, 5)
    assert (person.asked, stays(day)) == (0, [])


async def test_whoever_is_away_is_looked_for_less_often(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    day = await begin(shelf, clock, person)
    assert day.look() == IN_USE
    clock.passes(1)
    assert day.look() == AWAY


async def test_everybody_hears_of_a_beginning_a_break_an_end_and_of_every_minute(
    shelf: Shelf, clock: Time, person: Person, told: Told
) -> None:
    day = await begin(shelf, clock, person, told)
    day.look()
    assert told.times == 1
    await works(day, clock, person, 3)
    assert told.times == 4
    for _ in range(20):
        clock.passes(0.5)
        day.look()
    assert told.times == 5, "that a break has begun, once"
    await works(day, clock, person, 2)
    assert told.times == 7, "that the work goes on, and one minute of it"
    person.there = False
    day.look()
    day.look()
    assert told.times == 8


async def test_the_words_cortex_said_are_marked(
    shelf: Shelf, clock: Time, person: Person, told: Told
) -> None:
    day = await begin(shelf, clock, person, told)
    day.spoke()
    assert (day.pages()[TODAY].marks, told.times) == ([at(14)], 1)


# -- on the disk ------------------------------------------------------------


async def test_a_restart_changes_nothing(shelf: Shelf, clock: Time, person: Person) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 20)
    day.spoke()
    await day.close()
    clock.passes(60)
    again = await begin(shelf, clock, person)
    [page] = again.pages().values()
    assert (page.stays, page.marks) == ([(at(14), at(14, 20))], [at(14, 20)])


async def test_a_quick_restart_does_not_cut_a_stay_in_two(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 20)
    await day.close()
    clock.passes(1)
    again = await begin(shelf, clock, person)
    await works(again, clock, person, 20)
    assert stays(again) == [(at(14), at(14, 41))]


async def test_a_power_cut_costs_a_few_minutes_of_it(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 63)
    clock.passes(60)
    [(start, end)] = stays(await begin(shelf, clock, person))
    assert start == at(14)
    assert at(14, 58) <= end <= at(15, 3)


async def test_nothing_new_is_not_written_again(shelf: Shelf, clock: Time, person: Person) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 10)
    await day.keep(now=True)
    shelf.written.clear()
    for _ in range(4):
        clock.passes(1)
        day.look()
    await day.keep(now=True)
    assert shelf.written == {}


async def test_a_full_disk_costs_nothing_that_was_seen(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    day = await begin(shelf, clock, person)
    day.spoke()
    shelf.broken = True
    await day.keep(now=True)
    shelf.broken = False
    await day.keep(now=True)
    assert (await begin(shelf, clock, person)).pages()[TODAY].marks == [at(14)]


async def test_work_after_midnight_belongs_to_the_day_before(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    clock.wall_unix_ms = at(23, 30)
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 60)
    await day.close()
    assert await shelf.keys("day:") == ["day:2026-12-22"]


async def test_a_week_is_at_hand_and_the_other_days_stay_where_they_are(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    def written(days: Iterable[int]) -> None:
        for ago in days:
            then = TODAY - timedelta(days=ago)
            start = at(9) - ago * 86_400_000
            shelf.written[f"day:{then.isoformat()}"] = (
                f'{{"stays": [[{start}, {start + 60_000}]], "marks": []}}'
            )

    written([0, 7, 8, 91, 92, 93, 200])
    day = await begin(shelf, clock, person)
    assert [TODAY - then for then in day.pages()] == [timedelta(days=7), timedelta(0)]
    assert sorted((TODAY - then).days for then in await day.all()) == [0, 7, 8, 91, 92, 93, 200]


async def test_a_page_that_is_damaged_costs_no_other(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    from cortex.storage.database import StorageCorruptionError

    class Damaged(Shelf):
        async def get_json(self, key: str) -> dict[str, object] | None:
            if key == "day:2026-12-21":
                raise StorageCorruptionError("checksum")
            return await super().get_json(key)

    day = await begin(shelf := Damaged(), clock, person)
    day.spoke()
    await day.keep(now=True)
    await shelf.set_json("day:2026-12-21", {})
    assert list((await begin(shelf, clock, person)).pages()) == [TODAY]


async def test_days_from_before_the_line_are_drawn_too(
    shelf: Shelf, clock: Time, person: Person, told: Told
) -> None:
    """Versions up to 0.6 kept from when to when they ran, perhaps for a whole weekend."""

    day = await begin(shelf, clock, person, told)
    day.look()
    await works(day, clock, person, 10)
    await day.keep(now=True)
    before = told.times
    await day.take_over(
        [
            (at(9, day=21), at(12, day=21)), (at(11, day=21), at(13, day=21)),
            (at(17, day=18), at(9, day=21)), (at(9), at(11)), (at(8, day=1), at(9, day=1)),
            (at(8, day=20), at(8, day=20) + 30_000), (at(8, day=2, month=6), at(9, day=2, month=6)),
        ]
    )  # fmt: skip
    drawn = {
        date(2026, 6, 2): [(at(8, day=2, month=6), at(9, day=2, month=6))],
        date(2026, 12, 1): [(at(8, day=1), at(9, day=1))],
        date(2026, 12, 18): [(at(17, day=18), at(4, day=19))],
        date(2026, 12, 21): [(at(9, day=21), at(13, day=21))],
        TODAY: [(at(9), at(11)), (at(14), at(14, 10))],
    }
    assert {name: page.stays for name, page in (await day.all()).items()} == drawn
    assert told.times == before + 1
    await day.close()
    again = await begin(shelf, clock, person)
    assert {name: page.stays for name, page in (await again.all()).items()} == drawn
    assert date(2026, 12, 21) in again.pages(), "it is one of the days at hand"


async def test_what_was_over_before_a_moment_can_be_erased_alone(
    shelf: Shelf, clock: Time, person: Person
) -> None:
    """A stay that went on beyond it was not over."""

    await shelf.set_json("day:2026-11-03", {"stays": [[at(9, 0, 3, 11), at(10, 0, 3, 11)]], "marks": []})
    day = await begin(shelf, clock, person)
    day.look()
    for minutes in (10, 20, 10):
        await works(day, clock, person, minutes)
        day.spoke()
        clock.passes(20)
    later = [(at(14, 30) + 10_000, at(14, 50)), (at(15, 10) + 10_000, at(15, 20))]
    await day.forget_before(at(14, 40))
    assert stays(day) == later and [page.marks for page in day.pages().values()] == [[at(14, 50), at(15, 20)]]
    assert [*shelf.written] == ["day:2026-12-22"] and stays(await begin(shelf, clock, person)) == later
    shelf.broken = True
    with pytest.raises(StorageError):
        await day.forget_before(at(16))
    shelf.broken = False
    await day.forget_before(at(16))
    assert (day.stay, stays(day), shelf.written) == (None, [], {})
    # The next stay is all there is of this day.
    await works(day, clock, person, 5)
    assert stays(await begin(shelf, clock, person)) != []
    await day.forget_before(at(18))
    assert (stays(day), shelf.written) == ([], {})


async def test_whoever_comes_back_while_it_is_erased_was_not_gone(
    shelf: Shelf, clock: Time, person: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    day = await begin(shelf, clock, person)
    day.look()
    await works(day, clock, person, 10)
    clock.passes(2)
    delete = shelf.delete

    async def takes_a_moment(name: str) -> None:
        person.touches()
        day.look()
        day.spoke()
        await delete(name)

    monkeypatch.setattr(shelf, "delete", takes_a_moment)
    await day.forget_before(at(14, 11))
    assert day.stay == (at(14), at(14, 12))
    await day.keep(now=True)
    again = await begin(shelf, clock, person)
    assert stays(again) == [(at(14), at(14, 12))]
    assert [page.marks for page in again.pages().values()] == [[at(14, 12)]]


async def test_what_was_erased_does_not_come_back(
    shelf: Shelf, clock: Time, person: Person, told: Told
) -> None:
    day = await begin(shelf, clock, person, told)
    day.look()
    await works(day, clock, person, 10)
    day.spoke()
    async with day.forget():
        shelf.written.clear()
    assert day.pages() == {}
    clock.passes(1)
    await day.close()
    assert shelf.written == {}
