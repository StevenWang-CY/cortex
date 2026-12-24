"""Everybody hears what concerns them: a pause, a switch, a limit, an erasing, the end."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from cortex.application.clock import Clock, FakeClock
from cortex.libs.config.settings import CortexConfig, InterventionConfig, StorageConfig
from cortex.services.keeping.local_time import this_mac
from cortex.services.keeping.updating import COSTS
from cortex.services.runtime_daemon import CortexDaemon
from cortex.services.suggesting.suggestions import REST
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME, PlayedMac
from cortex.tests.support.programs import Browser, Tab, until
from cortex.tests.support.socket import settled

MINUTE = 60.0
Begin = Callable[..., Awaitable[Mac]]


@pytest.fixture
async def begin(tmp_path: Path) -> AsyncIterator[Begin]:
    macs: list[Mac] = []

    async def begin() -> Mac:
        mac = Mac(tmp_path, clock=macs[-1].clock if macs else None)
        await mac.begins()
        macs.append(mac)
        return mac

    yield begin
    for mac in macs:
        await mac.ends()


# -- the camera -------------------------------------------------------------


async def test_the_camera_stays_closed_until_somebody_asks_for_a_look(begin: Begin) -> None:
    mac = await begin()
    await mac.passes(10 * MINUTE)
    assert mac.eyes.uses == []
    mac.window.say("CAMERA_ACT", what="look", on=True)
    await until(lambda: mac.eyes.is_open)
    mac.eyes.finds()
    look = await mac.window.hears("LOOK_VIEW", 2)
    assert not mac.eyes.is_open
    assert (look["pulse"]["value"], look["refused"]) == (71.6, "")


def test_the_camera_can_ask_whether_somebody_is_on_a_call(tmp_path: Path) -> None:
    given: list[Callable[[], bool]] = []

    def camera(clock: Clock, *questions: Any) -> PlayedEyes:
        given.extend(questions)
        return PlayedEyes()

    mac = PlayedMac(FakeClock())
    folder = StorageConfig(path=str(tmp_path))
    CortexDaemon(CortexConfig(storage=folder), clock=mac.clock, mac=mac, camera=camera)
    _, on_a_call, _ = given
    assert not on_a_call()
    mac.on_a_call = True
    assert on_a_call()


async def test_a_pause_closes_the_camera_and_nobody_opens_it_before_its_end(begin: Begin) -> None:
    mac = await begin()
    mac.window.say("CAMERA_ACT", what="breath", on=True)
    await until(lambda: mac.eyes.is_open)
    await mac.pauses()
    await until(lambda: not mac.eyes.is_open)
    mac.window.say("CAMERA_ACT", what="look", on=True)
    refused = await mac.window.hears("LOOK_VIEW")
    assert refused["refused"] and mac.eyes.uses == ["breath"]
    await mac.pauses("resume")
    mac.window.say("CAMERA_ACT", what="look", on=True)
    await until(lambda: mac.eyes.is_open)


async def test_quiet_holds_back_suggestions_and_not_the_camera(begin: Begin) -> None:
    mac = await begin()
    mac.window.say("CAMERA_ACT", what="breath", on=True)
    await until(lambda: mac.eyes.is_open)
    await mac.pauses("quiet", 30)
    await settled()
    assert mac.eyes.is_open


async def test_a_window_that_has_left_takes_the_camera_with_it(begin: Begin) -> None:
    mac = await begin()
    mac.window.say("CAMERA_ACT", what="breath", on=True)
    await until(lambda: mac.eyes.is_open)
    await mac.window.goes()
    await until(lambda: not mac.eyes.is_open)


async def test_a_pause_still_holds_after_a_restart(begin: Begin) -> None:
    mac = await begin()
    await mac.pauses()
    await mac.ends()
    again = await begin()
    assert again.window.day.quieted is not None
    again.window.say("CAMERA_ACT", what="look", on=True)
    assert (await again.window.hears("LOOK_VIEW"))["refused"]
    assert again.eyes.uses == []


# -- what is in front --------------------------------------------------------


async def test_nobody_is_asked_what_is_in_front_while_cortex_is_paused(
    begin: Begin,
) -> None:
    mac = await begin()
    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.comes(browser)
    mac.played.front = CHROME
    await mac.passes(MINUTE)
    asked = browser.asked
    assert asked
    await mac.pauses()
    await mac.passes(5 * MINUTE)
    assert browser.asked == asked
    assert await mac.parts.in_front_of_them() is None
    await mac.pauses("resume")
    await mac.passes(MINUTE)
    assert browser.asked > asked


# -- limits -----------------------------------------------------------------


@pytest.mark.parametrize("chosen", [None, 60, 6])
async def test_nobody_is_spoken_to_more_than_six_times_an_hour(
    begin: Begin, chosen: int | None
) -> None:
    """The page offers no more than that. Older settings may say more, or that there is no limit."""

    mac = await begin()
    await mac.chooses(suggestions_an_hour=chosen)
    spoken = [(await mac.parts.spending.speak("adrift")).may for _ in range(7)]
    assert spoken == [True] * 6 + [False]


async def test_the_limits_in_the_settings_are_those_that_hold(begin: Begin) -> None:
    mac = await begin()
    await mac.chooses(suggestions_an_hour=1, dollars_a_day=2.0)
    assert mac.parts.spending.spent().limit == 2_000_000
    await mac.parts.spending.speak("adrift")
    assert not mac.parts.spending.may_speak().may
    await mac.chooses(suggestions_an_hour=None, dollars_a_day=None)
    assert mac.parts.spending.may_speak().may
    assert mac.parts.spending.spent().limit is None


async def test_whatever_is_chosen_the_configuration_stays_as_it_was_handed_over(
    begin: Begin,
) -> None:
    """Two that were built with the same one would otherwise choose for each other."""

    mac = await begin()
    before = mac.daemon.config.model_copy(deep=True)
    terms = before.llm.privacy.required_consent_revision
    await mac.chooses(
        execution_mode="suggest_only", suggestions_an_hour=1, offer_breaks="every",
        break_after_minutes=90, claude=True, claude_terms=terms, claude_through="vertex",
        dollars_a_day=0.5, verbose=True,
    )  # fmt: skip
    asked = mac.parts.claude.config
    assert (asked.provider, asked.daily_cost_budget_usd) == ("vertex", 0.5)
    assert asked.privacy.external_transport_enabled
    assert mac.daemon.config == before


async def test_the_quiet_hours_of_the_week_come_from_the_settings(begin: Begin) -> None:
    mac = await begin()
    assert not mac.parts.quiet.on
    now = this_mac().moment(mac.clock.unix_ms())
    today = now.strftime("%A").lower()
    await mac.chooses(quiet_hours={today: [[now.hour, 24]]})
    assert mac.parts.quiet.on
    assert not mac.parts.quiet.paused, "and nothing stops for it"
    await mac.chooses(quiet_hours={})
    assert not mac.parts.quiet.on


async def test_what_an_older_version_had_spent_today_counts_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its file stays there if somebody has locked it."""

    settings, unlink = tmp_path / "settings", Path.unlink
    settings.mkdir()
    ledger = settings / COSTS

    def locked(path: Path, **how: Any) -> None:
        if path == ledger:
            raise PermissionError
        unlink(path, **how)

    monkeypatch.setattr("cortex.services.runtime_daemon.get_config_dir", lambda: settings)
    monkeypatch.setattr(Path, "unlink", locked)
    first = Mac(tmp_path)
    today = datetime.fromtimestamp(first.clock.unix_ms() / 1000).date().isoformat()
    ledger.write_text(json.dumps({"days": {today: {"total_usd": 0.5}}}))
    await first.begins()
    assert first.parts.spending.spent().micros == 500_000
    await first.ends()
    again = Mac(tmp_path, clock=first.clock)
    await again.begins()
    assert ledger.exists() and again.parts.spending.spent().micros == 500_000
    await again.ends()


