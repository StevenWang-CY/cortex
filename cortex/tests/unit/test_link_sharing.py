"""What the Macs of one person tell each other: which fields of what, and what comes of it there.

Two whole daemons, each on a Mac of its own, at a real relay.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import time
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.settings import Chosen
from cortex.link import chain, envelope, node
from cortex.link.books import SNAPSHOT_EVERY
from cortex.link.driver import Opened
from cortex.link.limits import SPOKE
from cortex.link.shared import INTERRUPTIONS, MONEY, Pause, Shared
from cortex.services.keeping.day import Page
from cortex.services.keeping.goals import Goal
from cortex.services.keeping.local_time import this_mac
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour
from cortex.storage.database import StorageError
from cortex.storage.maintenance import ActiveInterventionDataError
from cortex.tests.link.driver import until
from cortex.tests.support.linked import Patient, WholeMac, let_in, two_whole

MINUTE = 60.0


@pytest.fixture(scope="module")
def relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


@pytest.fixture
async def own(tmp_path: Path) -> AsyncIterator[Patient]:
    """A relay with a clock of its own."""

    (tmp_path / "relay").mkdir()
    program = Patient(tmp_path / "relay")
    await program.start()
    yield program
    program.end(signal.SIGKILL)


@pytest.fixture(autouse=True)
def the_relay_may_have_another_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Time is played here, and the relay goes by the real one."""

    for module in ("stamps", "books", "node"):
        monkeypatch.setattr(f"cortex.link.{module}.MAX_APART_MS", 24 * 3_600_000)


# -- a list of everything, and what of it stays here ---------------------------------


def test_nobody_adds_something_without_saying_whether_it_travels() -> None:
    """Whoever adds a field to one of these has to put it into one of these two lists."""

    of_a_session = {"start_time", "end_time", "goal_title"}
    never_of_a_session = {
        "schema_version", "session_id", "stay_since", "duration_seconds", "suggestions",
        "interventions_triggered", "interventions_accepted", "breaks_taken", "breaks_recommended",
        "break_records", "time_in_flow_seconds", "time_in_hyper_seconds", "time_in_hypo_seconds",
        "time_in_recovery_seconds",
    }  # fmt: skip
    assert set(SessionReport.model_fields) == of_a_session | never_of_a_session

    of_the_settings = {"quiet_hours", "suggestions_an_hour", "dollars_a_day"}
    never_of_the_settings = {
        "suggestions", "execution_mode", "reasons_off", "offer_breaks", "break_after_minutes",
        "keyboard_and_mouse", "camera", "look_at_work", "look_if_there", "ask_how_it_was", "claude",
        "claude_terms", "claude_through", "bedrock_region", "claude_code", "claude_ahead",
        "new_tab_page", "verbose",
    }  # fmt: skip
    assert set(Chosen.model_fields) == of_the_settings | never_of_the_settings

    assert {field.name for field in fields(Page)} == {"stays", "marks"}
    assert {field.name for field in fields(Goal)} == {"title", "since"}
    assert {field.name for field in fields(Pause)} == {"kind", "since", "until", "by"}
    assert {field.name for field in fields(Shared)} == {
        "pauses", "lifted", "goal", "goals", "week", "sessions", "forgotten", "stretches", "marks",
        "spent", "revoked", "limits", "macs", "left", "cleared",
    }  # fmt: skip


# -- a pause ---------------------------------------------------------------------------


