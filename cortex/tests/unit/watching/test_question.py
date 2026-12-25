"""When somebody is asked how it was, and when they are left alone."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.views import QuestionView, SaidAct
from cortex.services.watching.question import (
    A_DAY,
    APART_MS,
    HELD_MS,
    IN_VAIN,
    STAYS_MS,
    Question,
)

MINUTE = 60_000
DAY = 24 * 60 * MINUTE
NINE = 1_900_000_000_000 // DAY * DAY + 9 * 60 * MINUTE


class Kept:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    async def get_json(self, key: str) -> dict[str, Any] | None:
        return self.rows.get(key)

    async def set_json(self, key: str, value: dict[str, Any], *, firm: bool = False) -> None:
        self.rows[key] = value

    def again(self, write: object, why: Exception) -> None:
        raise why


class Gate:
    def __init__(self) -> None:
        self.is_closed = False
        self.shown = 0

    def closed(self) -> object | None:
        return "quiet" if self.is_closed else None

    def is_shown(self) -> None:
        self.shown += 1


class Worker:
    """Works all the while, and rests their hands."""

    def __init__(self, store: Kept | None = None, clock: FakeClock | None = None) -> None:
        self.clock = clock or FakeClock(wall_unix_ms=NINE, mono_ns=10**15)
        self.wanted, self.busy, self.watches, self.hands = True, False, False, 20.0
        self.worked, self.dice = 30 * MINUTE, 0.0
        self.gate = Gate()
        self.told: list[QuestionView] = []
        self.store = store or Kept()
        self.question = Question(
            self.store, self.clock, wanted=lambda: self.wanted, worked=lambda since: self.worked,
            began=lambda: self.clock.unix_ms() // DAY * DAY, gate=self.gate, busy=lambda: self.busy,
            watches=lambda: self.watches, hands=lambda: self.hands, say=self.told.append,
            dice=lambda: self.dice,
        )  # fmt: skip

    async def passes(self, minutes: float) -> None:
        for _ in range(round(minutes * 6)):
            self.clock.advance(wall_ms=10_000, monotonic_ns=10 * 10**9)
            await self.question.look()

    async def works_until_asked(self, minutes: float) -> None:
        """Within so many minutes."""

        for _ in range(round(minutes * 6)):
            await self.passes(1 / 6)
            if self.question.now is not None:
                return
        raise AssertionError("nobody has asked")

    async def answers(self, word: str = "usual") -> None:
        view = self.question.now
        assert view is not None
        await self.question.heard(SaidAct.model_validate({"word": word, "start": view.start, "end": view.end}))

    @property
    def times(self) -> list[int]:
        """Minutes after nine at which they were asked."""

        return [round((view.end - NINE) / MINUTE) for view in self.told if view.id]


async def test_it_asks_about_the_last_half_hour_and_goes_by_itself() -> None:
    worker = Worker()
    await worker.passes(0.2)
    [view] = worker.told
    assert view.title == "How was the last half hour?" and view.end - view.start == 30 * MINUTE
    assert [word.word for word in view.answers] == ["easy", "usual", "hard"]
    assert "Cortex learns from your answers" in view.text and worker.gate.shown == 1
    assert view.ends == view.end + STAYS_MS
    await worker.passes((STAYS_MS + HELD_MS) / MINUTE + 0.2)
    assert [one.id for one in worker.told] == [view.id, ""] and worker.question.now is None
    revs = [one.rev for one in worker.told]
    assert revs == sorted(set(revs))


async def test_what_it_is_for_is_said_once() -> None:
    worker = Worker()
    await worker.passes(80)
    first, second = [view for view in worker.told if view.id]
    assert first.text and not second.text


async def test_nobody_is_asked_who_has_not_switched_it_on() -> None:
    worker = Worker()
    worker.wanted = False
    await worker.passes(200)
    assert worker.told == []


async def test_nobody_is_asked_how_a_film_was() -> None:
    """Neither during it nor soon after it. One that begins takes the question away."""

    worker = Worker()
    await worker.passes(0.2)
    assert worker.question.now is not None
    worker.watches = True
    await worker.passes(0.2)
    assert worker.question.now is None, "at once, and not when its own time is over"
    await worker.passes(100)
    assert worker.times == [0]
    worker.watches = False
    await worker.passes(19.5)
    assert worker.times == [0]
    await worker.passes(1)
    assert worker.times == [0, 120]


async def test_there_is_an_hour_and_a_quarter_between_two_and_not_always_the_same() -> None:
    worker = Worker()
    for dice in (0.0, 0.5, 1.0, 0.0):
        worker.dice = dice
        await worker.works_until_asked(2 * APART_MS / MINUTE + 1)
        await worker.answers()
    apart = [b - a for a, b in zip(worker.times, worker.times[1:], strict=False)]
    assert apart == [pytest.approx(75, abs=1), pytest.approx(112, abs=2), pytest.approx(150, abs=2)]


async def test_five_times_a_day_and_the_next_day_again() -> None:
    worker = Worker()
    for _ in range(A_DAY):
        await worker.works_until_asked(80)
        await worker.answers()
    await worker.passes(7 * 60)
    assert len(worker.times) == A_DAY
    worker.clock.advance(wall_ms=9 * 60 * MINUTE, monotonic_ns=9 * 3600 * 10**9)
    await worker.works_until_asked(1)


async def test_whoever_lets_three_go_is_asked_once_a_day_until_they_answer() -> None:
    worker = Worker()
    await worker.passes(9 * 60)
    assert len(worker.times) == IN_VAIN
    for _ in range(2):
        worker.clock.advance(wall_ms=15 * 60 * MINUTE, monotonic_ns=15 * 3600 * 10**9)
        await worker.passes(9 * 60)
    assert len(worker.times) == IN_VAIN + 2
    worker.clock.advance(wall_ms=15 * 60 * MINUTE, monotonic_ns=15 * 3600 * 10**9)
    await worker.passes(0.2)
    await worker.answers()
    await worker.passes(8 * 60)
    assert len(worker.times) > IN_VAIN + 4


@pytest.mark.parametrize("what", ["hands at work", "a card", "quiet", "hardly any work"])
async def test_it_waits_until_nothing_is_in_the_way(what: str) -> None:
    worker = Worker()
    worker.hands = 2.0 if what == "hands at work" else 20.0
    worker.busy, worker.gate.is_closed = what == "a card", what == "quiet"
    worker.worked = 10 * MINUTE if what == "hardly any work" else 30 * MINUTE
    await worker.passes(30)
    assert worker.told == [] and worker.gate.shown == 0
    worker.hands, worker.busy, worker.gate.is_closed, worker.worked = 20.0, False, False, 30 * MINUTE
    await worker.passes(0.2)
    assert len(worker.times) == 1


async def test_it_makes_room_for_a_card_and_for_a_pause() -> None:
    worker = Worker()
    await worker.passes(0.2)
    worker.busy = True
    await worker.passes(0.2)
    assert worker.question.now is None and worker.told[-1].id == ""
    worker.busy = False
    await worker.passes(80)
    assert worker.question.now is not None or len(worker.times) == 2
    worker.question.stop()
    assert worker.question.now is None


async def test_an_answer_that_comes_after_the_window_has_gone_counts() -> None:
    worker = Worker()
    await worker.passes(0.2)
    view = worker.question.now
    assert view is not None
    await worker.passes(2)
    await worker.question.heard(SaidAct(word="easy", start=view.start, end=view.end))
    assert worker.question._asked[-1].answered
    assert [one.id for one in worker.told] == [view.id, ""], "and nobody hears twice that it has gone"


async def test_whoever_says_it_by_themselves_is_not_asked_for_a_while() -> None:
    worker = Worker()
    await worker.question.heard(SaidAct(word="hard"))
    await worker.passes(74)
    assert worker.told == []
    await worker.passes(2)
    assert len(worker.times) == 1


async def test_that_something_was_not_one_thing_is_no_answer() -> None:
    worker = Worker()
    await worker.passes(0.2)
    view = worker.question.now
    assert view is not None
    await worker.question.heard(SaidAct(word="not one thing", start=view.start, end=view.end))
    await worker.question.heard(SaidAct(word="hard", take_back=True))
    assert worker.question.now is view and not worker.question._asked[-1].answered


async def test_after_a_new_start_it_knows_when_it_has_asked() -> None:
    worker = Worker()
    await worker.passes(0.2)
    await worker.answers()
    again = Worker(worker.store, worker.clock)
    await again.question.load()
    await again.passes(74)
    assert again.told == []
    await again.passes(2)
    assert len(again.times) == 1 and not again.told[0].text


async def test_a_clock_that_was_set_back_does_not_silence_it_for_ever() -> None:
    worker = Worker()
    await worker.passes(0.2)
    await worker.answers()
    worker.clock.wall_unix_ms -= 3 * DAY
    await worker.works_until_asked(1)


async def test_what_is_erased_is_not_known_any_more() -> None:
    worker = Worker()
    await worker.passes(0.2)
    async with worker.question.forget():
        pass
    assert worker.question.now is None and worker.question._asked == []
    await worker.passes(80)
    assert worker.told[-1].text or worker.told[-2].text, "and it says anew what it is for"
    await worker.question.forget_between(0, worker.clock.unix_ms() + 1)
    assert worker.question._asked == [] and worker.store.rows["question"]["asked"] == []