# -- erasing ----------------------------------------------------------------


async def test_what_was_learned_is_forgotten_by_everybody_who_has_it(begin: Begin) -> None:
    mac = await begin()
    await mac.passes(10 * MINUTE)
    mac.window.say("GOAL_SET", title="finish the parser")
    await until(lambda: mac.window.day.title == "finish the parser")
    mac.parts.rows.hear([_page("https://a.org/one")])
    assert mac.parts.day.pages() and mac.parts.rows.latest(mac.clock.unix_ms())
    await mac.daemon.home.maintenance.erase(("derived",))
    assert mac.parts.goals.title == ""
    assert mac.parts.rows.latest(mac.clock.unix_ms()) == []
    assert not [stay for page in mac.parts.day.pages().values() for stay in page.stays]


async def test_an_erased_day_is_not_written_down_again_a_moment_later(begin: Begin) -> None:
    """Whoever still knew of it would do that at the next look, or at the end."""

    mac = await begin()
    mac.touched = 5.0
    today = date.fromisoformat(mac.window.day.day)
    mac.window.say("GOAL_SET", title="a private goal")
    await until(lambda: mac.window.day.title == "a private goal")
    await mac.passes(20 * MINUTE)
    mac.parts.sessions.look()
    assert [report.goal_title for report in (await mac.parts.sessions.of(today)).reports] == ["a private goal"]
    await mac.passes(2 * MINUTE)
    mac.parts.sessions.look()
    before = mac.clock.unix_ms()
    await mac.daemon.home.maintenance.erase(("all",))
    await mac.passes(10 * MINUTE)
    mac.parts.sessions.look()
    await mac.parts.write_down()
    await mac.ends()
    again = await begin()
    assert [report.goal_title for report in (await again.parts.sessions.of(today)).reports] == [None]
    stays = [stay for page in again.parts.day.pages().values() for stay in page.stays]
    assert [stay[0] >= before for stay in stays] == [True]


