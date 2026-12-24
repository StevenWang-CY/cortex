"""The estimate against the slow one, on histories that nobody would think of.

Somebody goes from one thing to the next in no order, for lengths that lie around every
limit there is. They read and write, leave, lock the screen, are called, let the Mac sleep and
set its clock. Windows come to the front by themselves. In between the two are asked how it is.
``CORTEX_HISTORIES=100000`` looks further.
"""

from __future__ import annotations

import os
import random

import pytest

from cortex.tests.unit.estimate.kept import NINE, Desk
from cortex.tests.unit.estimate.slow import AsOf, Event, Piece, as_of

HISTORIES = int(os.environ.get("CORTEX_HISTORIES", "2000"))
THINGS = (
    ("parser", "work"), ("letter", "work"), ("terminal", "tool"), ("mail", "aside"),
    ("docs", "help"), ("search", "help"), ("simulator", "tool"), ("news", "aside"),
    ("paper", "help"), ("news", "help"),
)
LENGTHS = (
    1, 1, 2, 3, 10, 30, 45, 59, 60, 61, 90, 119, 120, 121, 180, 250, 299, 300, 301, 400, 599,
    600, 601, 900,
)
TOUCHES = 7, 30, 60, 119, 120, 121, 250, 299, 300, 9999
FIVE = 300


class History:
    """What happens, told to both, with their answers compared at every step."""

    def __init__(self, dice: random.Random) -> None:
        self.dice = dice
        self.desk = Desk(NINE + dice.randrange(86_400) * 1000)
        self.began = round(self.desk.seconds)
        self.events: list[Event] = []
        self.front: tuple[str | None, str, bool] = None, "work", False
        self.held: str | None = None
        self.sure_until = 0
        self.fives: dict[int, tuple[int, bool]] = {}
        self.clock_was_set = False

    @property
    def now(self) -> int:
        return round(self.desk.seconds) - self.began

    def play(self, seconds: int) -> None:
        things = THINGS[: self.dice.choice((3, 5, 10))]
        # Half of them have busy hands. Of the others little is known.
        touches = TOUCHES[: self.dice.choice((3, 10))]
        while self.now < seconds:
            what = self.dice.random()
            if what < 0.60:
                self.turn(*self.dice.choice(things), self.dice.random() < 0.3)
            elif what < 0.65:
                self.turn(None, "work", self.dice.random() < 0.3)
            elif what < 0.72:
                self.gone(self.dice.choice(("nobody there", "on a call", "paused")))
            elif what < 0.76:
                self.sleep(self.dice.choice((5, 60, 200, 299, 1000)))
            elif what < 0.80:
                self.set_the_clock(self.dice.choice((-7200, -301, -61, 45, 300, 3600)))
            elif what < 0.85:
                self.ask()
            self.pass_by(self.dice.choice(LENGTHS), self.dice.choice(touches))
            if self.held and self.dice.random() < 0.7:
                self.desk.estimate.back()
                self.held = None
        self.pass_by(301, 9999)
        self.ask()

    def turn(self, thing: str | None, role: str, reading: bool) -> None:
        self.desk.estimate.turn(thing, role, reading=reading)
        front = (thing, role, reading) if thing else (None, "aside", reading)
        if front != self.front:
            self.front = front
            self.events.append(Event(self.now, "turn", thing or "", *front[1:]))

    def gone(self, why: str) -> None:
        self.desk.estimate.gone(why)
        self.held = self.held if why == "nobody there" else why
        self.happened("gone")
        if why == "paused":
            self.turn(None, "aside", False)

    def pass_by(self, seconds: int, touch_every: int) -> None:
        while seconds:
            step = min(seconds, touch_every)
            self.desk.pass_by(step)
            seconds -= step
            if step == touch_every:
                self.desk.estimate.here()
                if self.held is None:
                    self.happened("here")

    def sleep(self, seconds: int) -> None:
        """Nobody says so. It shows in the clocks at the next call."""

        self.events.append(Event(self.now, "gone"))
        self.desk.clock.sleep(seconds * 1000)
        self.ask()

    def set_the_clock(self, seconds: int) -> None:
        self.ask()
        self.desk.clock.jump_wall(seconds * 1000)
        self.clock_was_set = True
        self.ask()

    def happened(self, kind: str) -> None:
        self.events.append(Event(self.now, kind))
        self.see_to_fives()

    def see_to_fives(self) -> None:
        """Every five minutes that are over, by the clock on the wall as it is now."""

        wall = self.desk.wall_ms // 1000
        for ago in range(self.now - self.sure_until - 1, -1, -1):
            if (wall - ago) % FIVE == 0:
                slow = as_of(self.events, self.now - ago, self.now)
                if slow.undivided is not None or slow.aside:
                    row = round(100 * (slow.undivided or 0.01)), slow.aside
                    self.fives[(wall - ago - FIVE) * 1000] = row
        self.sure_until = self.now

    def ask(self) -> None:
        now, slow = self.desk.estimate.now(), as_of(self.events, self.now)
        if not slow.there:
            # If somebody is there, nobody can tell yet for how long.
            self.see_to_fives()
        undivided = slow.undivided if slow.there else None
        assert now.undivided == pytest.approx(undivided, abs=1e-12)
        assert now.unknown == (None if undivided is not None else self.unknown(slow))
        assert now.deep == slow.deep
        assert self.piece(now.piece) == self.named(slow.piece)
        assert self.desk.rows.by_five == self.fives
        told = self.desk.estimate.day(0, 1 << 60)
        assert {(five.start_ms, round(100 * five.undivided), five.aside) for five in told.fives} == {
            (at, *row) for at, row in self.fives.items()
        }
        if not self.clock_was_set:
            assert [self.piece(piece) for piece in told.pieces] == self.long(slow)

    # -- in the seconds of the slow one ---------------------------------------------

    def unknown(self, slow: AsOf) -> str:
        if not slow.there:
            return self.held or "nobody there"
        return "too little seen" if self.front[0] else "not told"

    def piece(self, piece) -> tuple[int, int, int] | None:
        if piece is None:
            return None
        begin = self.desk.wall_ms - self.now * 1000
        return (piece.start_ms - begin) // 1000, (piece.end_ms - begin) // 1000, piece.seconds

    @staticmethod
    def named(piece: Piece | None) -> tuple[int, int, int] | None:
        """Nobody hears of a piece with something that does not say what it is."""

        return piece[:3] if piece and piece.thing else None

    def long(self, slow: AsOf) -> list[tuple[int, int, int] | None]:
        pieces = slow.over if slow.piece is None else [*slow.over, slow.piece]
        return [self.named(piece) for piece in pieces if piece.thing and piece.known >= 900]


@pytest.mark.parametrize("part", range(10))
def test_both_say_the_same_of_every_history(part: int) -> None:
    for number in range(part, HISTORIES, 10):
        history = History(random.Random(number))
        try:
            history.play(random.Random(-number).choice((600, 1500, 2500, 2500, 4000)))
        except AssertionError as error:
            raise AssertionError(f"history {number} at {history.now} s") from error
