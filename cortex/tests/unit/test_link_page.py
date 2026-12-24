"""The page "Your Macs", as somebody uses it on two Macs: what it says, and what each press does."""

from __future__ import annotations

import asyncio
import signal
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.schemas.views import MacsView
from cortex.link.connection import dial
from cortex.link.meeting import Host
from cortex.services.macs import Macs, Refused
from cortex.tests.link.driver import DOOR_KEY, until
from cortex.tests.support.linked import Patient, WholeMac, two_whole


@pytest.fixture(scope="module")
def relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


@pytest.fixture
async def own(tmp_path: Path) -> AsyncIterator[Patient]:
    """A relay for a test that wants to stop it."""

    (tmp_path / "relay").mkdir()
    program = Patient(tmp_path / "relay")
    await program.start()
    yield program
    program.end(signal.SIGKILL)


@pytest.fixture
async def studio(tmp_path: Path) -> AsyncIterator[WholeMac]:
    mac = await WholeMac(tmp_path, "Mac Studio").begins()
    yield mac
    await mac.parts.macs.close()
    await mac.dies()


@pytest.fixture
async def book(tmp_path: Path) -> AsyncIterator[WholeMac]:
    mac = await WholeMac(tmp_path, "MacBook").begins()
    yield mac
    await mac.parts.macs.close()
    await mac.dies()


def page(mac: WholeMac) -> MacsView:
    """As the window has it."""

    return MacsView.model_validate(mac.macs)


def pressing(mac: WholeMac) -> Macs:
    return mac.parts.macs


def code_of(mac: WholeMac) -> str:
    invitation = page(mac).invitation
    assert invitation is not None
    return invitation.code


async def reads(mac: WholeMac, title: str) -> MacsView:
    """Wait until the page says this about a trouble."""

    await until(lambda: (trouble := page(mac).trouble) is not None and trouble.title == title)
    return page(mac)


# -- alone ----------------------------------------------------------------------------


async def test_a_mac_by_itself_says_what_it_is(studio: WholeMac) -> None:
    await until(lambda: page(studio).macs[0].label == "Mac Studio")
    view = page(studio)
    assert view.state == "alone" and view.trouble is None and view.relay == ""
    assert (view.shares_day, view.shares_goals, view.shares_workspace) == (True, True, False)
    assert studio.pocket.asked == 0
    # It was found out once, and is written down. A window takes nothing older than what it has.
    studio.clock.passes(1)
    await studio.dies()
    await studio.begins()
    assert page(studio).macs[0].label == "Mac Studio" and page(studio).rev > view.rev


# -- letting one in ---------------------------------------------------------------------


async def test_two_macs_are_linked_by_a_code_and_a_yes(
    studio: WholeMac, book: WholeMac, relay: str
) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).state == "inviting")
    view = page(studio)
    assert view.relay == relay and view.arrival is None
    assert view.invitation is not None
    assert 9 * 60_000 < view.invitation.until - studio.clock.unix_ms() <= 10 * 60_000

    # As it was read aloud: in small letters, and without the dashes.
    await pressing(book).join(relay, code_of(studio).lower().replace("-", " "))
    await until(lambda: page(book).state == "joining")
    await until(lambda: page(studio).arrival is not None)
    arrival = page(studio).arrival
    assert arrival is not None
    assert (arrival.label, arrival.model) == ("MacBook", "MacBook with an Apple M4")
    assert not studio.link.belongs, "nothing has begun before somebody says yes"

    await pressing(studio).answer(True)
    for mac, other in ((studio, "MacBook"), (book, "Mac Studio")):
        await until(lambda mac=mac: page(mac).state == "connected" and page(mac).macs[1:])
        await until(lambda mac=mac, other=other: page(mac).macs[1].label == other)
        await until(lambda mac=mac: page(mac).macs[1].connected)
        view = page(mac)
        assert view.invitation is None and view.arrival is None and view.trouble is None
        assert view.relay == relay and view.line == f"Connected through {relay}."


async def test_a_third_one_needs_no_address_and_no_key(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, _):
        third = await WholeMac(tmp_path, "MacBook Air").begins()
        try:
            await pressing(studio).show_code()
            await until(lambda: page(studio).invitation is not None)
            await pressing(third).join(relay, code_of(studio))
            await until(lambda: page(studio).arrival is not None)
            await pressing(studio).answer(True)
            await until(lambda: len(page(studio).macs) == 3 and page(third).state == "connected")
        finally:
            await pressing(third).close()
            await third.dies()


