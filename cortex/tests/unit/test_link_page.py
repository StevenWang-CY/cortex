"""The page "Your Macs", as somebody uses it on two Macs: what it says, and what each press does."""

from __future__ import annotations

import asyncio
import shutil
import signal
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.schemas.views import MacsView
from cortex.link.connection import dial
from cortex.link.meeting import Host
from cortex.link.outcome import Trouble
from cortex.link.shared import DAY_MS, HOUR_MS, Shared
from cortex.link.wire import MAX_WHOLE
from cortex.services.macs import Macs, Refused
from cortex.services.presentation.words import MINUTE_MS
from cortex.tests.link.driver import DOOR_KEY, until
from cortex.tests.support.linked import Patient, WholeMac, let_in, two_whole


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


def says(mac: WholeMac, title: str) -> bool:
    """Whether the page says this about a trouble."""

    trouble = page(mac).trouble
    return trouble is not None and trouble.title == title


async def reads(mac: WholeMac, title: str) -> MacsView:
    await until(lambda: says(mac, title))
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
        assert view.relay == relay and view.title.endswith(" are linked.")
        assert view.detail.startswith(f"They meet at {relay}. ")


async def test_a_yes_is_done_as_soon_as_the_other_mac_is_there(
    studio: WholeMac, book: WholeMac, relay: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The relay says only if it is not, and nobody has to wait until that is certain."""

    monkeypatch.setattr("cortex.services.pairing._WOULD_SAY_SO", 60.0)
    air = await WholeMac(tmp_path, "MacBook Air").begins()
    try:
        for guest in (book, air):
            await pressing(studio).show_code(relay, DOOR_KEY)
            await until(lambda: page(studio).invitation is not None)
            await pressing(guest).join(relay, code_of(studio))
            await until(lambda: page(studio).arrival is not None)
            async with asyncio.timeout(20):
                await pressing(studio).answer(True)
            await until(lambda guest=guest: guest.is_up and studio.is_up)
        assert [mac.label for mac in page(studio).macs] == ["Mac Studio", "MacBook", "MacBook Air"]
    finally:
        await air.parts.macs.close()
        await air.dies()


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
    view = await reads(studio, "The other Mac was gone.")
    assert view.trouble is not None and view.trouble.label == "Show a new code"
    assert not studio.link.belongs and studio.pocket.kept == {}
    await pressing(studio).retry()
    await until(lambda: page(studio).invitation is not None and page(studio).trouble is None)
    assert page(book).trouble is None, "they have stopped, and nobody has refused them"


async def test_a_move_that_comes_to_nothing_leaves_everything_as_it_was(
    tmp_path: Path, relay: str, own: Patient
) -> None:
    """Somebody goes on through another relay with a third Mac. It is gone before it has its keys."""

    async with two_whole(tmp_path, relay) as (studio, book):
        before, keys = page(studio), dict(studio.pocket.kept)
        third = await WholeMac(tmp_path, "MacBook Air").begins()
        try:
            await pressing(studio).show_code(own.address, DOOR_KEY)
            await until(lambda: page(studio).invitation is not None)
            await pressing(third).join(own.address, code_of(studio))
            await until(lambda: page(studio).arrival is not None)
            await pressing(third).stop_joining()
            await pressing(studio).answer(True)
            view = await reads(studio, "The other Mac was gone.")
            assert view.macs == before.macs and view.relay == relay == studio.link.relay
            assert view.trouble is not None and "Nothing has changed." in view.trouble.text
            assert studio.pocket.kept == keys and studio.is_up and book.is_up
            await studio.parts.quiet.hold("pause", 30)
            await until(lambda: book.parts.quiet.paused)

            # And when it comes, the old link is over, and nobody has to be told so.
            await pressing(studio).retry()
            await until(lambda: page(studio).invitation is not None and page(studio).trouble is None)
            await pressing(third).join(own.address, code_of(studio))
            await until(lambda: page(studio).arrival is not None)
            await pressing(studio).answer(True)
            await until(lambda: page(third).state == page(studio).state == "connected")
            await until(lambda: page(book).state == "alone")
            assert page(studio).relay == own.address
            assert [mac.label for mac in page(studio).macs] == ["Mac Studio", "MacBook Air"]
        finally:
            await pressing(third).close()
            await third.dies()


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


@pytest.mark.parametrize("press", ["a code that nobody shows", "an address where nobody is"])
async def test_a_code_that_had_to_make_room_is_not_shown_any_more(
    studio: WholeMac, relay: str, press: str
) -> None:
    """Both Macs show one, say, and somebody has typed the other one in wrong. This one works no more."""

    await pressing(studio).show_code(relay, DOOR_KEY)
    await until(lambda: page(studio).invitation is not None)
    with pytest.raises(Refused):
        if press == "a code that nobody shows":
            await pressing(studio).join(relay, "ABCD-EFGH-JKMN-PQRS")
        else:
            await pressing(studio).show_code("127.0.0.1:9", DOOR_KEY)
    await until(lambda: page(studio).invitation is None)
    assert page(studio).state == "alone"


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
    await until(lambda: [mac.line for mac in page(studio).macs[1:]] == ["Not here yet"])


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
        await until(lambda: page(book).macs[1].label == page(studio).macs[0].label == "The big one")
        with pytest.raises(Refused, match="has this name"):
            await pressing(book).rename("the BIG one")
        with pytest.raises(Refused, match="needs a name"):
            await pressing(book).rename("  ")

        await pressing(studio).unlink(book.link.mac)
        view = await reads(book, "This Mac was unlinked.")
        assert view.state == "alone"
        await until(lambda: page(studio).state == "alone" and page(studio).trouble is None)
        assert page(studio).macs[0].label == "The big one"


CHANGED = "Linking has changed what you had chosen here."


@pytest.mark.parametrize("stricter", ["Mac Studio", "MacBook"])
async def test_whoever_loses_a_choice_to_another_mac_reads_it(
    tmp_path: Path, relay: str, stricter: str
) -> None:
    """Whether this one has come into the link, or has let the other one in."""

    strict: dict[str, Any] = {"dollars_a_day": 0.5, "suggestions_an_hour": 1}
    lax: dict[str, Any] = {"dollars_a_day": 20.0, "suggestions_an_hour": 5}

    async def chosen(*macs: WholeMac) -> None:
        for mac in macs:
            await mac.mac.chooses(**(strict if mac.name == stricter else lax))
            if mac.name == "Mac Studio":
                await mac.mac.chooses(quiet_hours={"monday": [[9, 11]]})

    async with two_whole(tmp_path, relay, before=chosen) as (studio, book):
        loser, other = (book, studio) if stricter == "Mac Studio" else (studio, book)
        view = await reads(loser, CHANGED)
        assert view.trouble is not None and view.trouble.label == "Got it"
        limits = f"Cortex speaks at most once an hour and Claude may cost $0.50 a day, as on {stricter}."
        # The week is that of whoever was there first, if they have one.
        week, more = "The quiet hours are those of Mac Studio.", "You can change that in Settings, for all of them."

        async def says(mac: WholeMac, *sentences: str) -> None:
            await until(lambda: (now := page(mac).trouble) is not None and now.text == " ".join(sentences))

        await says(loser, limits, *([week] if loser is book else []), more)
        if other is book:
            await says(book, week, more)
        else:
            assert page(studio).trouble is None

        # It stays until somebody has read it, and then it does not come back.
        await loser.dies()
        await loser.begins()
        await reads(loser, CHANGED)
        await pressing(loser).retry()
        await until(lambda: page(loser).trouble is None)
        await loser.dies()
        await loser.begins()
        await until(lambda: loser.is_up)
        await loser.sharing.settle()
        assert page(loser).trouble is None

        # What they choose from here on they know themselves.
        await other.mac.chooses(dollars_a_day=0.25)
        await until(lambda: loser.parts.settings.now.dollars_a_day == 0.25)
        await loser.sharing.settle()
        assert page(loser).trouble is None


async def test_what_linking_has_changed_is_not_put_away_unread(tmp_path: Path, relay: str) -> None:
    """Another trouble stands in front of it, and what is pressed is about that one."""

    async def chosen(studio: WholeMac, _: WholeMac) -> None:
        await studio.mac.chooses(dollars_a_day=0.5)

    async with two_whole(tmp_path, relay, before=chosen) as (_, book):
        await reads(book, CHANGED)
        await book.dies()
        book.pocket.silent = True
        await book.begins()
        view = await reads(book, "The keychain is locked.")
        assert view.trouble is not None and view.trouble.act == "retry"
        await pressing(book).retry()
        book.pocket.silent = False
        await pressing(book).retry()
        await until(lambda: book.is_up)
        await reads(book, CHANGED)
        await pressing(book).retry()
        await until(lambda: page(book).trouble is None)


async def test_a_mac_that_nobody_tells_anything_says_so(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clock of the one that has let it in is wrong, so that one keeps everything to itself. It
    says so, but nobody looks there."""

    monkeypatch.setattr("cortex.services.sharing._IN_VAIN_AFTER", 0.05)
    studio, book = [await WholeMac(tmp_path, name).begins() for name in ("Mac Studio", "MacBook")]
    try:
        studio.clock.jump_wall(10 * 60_000)
        await let_in(studio, book, relay)
        view = await reads(book, "The other Mac has told nothing yet.")
        assert view.state == "connected" and view.trouble is not None and view.trouble.act is None
        assert not book.link.brought
        await reads(studio, "This Mac and the relay disagree about the time.")
        studio.clock.jump_wall(-10 * 60_000)
        studio.link.look_now()
        await until(lambda: book.is_up and page(book).trouble is None)
        assert page(book).macs[1].label == "Mac Studio"
    finally:
        for mac in (studio, book):
            await mac.dies()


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


async def test_whoever_leaves_a_link_that_the_relay_has_forgotten_is_done(
    tmp_path: Path, own: Patient
) -> None:
    """It has been reached, and nobody can unlink anything there on another Mac either."""

    async with two_whole(tmp_path, own.address) as (studio, _):
        own.end(signal.SIGKILL)
        shutil.rmtree(own.folder / "data")
        await own.start()
        await reads(studio, "The relay tells a different story.")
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
        view = page(studio)
        assert (view.title, view.detail) == ("Cortex can’t reach MacBook.", "No suggestions until it can.")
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


async def test_while_the_keychain_is_locked_everybody_says_so(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await book.dies()
        book.pocket.silent = True
        await book.begins()
        view = await reads(book, "The keychain is locked.")
        assert [mac.label for mac in view.macs] == ["MacBook", "Mac Studio"]
        # What needs the keys comes to nothing, and is not taken for done.
        for press in (
            pressing(book).rename("Kitchen"), pressing(book).unlink(view.macs[1].id),
            pressing(book).show_code(),
        ):
            with pytest.raises(Refused, match="The keychain did not answer. Unlock it"):
                await press
        assert page(book).macs[0].label == "MacBook"

        # Nothing is suggested meanwhile, and the day says why.
        book.clock.passes(3 * 60)
        book.parts.today.changed()
        await until(lambda: book.window.days[-1].quieted is not None)
        quieted = book.window.days[-1].quieted
        assert quieted is not None and quieted.title == "Quiet until the keychain is unlocked"
        book.pocket.silent = False
        book.link.is_awake()
        await until(lambda: page(book).state == "connected" and page(book).trouble is None)
        await until(lambda: book.window.days[-1].quieted is None)
        await pressing(book).rename("Kitchen")
        await until(lambda: page(studio).macs[1].label == "Kitchen")


async def test_another_door_key_is_asked_for_and_taken(tmp_path: Path, own: Patient) -> None:
    async with two_whole(tmp_path, own.address) as (studio, _):
        own.end(signal.SIGKILL)
        own.door = "another key, also for this test"
        await own.start()
        view = await reads(studio, "The relay wants another door key.")
        assert view.trouble is not None and view.trouble.act == "door_key"
        await pressing(studio).use_door_key("another key, also for this test")
        await until(lambda: page(studio).state == "connected" and page(studio).trouble is None)


@pytest.mark.parametrize("it", ["was put back from an old copy", "has lost everything"])
async def test_a_relay_that_forgot_a_mac_means_linking_again_and_nothing_is_lost(
    tmp_path: Path, own: Patient, it: str
) -> None:
    """Also through the same relay. Each of them still knows everything."""

    data, copy = own.folder / "data", own.folder / "copy"
    async with two_whole(tmp_path, own.address) as (studio, book):
        await studio.parts.goals.set("Before the copy")
        await until(lambda: book.parts.goals.title == "Before the copy")
        own.end(signal.SIGKILL)
        shutil.copytree(data, copy)
        await own.start()
        air = await WholeMac(tmp_path, "MacBook Air").begins()
        try:
            await let_in(studio, air, own.address)
            await until(lambda: air.parts.goals.title == "Before the copy")
            await air.parts.goals.set("After the copy")
            await until(lambda: {m.parts.goals.title for m in (studio, book)} == {"After the copy"})
            await book.parts.quiet.hold("pause", 60)
            await until(lambda: studio.parts.quiet.paused and air.parts.quiet.paused)
            own.end(signal.SIGKILL)
            shutil.rmtree(data)
            if it == "was put back from an old copy":
                shutil.copytree(copy, data)
            await own.start()
            for mac in (studio, book, air):
                view = await reads(mac, "The relay tells a different story.")
                assert view.trouble is not None and view.trouble.label == "Link them again"
                # To try it again and again is not to be connected again and again.
                since, driver = mac.link.status().since, mac.link._driver
                assert since is not None and driver is not None
                before = driver.troubles["relay differs"]
                mac.link.is_awake()
                await until(lambda d=driver, b=before: d.troubles["relay differs"] is not b)
                assert mac.link.status().since == since
                await until(lambda mac=mac: page(mac).state == "apart")
            for guest in (book, air):
                await pressing(studio).show_code(own.address, DOOR_KEY)
                await until(lambda: page(studio).invitation is not None)
                await pressing(guest).join(own.address, code_of(studio))
                await until(lambda: page(studio).arrival is not None)
                await pressing(studio).answer(True)
                assert page(studio).trouble is None
            await until(lambda: all(
                page(mac).state == "connected" and page(mac).trouble is None and len(page(mac).macs) == 3
                for mac in (studio, book, air)
            ))  # fmt: skip
            for mac in (studio, book, air):
                assert mac.parts.goals.title == "After the copy"
                assert [goal.title for goal in mac.parts.goals.former] == ["After the copy", "Before the copy"]
            # Nobody has lifted the pause, so it goes on, and it is still known where it was made.
            await until(lambda: all(mac.parts.quiet.paused for mac in (studio, book, air)))
            made = [mac.parts.quiet.now.by for mac in (studio, book, air) if mac.parts.quiet.now]
            assert made == ["MacBook", "", "MacBook"]
            await air.parts.quiet.resume()
            await until(lambda: not any(mac.parts.quiet.paused for mac in (studio, book, air)))
        finally:
            await air.dies()


async def test_a_relay_put_back_from_long_ago_means_linking_again_too(
    tmp_path: Path, own: Patient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It knows both Macs. But they have not kept all that they wrote since, so they are connected and
    can never say anything there again."""

    monkeypatch.setattr("cortex.link.books.KEEP_SENT", 4)
    monkeypatch.setattr("cortex.link.books.SNAPSHOT_EVERY", 3)
    data, copy = own.folder / "data", own.folder / "copy"
    async with two_whole(tmp_path, own.address) as (studio, book):
        own.end(signal.SIGKILL)
        shutil.copytree(data, copy)
        await own.start()
        for number in range(12):
            here, there = (studio, book) if number % 2 else (book, studio)
            await here.parts.goals.set(f"Goal {number}")
            await until(lambda mac=there, number=number: mac.parts.goals.title == f"Goal {number}")
        own.end(signal.SIGKILL)
        shutil.rmtree(data)
        shutil.copytree(copy, data)
        await own.start()
        story = "The relay tells a different story."
        # Which of them has to notice depends on who was the last to sum up.
        await until(lambda: any(says(mac, story) for mac in (studio, book)))
        if not says(studio, story):
            studio, book = book, studio
        await pressing(studio).show_code(own.address, DOOR_KEY)
        await until(lambda: page(studio).invitation is not None)
        await pressing(book).join(own.address, code_of(studio))
        await until(lambda: page(studio).arrival is not None)
        await pressing(studio).answer(True)
        await until(lambda: all(page(mac).state == "connected" for mac in (studio, book)))
        studio.clock.passes(1)
        await studio.parts.goals.set("Another one")
        await until(lambda: book.parts.goals.title == "Another one")
        for mac in (studio, book):
            assert page(mac).trouble is None and len(page(mac).macs) == 2
            assert len(mac.parts.goals.former) == 13, "and nothing is lost"


async def test_no_date_takes_a_page_off_the_screen(tmp_path: Path, relay: str) -> None:
    """One that the relay says, or one that a Mac of theirs has written while its clock was wrong. Not
    every date can be written on a page."""

    async with two_whole(tmp_path, relay) as (studio, book):
        driver, mac = studio.link._driver, book.link.mac
        assert driver is not None
        there = {"op": "presence", "here": [studio.link.mac], "seen": {mac: MAX_WHOLE}}
        assert not await driver._read(there)
        await until(lambda: studio.is_up)
        far, day = MAX_WHOLE - 1, studio.parts.today.view().day
        now = studio.clock.unix_ms()
        await book.link.share(lambda *_: Shared(
            stretches={(mac, far - 60_000): far, (mac, now - 60_000): far},
            marks={(mac, far): "suggestion"},
            sessions={"s": {"started_at": now - 60_000, "ended_at": far, "goal": "See the end of it"}},
        ))  # fmt: skip
        await until(lambda: studio.link.state.marks)
        await studio.parts.goals.set("Something new")
        await until(lambda: studio.window.days[-1].title == "Something new")
        await studio.parts.quiet.hold("pause", 30)
        await until(lambda: studio.window.days[-1].quieted is not None)
        studio.window.say("REQUEST_DAYS")
        studio.window.say("REQUEST_SESSIONS", day=day)
        await until(lambda: studio.window.told("DAYS_VIEW") and studio.window.told("SESSIONS"))
        assert studio.window.told("SESSIONS")[-1]["elsewhere"] == []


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


async def test_how_far_two_clocks_are_apart_is_said_as_somebody_would_say_it(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, _):
        driver = studio.link._driver
        assert driver is not None
        for ahead, says in (
            (HOUR_MS - 80, "one hour"), (-90 * MINUTE_MS, "one hour thirty"),
            (26 * HOUR_MS, "twenty-six hours"), (-40 * DAY_MS, "forty days"), (365 * DAY_MS, "365 days"),
        ):  # fmt: skip
            driver.troubles["clocks disagree"] = Trouble("clocks disagree", studio.link.mac, str(ahead))
            trouble = studio.parts.macs.view().trouble
            assert trouble is not None and f"They are {says} apart" in trouble.text
