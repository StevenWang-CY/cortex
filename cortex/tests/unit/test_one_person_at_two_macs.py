"""Somebody who goes from one of their Macs to the other: their work goes on there, and what the
estimate knows of them stays where they were.

Two whole daemons, linked at a real relay.
"""

from __future__ import annotations

import asyncio
import re
import signal
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.services.camera import Seen, Value
from cortex.services.presentation.words import MINUTE_MS
from cortex.tests.link.driver import until
from cortex.tests.support.linked import Patient, WholeMac, two_whole
from cortex.tests.support.played import CHROME
from cortex.tests.support.programs import Editor
from cortex.tests.support.socket import settled

MINUTE = 60.0
PULSE = Value(71.6, 0.95)
SHOP = "github.com/mira/shop"
SAYS = (b"hard going", b'"hard"', b"one piece", SHOP.encode(), b"parser.py")
"""In these words the estimate and what it was told would be told on."""


@pytest.fixture(scope="module")
def machine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Patient]:
    """On which the relay runs."""

    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program
    program.end(signal.SIGKILL)


@pytest.fixture
def relay(machine: Patient) -> str:
    return machine.address


@pytest.fixture(autouse=True)
def the_relay_may_have_another_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Time is played here, and the relay goes by the real one."""

    for module in ("stamps", "books", "node"):
        monkeypatch.setattr(f"cortex.link.{module}.MAX_APART_MS", 24 * 3_600_000)


async def works(at: WholeMac, other: WholeMac, minutes: int, presses: str = "") -> None:
    """In the editor of this Mac, while nobody touches the other. Only in the end do their hands
    rest, and that is a good moment for whatever has waited: the card on which they press. Then they
    lock the screen, and this Mac falls asleep."""

    editor = Editor(at.clock, "/work/shop/src/parser.py", repository=SHOP, folder="/work/shop")
    at.mac.touched, other.mac.touched = 4.0, None
    await at.mac.comes(editor)
    editor.comes_to_the_front()
    await at.mac.passes(minutes * MINUTE)
    other.clock.passes(minutes * MINUTE)
    # The other Mac and the relay go by the real time. They hear now that they are still at this one,
    # and that it needs its share of the hour.
    await at.is_used(12.0)
    await until(lambda: at.parts.spending.may_speak().may)
    await at.parts.suggestions.look()
    await settled()
    if presses:
        await at.window.press(presses)
    editor.comes_to_the_front(gone=True)
    at.mac.played.locked = True
    at.parts.day.look()
    await at.sharing.settle()
    await at.link.falls_asleep()
    at.mac.played.locked = False


def said(mac: WholeMac) -> list[str]:
    return [card.title for card in mac.window.cards]


async def test_whoever_goes_to_the_other_mac_has_had_no_break(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await works(studio, book, 60)
        assert studio.window.views == [], "they have worked for an hour"
        await until(lambda: book.parts.breaks.lately().worked > 59 * MINUTE_MS)
        book.window.say("SAID_ACT", word="hard")
        await works(book, studio, 11)
        assert said(book) == ["One hour ten without a break."], "fifty minutes are enough now"
        await until(lambda: studio.link.state.marks)
        studio.clock.passes(MINUTE)
        spoke = studio.parts.today.since_spoke()
        assert spoke is not None and spoke < 2 * MINUTE, "there it is known that something was said"
        assert studio.window.views == []


async def test_not_now_holds_for_the_day_at_both_of_them(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await works(studio, book, 155, presses="not_now")
        assert said(studio) == ["Two hours thirty-five without a break."]
        await until(lambda: book.link.state.marks and book.parts.breaks.lately().worked > 150 * MINUTE_MS)
        await works(book, studio, 30)
        assert not book.parts.quiet.on and book.parts.breaks.lately().worked > 180 * MINUTE_MS
        assert book.window.views == [], "it was offered today, and they have said what they think of it"


async def test_a_film_that_goes_on_alone_does_not_keep_them_there(
    tmp_path: Path, relay: str, machine: Patient
) -> None:
    """They have left it at one Mac and read at the other. The line is where their hands are, and so
    is whatever Cortex has to say."""

    async with two_whole(tmp_path, relay) as (studio, book):

        async def passes(minutes: float, at: WholeMac) -> None:
            """At both Macs and at the relay. Somebody is at this one."""

            other = book if at is studio else studio
            for _ in range(round(2 * minutes)):
                machine.passes(MINUTE / 2)
                await at.mac.passes(MINUTE / 2)
                other.clock.passes(MINUTE / 2)
                other.parts.day.look()
                if at is book:
                    await book.is_used(20.0)

        studio.mac.played.front, studio.mac.played.plays = CHROME, True
        studio.mac.touched, book.mac.touched = None, 20.0
        await studio.is_used()
        await passes(9, at=studio)
        begun, watched = studio.parts.day.stay or (0, 0)
        assert watched - begun >= 8 * MINUTE_MS, "whoever watches it is there"
        told = studio.link._idle()
        assert told is not None and told >= 9 * MINUTE, "the other Macs hear of hands alone"

        await book.is_used()
        await until(lambda: studio.link.is_elsewhere)
        left = studio.clock.unix_ms()
        await passes(15, at=book)
        assert studio.link.is_elsewhere and not studio.link.speaks
        assert studio.parts.day.stay is None or studio.parts.day.stay[1] <= left
        there = book.parts.day.stay
        assert there is not None and there[1] - there[0] >= 14 * MINUTE_MS


async def test_a_camera_that_sees_them_type_at_the_other_mac_does_not_keep_them_here(
    tmp_path: Path, relay: str, machine: Patient
) -> None:
    """Both stand on one desk. The person is where their hands are, and that Mac may speak."""

    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.mac.chooses(look_at_work=True)
        eyes = studio.mac.eyes
        eyes.now = lambda: studio.clock.continuous_ns() / 1e9

        async def types(minutes: float, at: WholeMac) -> int:
            """Returns how many looks have found that this Mac may speak."""

            may = 0
            for _ in range(round(6 * minutes)):
                machine.passes(10)
                for mac in (studio, book):
                    for _ in range(2):
                        mac.clock.passes(5)
                        if mac is studio and eyes.is_open:
                            eyes.sees(Seen(eyes.now(), 5.0, 1.0, pulse=PULSE, heard=PULSE))
                    if mac is at:
                        mac.mac.played.was_left(1.0)
                    mac.parts.day.look()
                    await mac.parts.suggestions.look()
                    mac.link.look_now()
                await machine.has_had_a_turn()
                await settled()
                may += at.link.speaks
            return may

        await studio.is_used()
        await types(2, at=studio)
        await until(lambda: studio.link.speaks)
        assert eyes.is_open
        left = studio.clock.unix_ms()
        assert await types(8, at=book) >= 40, "of forty-eight"
        assert studio.link.is_elsewhere and not eyes.is_open
        stays = studio.parts.today.stays()
        assert studio.parts.day.stay is None or studio.parts.day.stay[1] < left + MINUTE_MS, stays
        there = book.parts.day.stay
        assert there is not None and there[1] - there[0] > 7 * MINUTE_MS
        await types(1, at=studio)
        await until(lambda: studio.link.speaks and eyes.is_open)

        await studio.sharing.settle()
        await book.sharing.settle()
        rows = studio.parts.sight.between(0, 1 << 60)
        assert any(row.pulse for row in rows), "and nothing of what it has seen is known at the other"
        assert book.parts.sight.between(0, 1 << 60) == [] and not book.parts.settings.now.look_at_work
        told = f"{book.window.heard} {book.link.state}"
        assert not re.search(r"\b71\d\b|71\.6|estimate_seen", told)


async def test_what_the_estimate_knows_of_them_does_not_come_along(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        studio.window.say("GOAL_SET", title="Write a book")
        studio.window.say("SAID_ACT", word="hard")
        await works(studio, book, 60)
        assert said(studio) == ["Fifty-nine minutes without a break."], "sooner, because they said so"
        await until(lambda: book.link.state.stretches and book.link.state.marks)
        await until(lambda: book.parts.goals.title == "Write a book")
        there, here = studio.parts.following, book.parts.following
        now = book.clock.unix_ms() + 1
        assert there.of(0, now).pieces and there.their_word() is not None
        assert here.of(0, now).pieces == [] and here.their_word() is None
        assert not any("Last on it" in day.detail for day in book.window.days)
        digest = studio.parts.names.digest(SHOP).encode()
        kept = b"".join(map(_what_is_in, book.folder.rglob("*")))
        told = str(book.window.heard).encode()
        assert b"Write a book" in kept and b"Write a book" in told
        for word in (*SAYS, digest):
            assert word not in kept and word not in told, word


def _what_is_in(path: Path) -> bytes:
    """Nothing, if it is a folder, or gone since: the journal of the database is there only while
    somebody writes."""

    try:
        return path.read_bytes()
    except (IsADirectoryError, FileNotFoundError):
        return b""