async def test_when_there_is_no_room_nobody_is_sent_for(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with two_whole(tmp_path, relay) as (studio, _):
        monkeypatch.setattr("cortex.services.macs.MOST", 2)
        with pytest.raises(Refused, match="are linked. Unlink one to link another."):
            await pressing(studio).show_code()
        assert page(studio).invitation is None


async def test_no_is_said_at_both_ends_and_changes_nothing(
    studio: WholeMac, book: WholeMac, relay: str
) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    await pressing(book).join(relay, code_of(studio))
    await until(lambda: page(studio).arrival is not None)
    await pressing(studio).answer(False)
    view = await reads(book, "The other Mac said no.")
    assert view.state == "alone" and view.trouble is not None and view.trouble.act == "link_again"
    await until(lambda: page(studio).state == "alone")
    assert studio.pocket.kept == {} == book.pocket.kept
    with pytest.raises(Refused, match="Nobody is at the door"):
        await pressing(studio).answer(True)


async def test_a_code_can_be_hidden_and_works_no_more(
    studio: WholeMac, book: WholeMac, relay: str
) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    code = code_of(studio)
    await pressing(studio).hide_code()
    await until(lambda: page(studio).state == "alone" and page(studio).trouble is None)
    with pytest.raises(Refused, match="No Mac waits with this code"):
        await pressing(book).join(relay, code)
    assert page(studio).trouble is None, "it was hidden, and not lost"


async def test_a_code_goes_when_cortex_ends(studio: WholeMac, book: WholeMac, relay: str) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    code = code_of(studio)
    await studio.ends()
    with pytest.raises(Refused, match="No Mac waits with this code"):
        await pressing(book).join(relay, code)


async def test_a_code_is_worth_nothing_once_somebody_has_come_with_rubbish(
    studio: WholeMac, relay: str
) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    place = Host(code_of(studio)).place
    line = await dial(relay, f"/v1/meet/{place.mailbox}?as=guest")
    line.say({"op": "introduce", "box": "AAAA"})
    view = await reads(studio, "The code is worth nothing any more.")
    assert view.invitation is None and view.arrival is None
    assert await line.hear() is None, "nobody is there any more"
    await line.end()


async def test_whoever_waits_can_stop(studio: WholeMac, book: WholeMac, relay: str) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    await pressing(book).join(relay, code_of(studio))
    await until(lambda: page(book).state == "joining")
    await pressing(book).stop_joining()
    await until(lambda: page(book).state == "alone")
    # The other one does not know yet. It says yes to somebody who is not there any more.
    await until(lambda: page(studio).arrival is not None)
    await pressing(studio).answer(True)
    view = await reads(studio, "The relay did not let the other Mac in.")
    assert view.trouble is not None and view.trouble.label == "Show a new code"
    await until(lambda: not studio.link.belongs)
    await pressing(studio).retry()
    await until(lambda: page(studio).invitation is not None and page(studio).trouble is None)
    assert page(book).trouble is None, "they have stopped, and nobody has refused them"


async def test_two_codes_at_once_are_one(studio: WholeMac, book: WholeMac, relay: str) -> None:
    await asyncio.gather(
        pressing(studio).show_code(relay, DOOR_KEY), pressing(studio).show_code(relay, DOOR_KEY)
    )
    await until(lambda: page(studio).invitation is not None)
    await asyncio.sleep(0.05)
    await pressing(book).join(relay, code_of(studio))
    await until(lambda: page(studio).arrival is not None)
    done = await asyncio.gather(
        pressing(studio).answer(True), pressing(studio).answer(True), return_exceptions=True
    )
    assert [type(one) for one in done if one] == [Refused], "somebody has pressed twice"
    await until(lambda: page(book).state == "connected")


async def test_a_code_that_nobody_used_goes_by_itself(
    studio: WholeMac, own: Patient
) -> None:
    await pressing(studio).show_code(own.address, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    own.end(signal.SIGKILL)
    view = await reads(studio, "The code is worth nothing any more.")
    assert view.invitation is None
    await own.start()
    await pressing(studio).show_code(own.address, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    studio.clock.passes(10 * 60)
    own.end(signal.SIGKILL)
    await reads(studio, "Nobody came with the code.")


@pytest.mark.parametrize(
    ("relay_is", "key", "why"),
    [
        ("there", "not the key of this one", "does not take this door key"),
        ("gone", DOOR_KEY, "can’t be reached"),
    ],
)
async def test_a_code_that_cannot_be_shown_says_why(
    studio: WholeMac, relay: str, relay_is: str, key: str, why: str
) -> None:
    address = relay if relay_is == "there" else "127.0.0.1:9"
    with pytest.raises(Refused, match=why):
        await pressing(studio).show_code(address, key)
    assert page(studio).state == "alone"


async def test_what_is_no_code_goes_nowhere(studio: WholeMac, relay: str) -> None:
    with pytest.raises(Refused, match="sixteen letters and digits"):
        await pressing(studio).join(relay, "ABCD-EFGH-JKMN-PQR")


async def test_a_locked_keychain_stops_a_yes_and_nothing_has_happened(
    studio: WholeMac, book: WholeMac, relay: str
) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    await pressing(book).join(relay, code_of(studio))
    await until(lambda: page(studio).arrival is not None)
    studio.pocket.silent = True
    with pytest.raises(Refused, match="keychain did not answer"):
        await pressing(studio).answer(True)
    await until(lambda: page(studio).state == "alone")
    assert not studio.link.belongs
    await reads(book, "The other Mac did not answer.")


async def test_a_mac_that_cannot_keep_its_key_says_what_to_do(
    studio: WholeMac, book: WholeMac, relay: str
) -> None:
    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    await pressing(book).join(relay, code_of(studio))
    await until(lambda: page(studio).arrival is not None)
    book.pocket.silent = True
    await pressing(studio).answer(True)
    await reads(book, "This Mac could not keep its key.")
    assert page(book).state == "alone"
    assert [mac.line for mac in page(studio).macs[1:]] == ["Not here yet"]


async def test_linking_can_be_forbidden(tmp_path: Path, relay: str) -> None:
    mac = await WholeMac(tmp_path, "Mac Studio").begins(link={"enabled": False})
    try:
        await reads(mac, "Linking is switched off.")
        with pytest.raises(Refused, match="switched off in the configuration"):
            await pressing(mac).show_code(relay, DOOR_KEY)
    finally:
        await mac.dies()


# -- when they are linked ----------------------------------------------------------------


async def test_names_unlinking_and_leaving(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await pressing(studio).rename("  The   big one ")
        await until(lambda: page(book).macs[1].label == "The big one")
        assert page(studio).macs[0].label == "The big one"
        with pytest.raises(Refused, match="has this name"):
            await pressing(book).rename("the BIG one")
        with pytest.raises(Refused, match="needs a name"):
            await pressing(book).rename("  ")

        await pressing(studio).unlink(book.link.mac)
        view = await reads(book, "This Mac was unlinked.")
        assert view.state == "alone"
        await until(lambda: page(studio).state == "alone" and page(studio).trouble is None)
        assert page(studio).macs[0].label == "The big one"


async def test_whoever_leaves_is_by_themselves(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await pressing(book).leave()
        await until(lambda: page(book).state == "alone" and page(book).trouble is None)
        await until(lambda: page(studio).state == "alone")


async def test_whoever_leaves_has_nothing_in_the_way_any_more(tmp_path: Path, own: Patient) -> None:
    async with two_whole(tmp_path, own.address) as (studio, _):
        await pressing(studio).show_code()
        await until(lambda: page(studio).invitation is not None)
        own.end(signal.SIGKILL)
        await reads(studio, "The code is worth nothing any more.")
        await own.start()
        await until(lambda: studio.is_up)
        assert page(studio).trouble is not None, "nobody has pressed anything since"
        await pressing(studio).leave()
        await until(lambda: page(studio).state == "alone")
        assert page(studio).trouble is None


async def test_switches_are_kept(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, _):
        await pressing(studio).share("workspace", True)
        await pressing(studio).share("day", False)
        await pressing(studio).speak_apart(True)
        await until(lambda: page(studio).speaks_apart)
        await studio.dies()
        await studio.begins()
        view = page(studio)
        assert (view.shares_day, view.shares_workspace, view.speaks_apart) == (False, True, True)


async def test_while_the_relay_is_away_the_day_says_since_when(tmp_path: Path, own: Patient) -> None:
    async with two_whole(tmp_path, own.address) as (studio, _):
        own.end(signal.SIGKILL)
        await until(lambda: page(studio).state == "apart")
        assert page(studio).line == "Cortex can’t reach MacBook. No suggestions until it can."
        studio.clock.passes(60)
        studio.parts.today.changed()
        await asyncio.sleep(0.02)
        assert studio.window.days[-1].quieted is None, "a minute is not worth a word"
        studio.clock.passes(90)
        studio.parts.today.changed()
        await until(lambda: studio.window.days[-1].quieted is not None)
        quieted = studio.window.days[-1].quieted
        assert quieted is not None and quieted.kind == "quiet"
        assert quieted.title.startswith("Quiet: can’t reach MacBook since ")
        await pressing(studio).speak_apart(True)
        studio.link.look_now()
        await until(lambda: studio.window.days[-1].quieted is None)


async def test_another_door_key_is_asked_for_and_taken(tmp_path: Path, own: Patient) -> None:
    async with two_whole(tmp_path, own.address) as (studio, _):
        own.end(signal.SIGKILL)
        own.door = "another key, also for this test"
        await own.start()
        view = await reads(studio, "The relay wants another door key.")
        assert view.trouble is not None and view.trouble.act == "door_key"
        await pressing(studio).use_door_key("another key, also for this test")
        await until(lambda: page(studio).state == "connected" and page(studio).trouble is None)


async def test_the_page_is_not_told_the_same_twice(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, _):
        before = -1
        while before != (before := len(studio.window.told("MACS_VIEW"))):
            await asyncio.sleep(0.1)  # Something may still have been on its way.
        for _ in range(20):
            studio.link.look_now()
            pressing(studio).changed()
            await asyncio.sleep(0.005)
        assert len(studio.window.told("MACS_VIEW")) == before
        views: list[dict[str, Any]] = studio.window.told("MACS_VIEW")
        assert [view["rev"] for view in views] == sorted({view["rev"] for view in views})