async def test_a_pause_holds_on_both_and_says_where_it_was_made(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        studio.window.say("PAUSE_ACT", kind="pause", minutes=60)
        await until(lambda: book.parts.quiet.paused)
        await until(lambda: book.window.days[-1].quieted is not None)
        quieted = book.window.days[-1].quieted
        assert quieted is not None and quieted.detail.startswith("From Mac Studio, at ")
        here = studio.window.days[-1].quieted
        assert here is not None and here.detail == "Nothing is measured or suggested."
        assert here.until == quieted.until

        book.window.say("PAUSE_ACT", kind="resume")
        await until(lambda: not studio.parts.quiet.paused)
        assert not book.parts.quiet.paused


async def test_not_now_holds_on_both(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.parts.quiet.not_now()
        await until(lambda: book.parts.quiet.on)
        assert not book.parts.quiet.paused


async def test_a_pause_outlives_a_start_before_anybody_has_opened_the_link(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.parts.quiet.hold("pause", 60)
        await until(lambda: book.parts.quiet.paused)
        await book.dies()
        book.pocket.silent = True
        await book.begins()
        assert book.parts.quiet.paused, "the keychain is locked, and it was paused elsewhere"
        # A press while nobody can be told holds here at once, and there as soon as they can.
        await book.parts.quiet.resume()
        assert not book.parts.quiet.paused and studio.parts.quiet.paused
        await book.dies()
        await book.begins()
        assert not book.parts.quiet.paused
        book.pocket.silent = False
        book.link.try_again()
        await until(lambda: not studio.parts.quiet.paused)


async def test_a_pause_that_goes_on_when_they_are_linked_holds_on_both(
    tmp_path: Path, relay: str
) -> None:
    async def paused_and_resumed(studio: WholeMac, book: WholeMac) -> None:
        await studio.parts.quiet.hold("pause", 60)
        await book.parts.quiet.hold("pause", 60)
        await book.parts.quiet.resume()

    async with two_whole(tmp_path, relay, before=paused_and_resumed) as (studio, book):
        await until(lambda: book.parts.quiet.paused)
        assert studio.parts.quiet.paused, "a resume from before says nothing about it"


async def test_a_pause_from_before_they_were_linked_ends_when_it_was_to_end(
    tmp_path: Path, own: Patient
) -> None:
    async def paused_fifty_minutes_ago(studio: WholeMac, book: WholeMac) -> None:
        await book.parts.quiet.hold("pause", 60)
        for clock in (own, studio.clock, book.clock):
            clock.passes(50 * MINUTE)

    async with two_whole(tmp_path, own.address, before=paused_fifty_minutes_ago) as (studio, book):
        await until(lambda: studio.parts.quiet.paused and book.parts.quiet.paused)
        for clock in (own, studio.clock, book.clock):
            clock.passes(11 * MINUTE)
        assert [mac.parts.quiet.now for mac in (studio, book)] == [None, None]


async def test_a_pause_ends_on_both_in_the_moment_in_which_it_is_over(
    tmp_path: Path, own: Patient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Word of it took a moment, so on the other one it is over a moment later than its clock says.
    Nobody has to come and look for that."""

    heard: dict[str, Pause | None] = {}

    def listens(mac: WholeMac) -> Callable[[], None]:
        changed = mac.parts.quiet._changed

        def hears() -> None:
            heard[mac.name] = mac.parts.quiet.now
            changed()

        return hears

    def is_paused(mac: WholeMac, yes: bool) -> bool:
        """The window says so, and whoever measures something has heard the same."""

        shown = mac.window.days[-1].quieted is not None
        return shown is yes and (heard.get(mac.name) is not None) is yes

    own.passes(-2)
    async with two_whole(tmp_path, own.address) as (studio, book):
        for module in ("cortex.link.driver", "cortex.services.keeping.quiet"):
            monkeypatch.setattr(f"{module}.next_look", lambda every, now: now + 3_600)
        for mac in (studio, book):
            mac.parts.quiet._changed = listens(mac)
        late = studio.clock.unix_ms() + 200 - book.clock.unix_ms()
        book.clock.passes(late / 1_000)
        await studio.parts.quiet.hold("pause", 1)
        await until(lambda: is_paused(studio, True) and is_paused(book, True))
        for mac in (studio, book):
            mac.clock.passes(59.9)
            mac.link.look_now()
        await asyncio.sleep(0.05)  # They have looked, and wait for the end.
        assert studio.clock.unix_ms() + 200 == book.clock.unix_ms()
        assert is_paused(studio, True) and is_paused(book, True)
        studio.clock.passes(0.2)
        await until(lambda: is_paused(studio, False), within=5)
        assert is_paused(book, True)
        book.clock.passes(0.2)
        await until(lambda: is_paused(book, False), within=5)


# -- which of them speaks ----------------------------------------------------------------


async def test_only_whoever_has_to_be_quiet_takes_back_what_it_shows(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        took_back = []
        for mac in (studio, book):
            async def steps_back(name: str = mac.name) -> None:
                took_back.append(name)

            mac.sharing._step_back = steps_back
        await studio.is_used()
        await until(lambda: "MacBook" in took_back)
        await asyncio.sleep(0.05)
        assert "Mac Studio" not in took_back
        await studio.link.falls_asleep()
        await until(lambda: "Mac Studio" in took_back)


async def test_a_break_that_one_has_told_of_is_known_to_the_other(tmp_path: Path, relay: str) -> None:
    """Somebody has asked for it, so it takes nothing from the limit. But nothing else is said for a
    while, wherever they go."""

    async with two_whole(tmp_path, relay) as (studio, book):
        assert book.parts.today.since_spoke() is None
        await studio.parts.break_offered(asked_for=True)
        await until(lambda: book.parts.today.since_spoke() is not None)
        assert not book.link.state.spent


async def test_a_break_that_somebody_takes_is_one_on_all_their_macs(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.parts.rest()
        await until(lambda: book.parts.quiet.paused is False and book.parts.quiet.is_a_break)
        there = book.parts.today.held()
        assert there is not None and there.title.startswith("A break until "), there


# -- the week, the limits, the goal ------------------------------------------------------


async def test_the_quiet_hours_of_the_week_are_those_of_a_person(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.mac.chooses(quiet_hours={"monday": [[9, 11], [18, 24]]})
        await until(lambda: book.parts.settings.now.quiet_hours.get("monday") == ((9, 11), (18, 24)))
        await book.mac.chooses(quiet_hours={})
        await until(lambda: studio.parts.settings.now.quiet_hours == {})
        await until(lambda: studio.mac.settings["settings"]["quiet_hours"] == {})


async def test_what_is_chosen_while_another_word_is_being_taken_or_told_is_told_as_well(
    tmp_path: Path, relay: str
) -> None:
    """Both take a moment on the disk, and nobody waits with their next press for that."""

    async with two_whole(tmp_path, relay) as (studio, book):
        settings, share, again = book.parts.settings, book.link.share, [{"monday": [[9, 11]]}, {}]
        write = settings.write_down

        async def written() -> None:
            if again and settings.now.quiet_hours == {"friday": ((0, 24),)}:
                await settings.change({"quiet_hours": again.pop(0)})
            await write()

        async def told(change: Any) -> Shared:
            made = await share(change)
            if again and made.week is not None:
                await settings.change({"quiet_hours": again.pop(0)})
            return made

        settings.write_down, book.link.share = written, told  # type: ignore[method-assign]
        await studio.mac.chooses(quiet_hours={"friday": [[0, 24]]})
        await until(lambda: not again)
        await until(lambda: studio.parts.settings.now.quiet_hours == {})
        assert settings.now.quiet_hours == {} and book.link.state.week == studio.link.state.week


async def test_whoever_joins_takes_the_week_of_the_others_and_the_stricter_limit(
    tmp_path: Path, relay: str
) -> None:
    async def chosen(studio: WholeMac, book: WholeMac) -> None:
        await studio.mac.chooses(quiet_hours={"monday": [[9, 11]]}, suggestions_an_hour=3)
        await studio.mac.chooses(dollars_a_day=0.5)
        await book.mac.chooses(quiet_hours={"friday": [[0, 24]]}, suggestions_an_hour=1)
        await book.mac.chooses(dollars_a_day=None)

    async with two_whole(tmp_path, relay, before=chosen) as (studio, book):
        for mac in (studio, book):
            chosen = mac.parts.settings
            await until(lambda chosen=chosen: chosen.now.suggestions_an_hour == 1)
            await until(lambda chosen=chosen: chosen.now.quiet_hours == {"monday": ((9, 11),)})
            assert chosen.now.dollars_a_day == 0.5 and mac.link.limits.spent().limit == 500_000


async def test_everything_that_holds_is_told_before_the_name_a_newcomer_waits_for(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name of the newcomer comes last and says that it has read all there is. Here it acts on
    that before the one that has let it in does anything more."""

    async def chosen(studio: WholeMac, book: WholeMac) -> None:
        await studio.mac.chooses(quiet_hours={"monday": [[9, 11]]}, suggestions_an_hour=1)
        await studio.parts.goals.set("Write the thesis")
        await book.mac.chooses(quiet_hours={"friday": [[0, 24]]}, suggestions_an_hour=3)
        brought = studio.link.has_brought

        async def once_the_other_has_settled() -> None:
            await until(lambda: book.link.belongs and book.link.brought)
            await book.sharing.settle()
            await until(lambda: studio.link.state == book.link.state)
            await brought()

        monkeypatch.setattr(studio.link, "has_brought", once_the_other_has_settled)

    async with two_whole(tmp_path, relay, before=chosen) as (studio, book):
        for mac in (studio, book):
            await mac.sharing.settle()
            now = mac.parts.settings.now
            assert now.quiet_hours == {"monday": ((9, 11),)} and now.suggestions_an_hour == 1
            assert mac.parts.goals.title == "Write the thesis"


async def test_what_is_said_while_somebody_comes_in_goes_before_the_goal_they_bring(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Between the look of a newcomer at what holds there and its own word somebody names a goal."""

    async def chosen(studio: WholeMac, book: WholeMac) -> None:
        await book.parts.goals.set("Read")
        for mac in (studio, book):
            mac.clock.passes(MINUTE)
        agree = book.sharing._agree_on_limits

        async def meanwhile(state: Shared) -> None:
            await agree(state)
            await studio.parts.goals.set("Write the thesis")
            await until(lambda: book.link.state.goal is not None)

        monkeypatch.setattr(book.sharing, "_agree_on_limits", meanwhile)

    async with two_whole(tmp_path, relay, before=chosen) as (studio, book):
        for mac in (studio, book):
            await mac.sharing.settle()
            assert mac.parts.goals.title == "Write the thesis"
            assert mac.parts.goals.recent() == ["Write the thesis", "Read"]


async def test_a_mac_brings_its_week_if_the_others_have_none(tmp_path: Path, relay: str) -> None:
    async def chosen(_: WholeMac, book: WholeMac) -> None:
        await book.mac.chooses(quiet_hours={"friday": [[0, 24]]})

    async with two_whole(tmp_path, relay, before=chosen) as (studio, _):
        await until(lambda: studio.parts.settings.now.quiet_hours == {"friday": ((0, 24),)})


async def test_a_limit_is_one_for_both(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.mac.chooses(suggestions_an_hour=5, dollars_a_day=2.25)
        await until(lambda: book.parts.settings.now.suggestions_an_hour == 5)
        await until(lambda: book.parts.settings.now.dollars_a_day == 2.25)
        assert {name: w.value for name, w in book.link.state.limits.items()} == {
            INTERRUPTIONS: 5, MONEY: 2_250_000
        }  # fmt: skip


async def test_a_goal_is_said_once(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        studio.window.say("GOAL_SET", title="Write the thesis")
        await until(lambda: book.parts.goals.title == "Write the thesis")
        await until(lambda: book.window.days[-1].title == "Write the thesis")
        book.window.say("GOAL_SET", title="")
        await until(lambda: studio.parts.goals.title == "")
        assert studio.parts.goals.recent() == ["Write the thesis"] == book.parts.goals.recent()


async def test_nothing_comes_back_that_was_told(tmp_path: Path, relay: str) -> None:
    """What one of them has taken over is not said again by it."""

    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.mac.chooses(suggestions_an_hour=4, quiet_hours={"monday": [[9, 11]]})
        studio.window.say("GOAL_SET", title="  Write   the thesis ")
        await until(lambda: book.parts.goals.title == "Write the thesis")
        await until(lambda: book.parts.settings.now.suggestions_an_hour == 4)
        before = book.link.state
        for _ in range(3):
            for mac in (studio, book):
                await mac.sharing.settle()
        assert book.link.state == before == studio.link.state
        written = [w.at.mac for w in (before.goal, before.week, *before.limits.values()) if w]
        assert set(written) == {studio.link.mac}


async def test_of_two_goals_that_cross_on_the_way_the_later_one_holds(tmp_path: Path, relay: str) -> None:
    """Somebody names one here, and that moment one from elsewhere arrives that is older."""

    async with two_whole(tmp_path, relay) as (studio, book):
        async with studio.sharing.holds_still():
            await book.parts.goals.set("Read")
            await until(lambda: studio.link.state.goal is not None)
            for mac in (studio, book):
                mac.clock.passes(MINUTE)
            await studio.parts.goals.set("Write the thesis")
        await until(lambda: book.parts.goals.title == "Write the thesis")
        assert studio.parts.goals.title == "Write the thesis"


@pytest.mark.parametrize("meanwhile", ["", "Write the thesis"])
async def test_a_goal_that_is_told_long_after_it_was_said_is_no_later_for_that(
    tmp_path: Path, own: Patient, meanwhile: str
) -> None:
    """The Mac could not get at its keys when somebody named it there. If they have named another one
    elsewhere since, that one holds, whichever is heard of first."""

    async with two_whole(tmp_path, own.address) as (studio, book):
        await studio.parts.goals.set("Clear the desk")
        await until(lambda: book.parts.goals.title == "Clear the desk")
        await book.dies()
        book.pocket.silent = True
        await book.begins()
        for mac in (studio, book):
            mac.clock.passes(60)
        await book.parts.goals.set("Read")
        for mac in (studio, book):
            mac.clock.passes(60)
        if meanwhile:
            await studio.parts.goals.set(meanwhile)
            await until(lambda: studio.link.state.goal is not None
                        and studio.link.state.goal.value == meanwhile)  # fmt: skip
        with own.stands_still():
            book.pocket.silent = False
            book.link.try_again()
            await until(lambda: book.link.is_open and book.link.state.goal is not None
                        and book.link.state.goal.value == "Read")  # fmt: skip
        await until(lambda: book.is_up and "Read" in studio.parts.goals.recent())
        for mac in (studio, book):
            await until(lambda mac=mac: mac.parts.goals.title == (meanwhile or "Read"))
        await asyncio.sleep(0.1)
        assert studio.parts.goals.title == book.parts.goals.title == (meanwhile or "Read")


async def test_with_nothing_shared_of_goals_only_those_of_the_others_come(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.sharing.choose("goals", False)
        studio.window.say("GOAL_SET", title="Look for another job")
        await until(lambda: studio.parts.goals.title == "Look for another job")
        await studio.sharing.settle()
        assert not studio.link.state.goals
        book.clock.passes(10 * MINUTE)
        await works(studio, 10)
        await until(lambda: book.link.state.sessions)
        [session] = book.link.state.sessions.values()
        assert set(session) == {"started_at", "ended_at"}
        # What was while it was off is not told later.
        await studio.sharing.choose("goals", True)
        await studio.sharing.settle()
        assert not studio.link.state.goals
        book.window.say("GOAL_SET", title="Write the thesis")
        await until(lambda: studio.parts.goals.title == "Write the thesis")
        studio.window.say("GOAL_SET", title="Read")
        await until(lambda: book.parts.goals.title == "Read")
        assert "Look for another job" not in book.parts.goals.recent()


@pytest.fixture
def sealed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Everything that is sealed for the others from here on, before it is."""

    found: list[str] = []
    real = envelope.seal

    def seal(key: bytes, contents: Any, bound: bytes) -> bytes:
        found.append(json.dumps(contents, ensure_ascii=False))
        return real(key, contents, bound)

    for module in (chain, node):
        monkeypatch.setattr(module, "seal", seal)
    return found


JOB = "Look for another job"


@pytest.mark.parametrize("day", [True, False])
@pytest.mark.parametrize("goals", [True, False])
async def test_linking_tells_what_the_switches_allow_and_nothing_else(
    tmp_path: Path, relay: str, own: Patient, sealed: list[str], day: bool, goals: bool
) -> None:
    """Somebody can set them before the first link. They hold for that one, for the next, and for
    what this Mac has heard from another that it was linked to before."""

    async def lived(studio: WholeMac, book: WholeMac) -> None:
        for what, on in (("day", day), ("goals", goals)):
            await book.sharing.choose(what, on)
        await works_toward(book, JOB)
        studio.clock.passes(10 * MINUTE)

    async with two_whole(tmp_path, relay, before=lived) as (studio, book):
        for mac in (book, studio):
            await mac.sharing.settle()
        assert any(JOB in letter for letter in sealed) is goals
        assert bool(studio.link.known().stretches) is bool(studio.link.known().sessions) is day
        assert [one.goal for one in goals_of_today(studio)] == ([JOB] if day and goals else [])
        assert studio.parts.goals.recent() == ([JOB] if goals else [])

        # The other one has a goal, too, and then this Mac goes on with a third.
        await works_toward(studio, "Write the thesis")
        book.clock.passes(10 * MINUTE)
        await until(lambda: studio.link.mac in {mac for mac, _ in book.link.state.stretches})
        sealed.clear()
        await book.link.leave()
        third = await WholeMac(tmp_path, "MacBook Air").begins()
        try:
            await let_in(book, third, own.address)
            await until(lambda: book.is_up and third.is_up and not book.link.status().unsent)
            await third.sharing.settle()
            known = third.link.known()
            assert len(known.stretches) == len(known.sessions) == (2 if day else 0)
            told = {str(session.get("goal")) for session in known.sessions.values()}
            both = {JOB, "Write the thesis"}
            assert told == (set() if not day else both if goals else {"None"})
            assert any(JOB in letter or "thesis" in letter for letter in sealed) is goals
        finally:
            await third.dies()


async def works_toward(mac: WholeMac, goal: str) -> None:
    await mac.parts.goals.set(goal)
    await works(mac, 10)
    await mac.parts.sessions.keep()


def goals_of_today(mac: WholeMac) -> list[GoalElsewhere]:
    return mac.parts.macs.goals_of(date.fromisoformat(mac.parts.today.view().day))


@pytest.mark.parametrize("again", ["the same link", "after a restart", "another link"])
async def test_what_was_kept_back_is_not_told_later_either(
    tmp_path: Path, relay: str, own: Patient, sealed: list[str], again: str
) -> None:
    """Neither the goal, nor that somebody was there for it. Also not of a session that ends only
    when goals are shared again, or that begins after that and goes on with the same one."""

    async with two_whole(tmp_path, relay) as (studio, book):
        await book.sharing.choose("goals", False)
        await works_toward(book, JOB)
        await works(book, 6, goes_on=True)
        await book.sharing.choose("goals", True)
        await works(book, 6)
        await book.parts.sessions.keep()
        await works(book, 10)
        await book.parts.sessions.keep()
        studio.clock.passes(40 * MINUTE)
        if again == "after a restart":
            await book.dies()
            await book.begins()
            await until(lambda: book.is_up)
        elif again == "another link":
            await book.link.leave()
            await until(lambda: not studio.link.belongs)
            await let_in(studio, book, own.address)
            await until(lambda: studio.is_up and book.is_up)
        await book.sharing.settle()
        assert not [letter for letter in sealed if JOB in letter]
        assert book.parts.goals.title == JOB and JOB not in studio.parts.goals.recent()
        # Said once more, it is meant for all of them.
        book.clock.passes(MINUTE)
        await works_toward(book, JOB)
        await until(lambda: studio.parts.goals.recent() == [JOB])
        await until(lambda: [one.goal for one in goals_of_today(studio)] == [JOB])


@pytest.mark.parametrize("where", ["here", "there"])
async def test_a_goal_that_was_kept_back_stays_so_when_today_is_erased(
    tmp_path: Path, relay: str, sealed: list[str], where: str
) -> None:
    """It still holds, and it bears a later date from then on, like one that was said just now."""

    async with two_whole(tmp_path, relay) as (studio, book):
        await book.sharing.choose("goals", False)
        await works_toward(book, JOB)
        await book.sharing.choose("goals", True)
        book.clock.passes(MINUTE)
        studio.clock.passes(11 * MINUTE)
        parts = (book if where == "here" else studio).parts
        await parts.erasing.day(date.fromisoformat(parts.today.view().day))
        await until(lambda: not book.parts.day.pages())
        for _ in range(2):
            await works(book, 10)
            await book.parts.sessions.keep()
            await book.sharing.settle()
            assert book.parts.goals.title == JOB and book.parts.today.view().table.strokes
            assert not [letter for letter in sealed if JOB in letter]
            assert (studio.parts.goals.recent(), goals_of_today(studio)) == ([], [])
            await book.parts.day.keep(now=True)
            await book.dies()
            await book.begins()
            await until(lambda: book.is_up)


@pytest.mark.parametrize(
    ("chosen", "there"),
    [
        ({"dollars_a_day": 0.5}, 0.5), ({"suggestions_an_hour": 1}, 1),
        ({"quiet_hours": {"friday": [[0, 24]]}}, {"friday": ((0, 24),)}), ({"goal": JOB}, JOB),
    ],
)  # fmt: skip
async def test_a_choice_that_was_not_written_down_there_does_not_come_back_as_the_old_one(
    tmp_path: Path, relay: str, chosen: dict[str, Any], there: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The write fails once, and Cortex ends before the next try. The old value still stands on that
    disk, and it is no new choice of anybody."""

    [(name, _)] = chosen.items()

    def holds(mac: WholeMac) -> Any:
        return mac.parts.goals.title if name == "goal" else getattr(mac.parts.settings.now, name)

    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.mac.chooses(
            dollars_a_day=5.0, suggestions_an_hour=5, quiet_hours={"monday": [[9, 11]]}
        )
        await studio.parts.goals.set("Write the thesis")
        await until(lambda: book.parts.settings.now == studio.parts.settings.now)
        await until(lambda: book.parts.goals.title == "Write the thesis")
        await book.sharing.settle()
        for mac in (studio, book):
            mac.clock.passes(MINUTE)
        record = (book.parts.goals if name == "goal" else book.parts.settings)._record
        store, real, failed = record._store, record._store.set_json, []

        async def fails_once(key: str, value: Any) -> None:
            about_this = key == record._key and (name != "goal" or value["current"]["title"] == JOB)
            if about_this and not failed:
                failed.append(key)
                raise StorageError("no room for this one")
            await real(key, value)

        monkeypatch.setattr(store, "set_json", fails_once)
        monkeypatch.setattr(store, "again", lambda write, error: None)
        if name == "goal":
            await studio.parts.goals.set(JOB)
        else:
            await studio.mac.chooses(**chosen)
        await until(lambda: failed and holds(book) == there)
        await asyncio.sleep(0.05)
        await book.dies()
        monkeypatch.undo()
        for module in ("stamps", "books", "node"):
            monkeypatch.setattr(f"cortex.link.{module}.MAX_APART_MS", 24 * 3_600_000)
        await book.begins()
        await until(lambda: book.is_up)
        await book.sharing.settle()
        await until(lambda: holds(book) == there)
        assert holds(studio) == there


# -- the day --------------------------------------------------------------------------------


async def works(mac: WholeMac, minutes: int, *, goes_on: bool = False) -> None:
    """Somebody is there for so long, and then locks the screen."""

    for _ in range(minutes):
        mac.mac.played.wait(MINUTE)
        mac.mac.played.was_left(1)
        mac.parts.day.look()
        mac.parts.sessions.look()
    if goes_on:
        return
    mac.mac.played.locked = True
    mac.parts.day.look()
    mac.parts.sessions.look()
    mac.mac.played.locked = False


async def test_the_day_is_one_line_wherever_somebody_was(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        studio.window.say("GOAL_SET", title="Write the thesis")
        await until(lambda: studio.parts.goals.title)
        book.clock.passes(20 * MINUTE)
        await works(studio, 20)
        await until(lambda: book.link.state.sessions)
        [(stretch, end)] = book.link.state.stretches.items()
        assert stretch[0] == studio.link.mac and 18 * 60_000 <= end - stretch[1] <= 20 * 60_000
        [(name, session)] = book.link.state.sessions.items()
        assert name.startswith(studio.link.mac)
        assert set(session) == {"started_at", "ended_at", "goal"}
        assert session["goal"] == "Write the thesis"

        await until(lambda: book.window.days[-1].table.strokes)
        table = book.window.days[-1].table
        assert [(lane.label, lane.here) for lane in table.lanes] == [
            ("MacBook", True), ("Mac Studio", False)
        ]  # fmt: skip
        [stroke] = table.strokes
        assert table.lanes[stroke.lane].label == "Mac Studio" and not stroke.weight

        book.window.say("REQUEST_SESSIONS", day=book.window.days[-1].day)
        await until(lambda: book.window.told("SESSIONS"))
        [reply] = book.window.told("SESSIONS")
        assert reply["sessions"] == [] and reply["elsewhere"] == [{
            "mac": "Mac Studio", "goal": "Write the thesis",
            "start": session["started_at"], "end": session["ended_at"],
        }]  # fmt: skip


async def test_what_happens_while_a_mac_looks_back_is_told_as_well(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whenever it takes part anew, it asks its disk what an earlier process may not have told.
    Somebody works on meanwhile."""

    async with two_whole(tmp_path, relay) as (studio, book):
        asks, answer = asyncio.Event(), asyncio.Event()
        ended_since = book.parts.sessions.ended_since

        async def slowly(moment: int) -> list[SessionReport]:
            asks.set()
            await answer.wait()
            return await ended_since(moment)

        monkeypatch.setattr(book.parts.sessions, "ended_since", slowly)
        await book.sharing.hear(Opened())
        await until(asks.is_set)
        studio.clock.passes(10 * MINUTE)
        await works(book, 10)
        answer.set()
        await until(lambda: studio.link.state.stretches)
        assert studio.link.state.stretches == {
            (book.link.mac, start): end
            for page in book.parts.day.pages().values() for start, end in page.stays
        }  # fmt: skip


async def test_what_another_mac_says_of_its_goals_is_read_with_care(
    tmp_path: Path, relay: str
) -> None:
    """It may run another Cortex. And a day ends in the night, not at midnight."""

    async with two_whole(tmp_path, relay) as (studio, book):
        day = date.fromisoformat(book.window.days[-1].day) - timedelta(days=1)
        four, hour = at_hour(day, NIGHT_ENDS, this_mac()), 3_600_000
        told: list[dict[str, Any]] = [
            {"started_at": four + 5 * hour, "ended_at": four + 6 * hour, "goal": "Write the thesis"},
            {"started_at": four - hour, "ended_at": four + hour, "goal": "Look after the server"},
            {"started_at": four - 3 * hour, "ended_at": four - hour, "goal": "See the end of it"},
            {"started_at": four + 7 * hour, "ended_at": four + 8 * hour},
            {"started_at": four + 7 * hour, "ended_at": four + 8 * hour, "goal": " "},
            {"started_at": four + 7 * hour, "ended_at": four + 8 * hour, "goal": 7},
            {"started_at": "11:00", "ended_at": four + 8 * hour, "goal": "Another time"},
            {"ended_at": four + 8 * hour, "goal": "No time at all"},
        ]
        sessions = {f"{studio.link.mac}-{at}": session for at, session in enumerate(told)}
        await studio.link.share(lambda state, stamp: Shared(sessions=sessions))
        await until(lambda: len(book.link.state.sessions) == len(told))

        def goals(of: WholeMac, day: date) -> list[str]:
            return [one.goal for one in of.parts.macs.goals_of(day)]

        assert goals(book, day) == ["Look after the server", "Write the thesis"]
        assert goals(book, day - timedelta(days=1)) == ["See the end of it", "Look after the server"]
        assert goals(studio, day) == [], "of itself it knows more"


async def test_whoever_closes_the_lid_has_told_how_long_they_were_there(tmp_path: Path, relay: str) -> None:
    """Otherwise the last minutes are missing at the other Mac, and it takes them for a break."""

    async with two_whole(tmp_path, relay) as (studio, book):
        await works(studio, 12, goes_on=True)
        assert studio.parts.day.stay is not None
        began, until_now = studio.parts.day.stay
        assert until_now - began >= 11 * 60_000
        studio.window.say("MAC_NEWS", "question_1", what="falls asleep")
        await until(lambda: studio.window.told("MAC_NEWS") == [{"what": "falls asleep"}])
        await until(lambda: book.link.state.stretches.get((studio.link.mac, began)) == until_now)


async def test_what_a_mac_knew_before_it_was_linked_comes_along(tmp_path: Path, relay: str) -> None:
    async def worked(studio: WholeMac, book: WholeMac) -> None:
        studio.window.say("GOAL_SET", title="Write the thesis")
        await until(lambda: studio.parts.goals.title)
        await works(studio, 10)
        studio.parts.day.spoke()
        await studio.parts.sessions.keep()
        book.clock.passes(10 * MINUTE)

    async with two_whole(tmp_path, relay, before=worked) as (studio, book):
        state = book.link.state
        assert {mac for mac, _ in state.stretches} == {studio.link.mac} == {m for m, _ in state.marks}
        assert [s["goal"] for s in state.sessions.values()] == ["Write the thesis"]
        await until(lambda: book.parts.goals.title == "Write the thesis")
        # A whole season at once is no problem either: the letter is cut in pieces.


async def test_what_was_spent_before_counts_on_both(tmp_path: Path, relay: str) -> None:
    async def spent(_: WholeMac, book: WholeMac) -> None:
        assert await book.link.limits.reserve(300_000)
        await book.link.limits.settle(300_000, 250_000)

    async with two_whole(tmp_path, relay, before=spent) as (studio, book):
        assert studio.link.limits.spent().micros == book.link.limits.spent().micros == 250_000


async def test_the_others_hear_which_cortex_runs_there(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        mac = book.link.mac
        name = studio.link.state.macs[mac].value.name
        await book.dies()
        monkeypatch.setattr("cortex.services.parts.__version__", "9.9.9")
        await book.begins()
        await until(lambda: studio.link.state.macs[mac].value.app == "9.9.9")
        assert studio.link.state.macs[mac].value.name == name


async def test_what_happened_while_the_day_was_not_shared_is_never_told(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await studio.sharing.choose("day", False)
        await works(studio, 10, goes_on=True)
        await studio.sharing.choose("day", True)
        await works(studio, 5)
        await studio.sharing.settle()
        assert not studio.link.state.stretches and not studio.link.state.sessions
        await studio.dies()
        await studio.begins()
        await until(lambda: studio.is_up)
        await studio.sharing.settle()
        assert not studio.link.state.stretches and not studio.link.state.sessions
        book.clock.passes(25 * MINUTE)
        await works(studio, 10)
        await until(lambda: book.link.state.stretches and book.link.state.sessions)


async def test_what_could_not_be_told_before_the_end_is_told_at_the_beginning(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        book.clock.passes(20 * MINUTE)
        studio.sharing._tell = lambda change, may: None  # type: ignore[method-assign]
        await works(studio, 20)
        await studio.parts.day.keep(now=True)
        await studio.parts.sessions.keep()
        assert not studio.link.state.stretches
        await studio.dies()
        # Later than that, and it goes on as if there had been no end.
        studio.clock.passes(6 * MINUTE)
        await studio.begins()
        await until(lambda: book.link.state.stretches and book.link.state.sessions)


async def test_a_mac_that_ends_tells_what_was_over_with_it(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        book.clock.passes(10 * MINUTE)
        for _ in range(10):
            studio.mac.played.wait(MINUTE)
            studio.mac.played.was_left(1)
            studio.parts.day.look()
        await studio.ends()
        await until(lambda: book.link.state.stretches and book.link.state.sessions)


async def test_a_whole_season_comes_along(tmp_path: Path, relay: str) -> None:
    """Ninety days of work, twelve stays on each. It is brought before anybody loses patience."""

    hour, goals = 3_600_000, [f"Chapter {number} of the thesis: {'owls ' * 20}" for number in range(9)]
    stays: list[tuple[int, int]] = []

    async def lived(_: WholeMac, book: WholeMac) -> None:
        # On the hour, so that none of them is cut to a few seconds where a day ends.
        now = -(-book.clock.unix_ms() // hour) * hour
        for day in range(90, 0, -1):
            began = now - day * 24 * hour
            stays.extend((began + n * hour, began + n * hour + 40 * 60_000) for n in range(12))
        await book.parts.day.take_over(stays)
        for number, (start, end) in enumerate(stays[::3]):
            await book.parts._archive.keep(
                SessionReport(
                    schema_version=2, session_id=f"s{number}", goal_title=goals[number % 9],
                    start_time=datetime.fromtimestamp(start / 1000, UTC),
                    end_time=datetime.fromtimestamp(end / 1000, UTC), duration_seconds=2400,
                )
            )  # fmt: skip

    async with two_whole(tmp_path, relay, before=lived) as (studio, book):
        state = studio.link.state
        assert {start for mac, start in state.stretches if mac == book.link.mac} == {s for s, _ in stays}
        assert len(state.sessions) == len(stays) // 3
        assert {told["goal"].split(":")[0] for told in state.sessions.values()} == {
            goal.split(":")[0] for goal in goals
        }
        # The other one draws it like its own, and as quickly.
        began = time.perf_counter()
        view = await studio.parts.today.past(None)
        assert len(view.days) == 14 and time.perf_counter() - began < 1
        for _ in range(20):
            studio.parts.today.view()
        assert (time.perf_counter() - began) / 20 < 0.1


# -- consent ----------------------------------------------------------------------------------


async def withdraws(mac: WholeMac, kind: str) -> None:
    """Somebody takes consent back there, in a Cortex that has a button for it."""

    at = mac.clock.unix_ms()
    await mac.link.share(lambda *_: Shared(revoked={(kind, "a withdrawal"): at}))


async def test_a_withdrawal_counts_on_every_mac_and_a_permission_on_none(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        consent = book.parts._desk.consent
        before = await consent.revision()
        await withdraws(studio, "open_url")
        while (await consent.withdrawals()).minimum <= before:
            await asyncio.sleep(0.01)
        assert (await consent.kinds())["open_url"], "what may be offered is a matter of each Mac"
        count = await consent.revision()
        await book.sharing.settle()
        assert await consent.revision() == count, "it counts once"
        await book.dies()
        await book.begins()
        await until(lambda: book.is_up)
        await book.sharing.settle()
        assert await book.parts._desk.consent.revision() == count, "also after a restart"


async def test_a_withdrawal_from_before_a_mac_came_means_nothing_to_it(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await withdraws(studio, "open_url")
        await until(lambda: book.link.state.revoked)
        third = WholeMac(tmp_path, "MacBook Air")
        await third.begins()
        try:
            await let_in(studio, third, relay)
            await until(lambda: third.is_up)
            await third.sharing.settle()
            assert third.link.state.revoked
            assert await third.parts._desk.consent.revision() == 0
        finally:
            await third.dies()


# -- erasing -----------------------------------------------------------------------------------


async def test_everything_goes_on_every_mac_and_what_came_later_stays(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        book.window.say("GOAL_SET", title="Write the thesis")
        await until(lambda: studio.parts.goals.title)
        await works(book, 10)
        await book.parts.sessions.keep()
        studio.clock.passes(10 * MINUTE)
        await works(studio, 10)
        book.clock.passes(10 * MINUTE)
        await until(lambda: len(book.link.state.stretches) == 2)
        await book.mac.chooses(reasons_off=["adrift"])

        # The other one is away when somebody wants it, and is used meanwhile.
        estimate, now = book.parts.following.estimate, book.clock.unix_ms()
        estimate.said("hard", now - 19 * 60_000, now - 13 * 60_000)
        await book.dies()
        await until(lambda: not studio.link.status().macs[1].connected)
        said = (await studio.parts.erasing.everything(True)).may_stay
        assert said[0] == "MacBook erases it as soon as it is back."
        assert not studio.link.state.stretches and not studio.link.state.goals
        assert studio.parts.goals.recent() == []

        book.clock.passes(5 * MINUTE)
        await book.begins()
        book.link._driver._dial_now = asyncio.Event()  # type: ignore[union-attr]
        book.window.say("GOAL_SET", title="Something new")
        await until(lambda: "Something new" in book.parts.goals.recent())
        estimate, now = book.parts.following.estimate, book.clock.unix_ms()
        assert [hard.start_ms for hard in estimate.day(0, now).hard] == [now - 24 * 60_000]
        estimate.said("hard", now - 3 * 60_000, now)
        folder = book.mac.daemon.home.storage / "sessions"
        [older] = folder.glob("session_*.json")
        await works(book, 10)
        await book.parts.sessions.keep()
        [later] = {*folder.glob("session_*.json")} - {older}
        # The disk goes by the real time, and not by the one that is played here.
        os.utime(later, times=(book.clock.unix_ms() / 1_000,) * 2)
        await until(lambda: "Write the thesis" not in book.parts.goals.recent())
        await until(lambda: book.sharing._erased == max(book.link.state.cleared.values()))
        assert book.parts.goals.recent() == ["Something new"]
        [page] = (await book.parts.day.all()).values()
        assert len(page.stays) == 1
        [session] = await book.parts.sessions.ended_since(0)
        assert session.goal_title == "Something new" and later.exists() and not older.exists()
        rows = await book.mac.daemon.home.database.read(
            lambda c: c.execute("SELECT session_id FROM session_aggregates").fetchall()
        )
        assert [name for (name,) in rows] == [session.session_id]
        assert [hard.start_ms for hard in estimate.day(0, now).hard] == [now - 3 * 60_000]
        assert book.parts.settings.now.reasons_off == ("adrift",), "that is not for others"
        await until(lambda: studio.parts.goals.title == "Something new")


async def test_a_goal_from_after_it_stays_also_if_only_this_mac_knows_it(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await book.sharing.choose("goals", False)
        await book.parts.goals.set("Look for another job")
        book.clock.passes(10 * MINUTE)
        await book.parts.goals.set("Write the thesis")
        studio.clock.passes(5 * MINUTE)
        await studio.parts.erasing.everything(True)
        await until(lambda: book.sharing._erased > 0)
        assert book.parts.goals.recent() == ["Write the thesis"]
        await book.dies()
        await book.begins()
        assert book.parts.goals.recent() == ["Write the thesis"] and not studio.link.state.goals


async def test_the_copy_of_everything_says_what_they_have_told_each_other_and_has_no_key_in_it(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        studio.window.say("GOAL_SET", title="Write the thesis")
        await until(lambda: book.parts.goals.title)
        await works(studio, 10)
        book.clock.passes(10 * MINUTE)
        await until(lambda: book.link.state.sessions)
        text = (await book.parts._home.copy.make()).read_text("utf-8")
        told = json.loads(text)["linked_macs"]
        assert (told["this_mac"], told["relay"]) == (book.link.mac, relay)
        assert [session["goal"] for session in told["known"]["sessions"].values()] == ["Write the thesis"]
        names = {*book.link.others(), book.link.mac}
        secrets = {word for kept in book.pocket.kept.values() for word in re.findall(r"[\w/+=-]{20,}", kept)}
        assert len(secrets - names) >= 4
        assert not [secret for secret in secrets - names if secret in text]


async def lives(studio: WholeMac, book: WholeMac) -> None:
    """Somebody has worked at both of them, each time with a goal. So long ago that the relay has a
    summary of it, and each Mac what all of it adds up to."""

    for mac, goal in ((studio, "Write the thesis"), (book, "Look for another job")):
        mac.window.say("GOAL_SET", title=goal)
        await until(lambda goal=goal: {m.parts.goals.title for m in (studio, book)} == {goal})
        await works(mac, 10)
        await mac.parts.sessions.keep()
        (book if mac is studio else studio).clock.passes(10 * MINUTE)
    start = book.clock.unix_ms() - 60_000
    for number in range(SNAPSHOT_EVERY):
        await book.link.share(lambda *_, at=start + number: Shared(marks={(book.link.mac, at): SPOKE}))
    await until(lambda: studio.link.state == book.link.state and len(studio.link.state.sessions) == 2)
    for mac in (studio, book):
        mac.clock.passes(MINUTE)
    assert stands_there(studio) == {"Write the thesis", "Look for another job"}


def stands_there(mac: WholeMac) -> set[str]:
    """Which of the goals can be read on its disk, whoever looks at it, in whatever file."""

    text = b"".join(path.read_bytes() for path in mac.folder.rglob("*") if path.is_file())
    return {goal for goal in ("Write the thesis", "Look for another job") if goal.encode() in text}


def knows(mac: WholeMac) -> set[str]:
    """The goals that somebody can still see there."""

    known, day = mac.link.known(), date.fromisoformat(mac.parts.today.view().day)
    return {
        *mac.parts.goals.recent(), *(one.goal for one in mac.parts.macs.goals_of(day)),
        *(str(session["goal"]) for session in known.sessions.values()),
    }  # fmt: skip


def how_it_was(mac: WholeMac, how: str) -> None:
    """Why this Mac cannot take part."""

    if how == "the keychain is locked":
        mac.pocket.silent = True
    elif how == "the keys are lost":
        mac.pocket.kept.clear()


@pytest.mark.parametrize("how", ["the keychain is locked", "the keys are lost", "it is switched off"])
@pytest.mark.parametrize("everywhere", [True, False])
async def test_everything_goes_although_this_mac_cannot_take_part(
    tmp_path: Path, relay: str, how: str, everywhere: bool
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await lives(studio, book)
        await studio.dies()
        how_it_was(studio, how)
        await studio.begins(link={"enabled": how != "it is switched off"})
        await until(lambda: studio.link.status().trouble)
        # Whoever is about to erase one day reads beforehand on which Macs it goes.
        about = await studio.parts.erasing.about(date.fromisoformat(studio.parts.today.view().day))
        assert ("on this Mac and on MacBook." in about) is (how == "the keychain is locked"), about
        assert ("Erase it there, too." in about) is (how != "the keychain is locked"), about
        said = (await studio.parts.erasing.everything(everywhere)).may_stay
        assert said[0] == {
            (True, "the keychain is locked"): "MacBook erases it once the keychain of this Mac is unlocked.",
            (True, "the keys are lost"): "Your other Macs can’t be told. Erase it there, too.",
            (True, "it is switched off"): (
                "Your other Macs hear of it only when linking is switched on again. Erase it there, too."
            ),
        }.get((everywhere, how), "This Mac is not linked any more. The others keep what they had from it.")
        assert not knows(studio) and not stands_there(studio)
        assert not studio.link.known().stretches and not studio.link.known().marks

        # What this Mac does from here on stays, whatever becomes of the wish.
        studio.clock.passes(MINUTE)
        studio.window.say("GOAL_SET", title="Something new")
        await until(lambda: studio.parts.goals.title == "Something new")
        await studio.dies()
        studio.pocket.silent = False
        await studio.begins()
        if everywhere and how != "the keys are lost":
            await until(lambda: studio.is_up and not book.parts.goals.former[1:])
            await until(lambda: book.parts.goals.title == "Something new")
            assert not book.link.state.sessions and not stands_there(book)
        else:
            assert "Look for another job" in book.parts.goals.recent(), "nobody has told it"
            assert studio.link.belongs is everywhere
        assert knows(studio) == {"Something new"} and not stands_there(studio)


@pytest.mark.parametrize("how", ["", "the keychain is locked"])
async def test_an_end_in_the_middle_of_erasing_leaves_nothing_half_done(
    tmp_path: Path, relay: str, how: str
) -> None:
    """The others were told, or will be. So what stands here goes with the next start, unasked."""

    async with two_whole(tmp_path, relay) as (studio, book):
        await lives(studio, book)
        await studio.dies()
        how_it_was(studio, how)
        await studio.begins()
        await until(lambda: studio.is_up or studio.link.status().trouble)

        async def dies(*_: object) -> None:
            raise SystemExit("in the middle of it")

        studio.mac.daemon.home.maintenance.erase = dies  # type: ignore[method-assign, assignment]
        with pytest.raises(SystemExit):
            await studio.parts.erasing.everything(True)
        await studio.dies()
        await studio.begins()
        await until(lambda: not studio.parts.goals.recent())
        await studio.sharing.settle()
        assert not knows(studio) and not await studio.parts.sessions.ended_since(0)
        studio.pocket.silent = False
        studio.link.try_again()
        await until(lambda: not book.parts.goals.recent() and not book.link.state.sessions)


async def test_nobody_is_told_to_erase_what_cannot_be_erased_here_now(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        await lives(studio, book)
        monkeypatch.setattr("cortex.storage.maintenance._something_is_being_made", lambda *_, **__: True)
        erasing, today = studio.parts.erasing, date.fromisoformat(studio.parts.today.view().day)
        for erase in (
            lambda: erasing.everything(True), lambda: erasing.everything(False),
            lambda: erasing.day(today),
        ):  # fmt: skip
            with pytest.raises(ActiveInterventionDataError):
                await erase()
        await asyncio.sleep(0.1)
        assert studio.link.belongs and not studio.link.state.cleared and not studio.link.state.forgotten
        await studio.dies()
        await studio.begins()
        assert knows(book) == knows(studio) == {"Write the thesis", "Look for another job"}


async def test_what_was_not_told_yet_is_not_told_once_everything_was_erased(
    tmp_path: Path, relay: str
) -> None:
    """Nobody would show it any more. But it would have left this Mac after all."""

    async with two_whole(tmp_path, relay) as (studio, _):
        told, share = [], studio.link.share

        async def shares(change: Callable[..., Shared]) -> object:
            def noted(state: Shared, stamp: Callable[[], Any]) -> Shared:
                told.append(change(state, stamp))
                return told[-1]

            return await share(noted)

        studio.link.share = shares  # type: ignore[method-assign]
        now = studio.clock.unix_ms()
        async with studio.sharing.holds_still():
            studio.sharing.stayed(now - 60_000, now - 1_000)
            await studio.sharing.erase_everywhere()
        await studio.sharing.settle()
        studio.clock.passes(2 * MINUTE)
        studio.sharing.stayed(now + 60_000, now + 120_000)
        await studio.sharing.settle()
        assert [list(change.stretches.values()) for change in told if change.stretches] == [[now + 120_000]]


async def test_what_was_erased_before_a_mac_came_means_nothing_to_it(tmp_path: Path, relay: str) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        third = WholeMac(tmp_path, "MacBook Air")
        await third.begins()
        try:
            await works(third, 10)
            for mac in (studio, book, third):
                mac.clock.passes(20 * MINUTE if mac is not third else 10 * MINUTE)
            await studio.parts.erasing.everything(True)
            await let_in(studio, third, relay)
            await until(lambda: third.is_up)
            await third.sharing.settle()
            assert third.link.state.cleared
            [page] = third.parts.day.pages().values()
            assert len(page.stays) == 1, "it was never asked for on this one"
        finally:
            await third.dies()


async def test_what_could_not_be_erased_is_tried_again(
    tmp_path: Path, relay: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cortex.services.sharing._AGAIN_AFTER", 0.02)
    async with two_whole(tmp_path, relay) as (studio, book):
        await works(book, 10)
        studio.clock.passes(20 * MINUTE)
        book.clock.passes(10 * MINUTE)
        erase, tried = book.sharing._erase_between, []

        async def stumbles(first: int, until: int) -> object:
            tried.append((first, until))
            if len(tried) == 1:
                raise StorageError("the disk is full")
            return await erase(first, until)

        book.sharing._erase_between = stumbles
        await studio.parts.erasing.everything(True)
        await until(lambda: len(tried) == 2)
        await book.sharing.settle()
        assert book.parts.day.pages() == {} and len(tried) == 2


async def test_what_the_others_have_told_goes_when_its_time_is_over(
    tmp_path: Path, relay: str
) -> None:
    """Also on a Mac that has left them, where nobody else would see to that."""

    async with two_whole(tmp_path, relay) as (studio, book):
        book.clock.passes(10 * MINUTE)
        await works(studio, 10)
        await until(lambda: book.link.state.stretches)
        await book.link.leave()
        retention = book.mac.daemon.home.maintenance.enforce_retention
        for days, there in ((91, True), (2, False)):
            book.clock.passes(days * 24 * 60 * MINUTE)
            await retention()
            assert bool(book.link.known()) is there
        await book.dies()
        await book.begins()
        assert not book.link.known()


async def test_whoever_has_left_erases_also_what_the_others_have_told(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        book.clock.passes(10 * MINUTE)
        await works(studio, 10)
        await until(lambda: book.link.state.stretches)
        await book.link.leave()
        assert book.link.known().stretches, "their days are still one line"
        await book.parts.erasing.everything(False)
        assert not book.link.known()
        await book.dies()
        await book.begins()
        assert not book.link.known(), "nor does it stand on the disk"


async def test_whoever_erases_only_this_mac_is_not_linked_any_more(
    tmp_path: Path, relay: str
) -> None:
    async with two_whole(tmp_path, relay) as (studio, book):
        studio.clock.passes(10 * MINUTE)
        book.clock.passes(10 * MINUTE)
        await works(book, 10)
        studio.clock.passes(10 * MINUTE)
        await until(lambda: studio.link.state.stretches)
        said = (await studio.parts.erasing.everything(False)).may_stay
        assert said[0] == "This Mac is not linked any more. The others keep what they had from it."
        assert not studio.link.belongs and not studio.link.known()
        assert studio.pocket.kept == {}
        await until(lambda: not book.link.belongs)
        [page] = book.parts.day.pages().values()
        assert len(page.stays) == 1, "nothing was erased there"
