"""What somebody's answers teach, from the rows that are kept of their days. The arithmetic itself has
tests of its own."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from cortex.application.clock import FakeClock
from cortex.services.presentation.words import Calendar
from cortex.services.watching.halves import Halves
from cortex.services.watching.learning import AGAIN_MS, LEAST, Learning
from cortex.storage.seen_store import SeenRow
from cortex.tests.unit.watching.test_halves import FIVE, Rows

HOUR = 3_600_000
DAY = 24 * HOUR
MONDAY = round(datetime(2026, 12, 21, 9, tzinfo=UTC).timestamp() * 1000)


class Person(Rows):
    """Works from nine to five, and is asked four times a day."""

    def __init__(self) -> None:
        super().__init__()
        self.clock = FakeClock(wall_unix_ms=MONDAY, mono_ns=10**15)
        self.words: list[tuple[int, int, str, int]] = []
        self.heard = 0
        self.learning = Learning(
            self.clock, self, Halves(self, self, lambda: Calendar(UTC)), changed=self._changed
        )

    def _changed(self) -> None:
        self.heard += 1

    def said(self, start_ms: int, end_ms: int) -> list[tuple[int, int, str, int]]:
        return [row for row in self.words if row[0] < end_ms and row[1] > start_ms]

    def is_at_it(self, moment: int, pulse: float) -> None:
        """For the half hour before then."""

        self.works(moment - 6 * FIVE, 6)
        self.seen += [SeenRow(moment - k * FIVE, 300, 100, 95, round(10 * pulse)) for k in range(6, 0, -1)]
        self.seen.sort()

    def says(self, moment: int, word: str) -> None:
        self.words.append((moment - 6 * FIVE, moment, word, moment + 5_000))

    def lives(self, days: int, word: Callable[[float], str], seed: int = 3) -> None:
        """Their pulse is what it is, and what they say follows from it, or does not."""

        dice = random.Random(seed)
        for day in range(days):
            for hour in (1, 3, 5, 7):
                moment = MONDAY + day * DAY + hour * HOUR
                pulse = dice.gauss(70, 6)
                self.is_at_it(moment, pulse)
                self.says(moment, word(pulse + dice.gauss(0, 1.5)))
        self.clock.advance(wall_ms=days * DAY + 8 * HOUR, monotonic_ns=1)


def by_the_pulse(pulse: float) -> str:
    return "hard" if pulse > 75 else "easy" if pulse < 65 else "usual"


async def test_it_begins_with_a_month_and_not_with_the_oldest_day_that_is_kept() -> None:
    """That one goes with every day, and what is shown would come and go with it."""

    person = Person()
    person.lives(200, by_the_pulse)
    first = [person.learning._answers()[0][1]]
    for _ in range(35):
        person.clock.advance(wall_ms=DAY, monotonic_ns=1)
        first.append(person.learning._answers()[0][1])
    assert len(set(first)) in (2, 3), "in five weeks it began anew once or twice"
    assert all(at > person.clock.unix_ms() - 185 * DAY for at in first[-1:])


async def test_a_few_answers_teach_nothing_yet() -> None:
    person = Person()
    person.lives(LEAST // 4 - 1, by_the_pulse)
    await person.learning.look()
    assert person.learning.taught.told == LEAST - 4 and not person.learning.taught.open
    assert person.learning.taught.of == 0 and person.learning.hard_since is None and person.heard == 1


async def test_what_can_be_learned_is_learned_and_said_of_the_present_half_hour() -> None:
    person = Person()
    person.lives(30, by_the_pulse)
    await person.learning.look()
    taught = person.learning.taught
    assert taught.told == 120 and taught.open and taught.right > taught.simple + 5
    assert taught.camera == "helps", "their pulse is all that says it"
    now = person.clock.unix_ms()
    person.is_at_it(now, 88)
    person.clock.advance(wall_ms=AGAIN_MS, monotonic_ns=1)
    person.is_at_it(person.clock.unix_ms(), 88)
    await person.learning.look()
    since = person.learning.hard_since
    assert since is not None
    person.clock.advance(wall_ms=AGAIN_MS, monotonic_ns=1)
    person.is_at_it(person.clock.unix_ms(), 89)
    await person.learning.look()
    assert person.learning.hard_since == since, "it goes on"
    person.clock.advance(wall_ms=HOUR, monotonic_ns=1)
    person.is_at_it(person.clock.unix_ms(), 60)
    await person.learning.look()
    assert person.learning.hard_since is None


async def test_where_there_is_nothing_to_learn_it_says_nothing() -> None:
    person, dice = Person(), random.Random(8)
    person.lives(30, lambda pulse: dice.choice(("easy", "usual", "usual", "hard")))
    await person.learning.look()
    assert person.learning.taught.told == 120 and not person.learning.taught.open
    person.is_at_it(person.clock.unix_ms(), 90)
    await person.learning.look()
    assert person.learning.hard_since is None


async def test_without_news_nothing_is_worked_out_again(monkeypatch: pytest.MonkeyPatch) -> None:
    person = Person()
    person.lives(8, by_the_pulse)
    await person.learning.look()
    threads: list[object] = []
    real = asyncio.to_thread

    async def counted(work: Callable[..., object], *about: object) -> object:
        threads.append(work)
        return await real(work, *about)

    monkeypatch.setattr(asyncio, "to_thread", counted)
    heard = person.heard
    for _ in range(20):
        person.clock.advance(wall_ms=10_000, monotonic_ns=1)
        await person.learning.look()
    assert threads == [] and person.heard == heard
    person.is_at_it(person.clock.unix_ms(), 70)
    person.says(person.clock.unix_ms(), "usual")
    await person.learning.look()
    assert [getattr(work, "__name__", "") for work in threads] == ["_learn", "expects"]
    assert person.learning.taught.told == 33


async def test_what_was_erased_is_not_learned_from_any_more() -> None:
    person = Person()
    person.lives(30, by_the_pulse)
    await person.learning.look()
    assert person.learning.taught.open
    person.words, person.by_five, person.seen = person.words[:8], {}, []
    person.learning.forget()
    assert person.learning.taught.told == 0 and person.learning.hard_since is None
    await person.learning.look()
    assert person.learning.taught.told == 0, "without numbers a word is no case"


async def test_of_two_words_about_one_time_the_later_counts() -> None:
    person = Person()
    person.lives(4, by_the_pulse)
    start, end, _, at = person.words[-1]
    person.words += [(start, end, "easy", at + 1), (start, end, "hard", at + 2), (start, end, "usual", at - 1)]
    assert person.learning._answers()[-1][2] == "hard" and len(person.learning._answers()) == 16


async def test_what_is_said_of_a_whole_afternoon_or_of_one_thing_is_no_case() -> None:
    person = Person()
    person.words = [(MONDAY, MONDAY + 5 * HOUR, "hard", MONDAY), (MONDAY, MONDAY + 6 * FIVE, "not one thing", MONDAY)]
    assert person.learning._answers() == ()


async def test_an_answer_that_comes_while_it_learns_is_not_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    person = Person()
    person.lives(8, by_the_pulse)
    real = asyncio.to_thread

    async def slow(work: Callable[..., object], *about: object) -> object:
        monkeypatch.setattr(asyncio, "to_thread", real)
        person.is_at_it(person.clock.unix_ms(), 70)
        person.says(person.clock.unix_ms(), "usual")
        return await real(work, *about)

    monkeypatch.setattr(asyncio, "to_thread", slow)
    await person.learning.look()
    assert person.learning.taught.told == 0
    await person.learning.look()
    assert person.learning.taught.told == 33