async def test_what_was_agreed_to_and_what_came_of_it_is_forgotten_too(tmp_path: Path) -> None:
    mac = Mac(tmp_path)
    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.begins(browser)
    browser.say("ACTIVITY_SYNC", activities=[_page("https://a.org/two")])
    await until(lambda: mac.window.day.pick_up)
    mac.window.say("PICK_UP_ACT", ids=[mac.window.day.pick_up[0].id], request_id="press")
    done = await mac.window.sees("done")
    helpfulness, desk = mac.daemon.desk.helpfulness, mac.daemon.desk.coordinator
    for number in range(3):
        await helpfulness.shown(f"int_{number}", "adrift", about="finish the parser")
        await helpfulness.ended(f"int_{number}", "turned_down")
    assert not helpfulness.may_say("adrift") and await desk.get_transaction(done.id)

    await mac.daemon.home.maintenance.erase(("all",))
    assert await desk.get_transaction(done.id) is None
    assert helpfulness.may_say("adrift", "finish the parser")
    assert helpfulness.spoken().times == 0
    await mac.ends()


async def test_a_consent_taken_back_is_on_the_disk_before_anybody_goes_on(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    mac = await begin()
    database, firmly = mac.daemon.home.database, []
    transaction = database.transaction

    async def watched(work: Any, *, firm: bool = False) -> Any:
        firmly.append(firm)
        return await transaction(work, firm=firm)

    monkeypatch.setattr(database, "transaction", watched)
    await mac.daemon.desk.consent.withdraw("open_url")
    assert True in firmly


async def test_whoever_had_switched_off_every_step_of_a_reason_never_hears_of_it(
    begin: Begin,
) -> None:
    """What could be switched off once were kinds of steps. Now it is the reasons."""

    mac = await begin()
    await mac.chooses(reasons_off=["scattered"])
    for kind in ("open_url", "highlight_tab"):
        await mac.daemon.desk.consent.switch(kind, on=False)
    await mac.ends()
    again = await begin()
    assert again.parts.settings.now.reasons_off == ("scattered", "hard problem")
    assert all((await again.daemon.desk.consent.kinds()).values())
    await again.chooses(reasons_off=[])
    await again.ends()
    assert (await begin()).parts.settings.now.reasons_off == (), "that was taken over once"


async def test_settings_and_a_pause_outlive_an_erasing_of_everything(begin: Begin) -> None:
    mac = await begin()
    await mac.chooses(break_after_minutes=75)
    await mac.pauses()
    await mac.daemon.home.maintenance.erase(("all",))
    await mac.ends()
    again = await begin()
    assert again.parts.quiet.paused
    assert again.parts.settings.now.break_after_minutes == 75


# -- while it runs ----------------------------------------------------------


async def test_everybody_who_has_something_to_do_by_themselves_does_it(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    mac = await begin()
    at_work: list[str] = []

    def works(name: str) -> Callable[[], Awaitable[None]]:
        async def run() -> None:
            at_work.append(name)

        return run

    everybody = [
        "card", "diagnostics", "handoff", "pages", "quiet", "sessions", "sharing", "suggestions",
        "today", "unwritten",
    ]  # fmt: skip
    elsewhere = {"unwritten": mac.daemon.home.database.unwritten}
    for name in everybody:
        owner = elsewhere.get(name) or getattr(mac.parts, name)
        monkeypatch.setattr(owner, "run", works(name))
    async with asyncio.timeout(5):  # The real one of somebody who is not named here never ends.
        for loop in mac.parts.loops().values():
            await loop()
    assert sorted(at_work) == everybody


# -- the end ----------------------------------------------------------------


async def test_at_the_end_nothing_new_begins_and_what_was_done_is_written_down(
    begin: Begin,
) -> None:
    mac = await begin()
    await mac.passes(10 * MINUTE)
    began = mac.parts.day.stay
    assert began is not None
    mac.parts.wind_down()
    assert await mac.parts.suggestions.look() == REST
    await mac.parts.undo_what_is_open(1.0)
    await mac.parts.write_down()
    await mac.ends()
    again = await begin()
    stays = [stay for page in again.parts.day.pages().values() for stay in page.stays]
    assert [stay[0] for stay in stays] == [began[0]]
    today = date.fromisoformat(again.window.day.day)
    assert len((await again.parts.sessions.of(today)).reports) == 1


async def test_an_end_before_anything_was_read_writes_over_nothing(
    begin: Begin, tmp_path: Path
) -> None:
    """The start can fail anywhere. Then the end comes to owners who know of nothing."""

    mac = await begin()
    await mac.passes(10 * MINUTE)
    await mac.parts.write_down()
    await mac.ends()

    failed = Mac(tmp_path, clock=mac.clock)
    await failed.parts.undo_what_is_open(1.0)
    await failed.parts.write_down()
    await failed.daemon.home.database.close()

    again = await begin()
    assert [stay for page in again.parts.day.pages().values() for stay in page.stays]


async def test_after_a_power_cut_what_was_under_way_is_taken_back_at_once(tmp_path: Path) -> None:
    mac = Mac(tmp_path, intervention=InterventionConfig(undo_minutes=2))
    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.begins(browser)
    browser.say("ACTIVITY_SYNC", activities=[_page("https://a.org/two")])
    await until(lambda: mac.window.day.pick_up)
    row = mac.window.day.pick_up[0].id
    mac.window.say("PICK_UP_ACT", ids=[row], request_id="first")
    done = await mac.window.sees("done")
    assert done.ends == mac.clock.unix_ms() + 2 * MINUTE * 1000, "as long as the settings say"

    browser.hang()
    mac.window.say("PICK_UP_ACT", ids=[row], request_id="second")
    await mac.window.sees("working")
    await until(lambda: browser.missed("INTERVENTION_APPLY"))
    await mac.ends()
    browser.forgets_what_it_missed()

    again = Mac(tmp_path, clock=mac.clock)
    await again.parts.load()
    undos = await again.daemon.desk.coordinator.what_to_say(browser.name)
    assert len(undos.undos) == 1
    await again.begins(browser)
    await again.window.sees("nothing")
    assert browser.addresses == ["https://a.org/one", "https://a.org/two"], "the first one stays"
    await again.ends()


async def test_at_the_end_what_is_under_way_is_taken_back_while_the_browser_is_there(
    tmp_path: Path,
) -> None:
    mac = Mac(tmp_path, intervention=InterventionConfig(undo_minutes=5))
    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.begins(browser)
    browser.say("ACTIVITY_SYNC", activities=[_page("https://a.org/two")])
    await until(lambda: mac.window.day.pick_up)
    browser.hang()
    [row] = mac.window.day.pick_up
    mac.window.say("PICK_UP_ACT", ids=[row.id], request_id="press")
    await mac.window.sees("working")
    await until(lambda: browser.missed("INTERVENTION_APPLY"))
    await settled()
    ending = asyncio.create_task(mac.parts.undo_what_is_open(60.0))
    await mac.window.sees("undoing")
    assert not ending.done(), "it waits for the browser"
    browser.go_on()
    async with asyncio.timeout(5):
        await ending
    assert mac.window.card.phase == "nothing"
    assert browser.addresses == ["https://a.org/one"]
    await mac.ends()


def _page(url: str) -> dict[str, object]:
    return {
        "content_id": url, "platform": "docs", "content_type": "documentation", "title": "Two",
        "url": url, "position_description": "40% read", "duration_spent_s": 300,
        "last_visited": 1_900_000_000_000, "completion_pct": 40,
    }  # fmt: skip
