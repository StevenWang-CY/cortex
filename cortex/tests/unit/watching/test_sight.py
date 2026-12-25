"""What becomes of each word that the camera says."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

import pytest

from cortex.application.clock import FakeClock
from cortex.services.camera import Lids, Seen, Value
from cortex.services.watching.sight import FIVE_MS, FRESH, SeenNow, Sight
from cortex.storage.database import StorageError
from cortex.storage.seen_store import SeenRow

NINE = 1_800_000_000_000 // 86_400_000 * 86_400_000 + 9 * 3_600_000
SCREEN, PHONE = (0.02, 0.6), (0.05, 1.1)


class Rows:
    """What a store keeps, without a disk."""

    def __init__(self) -> None:
        self.kept: dict[int, SeenRow] = {}
        self.writes = 0
        self.is_broken = False

    async def load(self) -> None:
        if self.is_broken:
            raise StorageError("it cannot be read")

    def between(self, start_ms: int, end_ms: int) -> list[SeenRow]:
        return [row for at, row in sorted(self.kept.items()) if start_ms <= at < end_ms]

    def keep(self, row: SeenRow) -> None:
        self.kept[row.start_ms] = row
        self.writes += 1

    async def erase(self, start_ms: int, end_ms: int) -> None:
        self.kept = {at: row for at, row in self.kept.items() if not start_ms <= at < end_ms}

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        yield
        self.kept.clear()

    async def written(self) -> None:
        pass


class Eyes:
    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=NINE, mono_ns=10**15)
        self.rows = Rows()
        self.hands: float | None = 1.0
        self.away: list[bool] = []
        self.sight = Sight(self.clock, self.rows, hands=lambda: self.hands, looks_away=self.away.append)  # type: ignore[arg-type]

    def pass_by(self, seconds: float) -> None:
        self.clock.advance(wall_ms=round(1000 * seconds), monotonic_ns=round(1e9 * seconds))

    def see(self, seconds: float, there: float | None = 1.0, **more: object) -> None:
        for _ in range(round(seconds / 5)):
            self.pass_by(5)
            now = self.clock.continuous_ns() / 1e9
            self.sight.hear(Seen(now, 5.0, there, **{"way": SCREEN if there else None, **more}))  # type: ignore[arg-type]

    @property
    def last(self) -> SeenRow:
        return self.rows.between(0, 1 << 60)[-1]


@pytest.fixture
def eyes() -> Eyes:
    return Eyes()


async def test_a_dark_room_says_nothing_about_who_is_there(eyes: Eyes) -> None:
    eyes.see(60)
    eyes.see(60, there=None)
    assert eyes.sight.now() == SeenNow(None)
    await eyes.sight.close()
    assert (eyes.last.looked, eyes.last.there) == (60, 100), "the dark minute is no minute without them"


async def test_of_the_dark_alone_nothing_is_kept(eyes: Eyes) -> None:
    eyes.see(300, there=None)
    await eyes.sight.close()
    assert eyes.rows.kept == {}


async def test_the_camera_may_close_and_open_within_the_same_five_minutes(eyes: Eyes) -> None:
    """On battery it does so all the time."""

    eyes.see(60, breathing=Value(14, 0.9))
    eyes.sight.rest()
    assert eyes.last.looked == 60 and eyes.sight.now() == SeenNow()
    eyes.pass_by(120)
    eyes.see(60, breathing=Value(16, 0.9))
    eyes.sight.rest()
    assert len(eyes.rows.kept) == 1 and (eyes.last.looked, eyes.last.breathing) == (120, 150)


async def test_five_minutes_have_the_pulse_that_all_readings_say_together(eyes: Eyes) -> None:
    """None of them is sure, and one that is sure says something else."""

    for _ in range(28):
        eyes.see(10, heard=Value(71, 0.5))
    eyes.see(10, heard=Value(118, 0.95), pulse=Value(118, 0.95))
    await eyes.sight.close()
    assert eyes.last.pulse == pytest.approx(710, abs=10)


async def test_if_they_do_not_agree_five_minutes_have_none(eyes: Eyes) -> None:
    for turn in range(29):
        eyes.see(10, heard=Value((62, 95, 124)[turn % 3], 0.6))
    await eyes.sight.close()
    assert eyes.last.pulse is None and eyes.last.looked == 290


async def test_on_battery_a_sure_one_counts_once_another_has_borne_it_out(eyes: Eyes) -> None:
    def a_minute(rate: float) -> int | None:
        eyes.see(60, heard=None)
        eyes.see(5, heard=Value(rate, 0.95), pulse=Value(rate, 0.95))
        eyes.sight.rest()
        eyes.pass_by(235)
        return eyes.last.pulse

    assert [a_minute(rate) for rate in (70, 75, 120, 71, 58, 100)] == [None, 750, None, 710, None, None]
    eyes.pass_by(20 * 60)
    assert a_minute(99) is None, "that is too long ago to bear out anything"


async def test_the_sure_ones_of_the_same_five_minutes_do_not_bear_out_each_other(eyes: Eyes) -> None:
    for _ in range(3):
        eyes.see(5, heard=Value(120, 0.95), pulse=Value(120, 0.95))
        eyes.sight.rest()
        eyes.pass_by(30)
    assert eyes.last.pulse is None


async def test_each_five_minutes_begin_with_the_clock_on_the_wall(eyes: Eyes) -> None:
    eyes.pass_by(200)
    eyes.see(600)
    await eyes.sight.close()
    assert [at - NINE for at in eyes.rows.kept] == [0, FIVE_MS, 2 * FIVE_MS]
    assert sum(row.looked for row in eyes.rows.kept.values()) == 600


async def test_a_pulse_of_before_is_not_that_of_now(eyes: Eyes) -> None:
    eyes.see(5, pulse=Value(70, 0.9), breathing=Value(14, 0.9))
    eyes.see(FRESH - 5)
    assert (eyes.sight.now().pulse, eyes.sight.now().breathing) == (70, 14)
    eyes.see(10)
    assert (eyes.sight.now().pulse, eyes.sight.now().breathing) == (None, None)


async def test_when_nothing_was_said_for_a_while_nothing_is_known(eyes: Eyes) -> None:
    eyes.see(30)
    assert eyes.sight.now().there
    eyes.pass_by(16)
    assert eyes.sight.now() == SeenNow()


async def test_nobody_has_looked_away_who_had_a_hand_at_work(eyes: Eyes) -> None:
    eyes.see(25 * 60)
    eyes.hands = 60.0
    eyes.see(10, way=PHONE)
    assert not any(eyes.away) and eyes.sight.now().looks_away is False
    eyes.see(5, way=PHONE)
    assert eyes.away[-1] and eyes.sight.now().looks_away
    eyes.hands = 2.0
    eyes.see(5, way=PHONE)
    assert not eyes.away[-1], "whatever they look at, they work on it"
    eyes.hands = None
    eyes.see(15, way=PHONE)
    assert eyes.away[-1], "and who cannot tell about the hands has said nothing about them"
    eyes.sight.rest()
    assert not eyes.away[-1], "a camera that is closed sees nobody look anywhere"


async def test_for_how_much_of_the_time_the_eyes_were_closed_is_a_part_of_the_row(eyes: Eyes) -> None:
    eyes.see(140, lids=Lids(5.0, 0.25))
    eyes.see(100)
    eyes.see(50, lids=Lids(2.5, 1.25))
    await eyes.sight.close()
    assert eyes.last.eyes_closed == round(1000 * (28 * 0.25 + 10 * 1.25) / (28 * 5 + 10 * 2.5))


async def test_of_less_than_a_minute_nothing_is_said_about_the_eyes(eyes: Eyes) -> None:
    eyes.see(55, lids=Lids(5.0, 0.25))
    eyes.see(235)
    await eyes.sight.close()
    assert eyes.last.eyes_closed is None


async def test_whoever_looks_down_at_a_phone_has_not_closed_their_eyes(eyes: Eyes) -> None:
    eyes.see(25 * 60, lids=Lids(5.0, 0.1))
    eyes.hands = 60.0
    eyes.see(290, way=PHONE, lids=Lids(5.0, 4.0))
    await eyes.sight.close()
    assert eyes.last.eyes_closed is None and (eyes.last.at_screen or 0) <= 2


async def test_what_cannot_be_read_does_not_keep_it_from_beginning(eyes: Eyes) -> None:
    eyes.rows.is_broken = True
    await eyes.sight.load()
    eyes.see(30)
    assert eyes.sight.now().there


async def test_after_it_was_forgotten_not_even_the_place_of_the_screens_is_known(eyes: Eyes) -> None:
    eyes.see(25 * 60)
    assert eyes.sight.now().looks_away is False
    await eyes.sight.begin_anew()
    assert eyes.rows.kept == {}
    eyes.see(5)
    assert eyes.sight.now() == SeenNow(True)
    await eyes.sight.close()
    assert eyes.last.looked == 5, "nor what these five minutes had before"


async def test_what_is_known_of_now_goes_only_with_the_time_it_is_from(eyes: Eyes) -> None:
    eyes.see(25 * 60)
    await eyes.sight.forget_between(NINE - 86_400_000, NINE)
    eyes.see(60)
    assert eyes.sight.now().looks_away is False
    await eyes.sight.forget_between(NINE, NINE + 60_000)
    eyes.see(60)
    assert eyes.sight.now().looks_away is None, "where the screens are was known from then, too"
    await eyes.sight.forget_between(NINE + 26 * 60_000, NINE + 27 * 60_000)
    eyes.see(5)
    await eyes.sight.close()
    assert [row.start_ms - NINE for row in eyes.rows.between(0, 1 << 60)] == [
        minutes * 60_000 for minutes in (5, 10, 15, 20, 25)
    ]  # fmt: skip
    assert eyes.last.looked == 5, "of the present five minutes only what came after that"


async def test_only_what_was_kept_for_long_enough_goes(eyes: Eyes) -> None:
    eyes.see(900)
    before: Sequence[SeenRow] = eyes.sight.between(0, 1 << 60)
    await eyes.sight.forget_before(NINE)
    assert eyes.sight.between(0, 1 << 60) == before
    await eyes.sight.forget_before(NINE + FIVE_MS)
    assert eyes.sight.between(0, 1 << 60) == before[1:]
