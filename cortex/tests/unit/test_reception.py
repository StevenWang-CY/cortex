"""What a client hears when it comes, what it can ask for, and what it may not."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.auth import load_or_create_token
from cortex.libs.schemas.realtime import BreathingDone, BreathingScreen
from cortex.services.api_gateway.line import Line
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME
from cortex.tests.support.programs import Browser, Editor, Tab, until
from cortex.tests.support.socket import Peer, settled

MINUTE = 60.0
FRONT = {"title": "One", "url": "https://a.org", "tab_type": "documentation"}


@pytest.fixture
async def mac(tmp_path: Path) -> AsyncIterator[Mac]:
    mac = Mac(tmp_path)
    await mac.begins()
    yield mac
    await mac.ends()


@pytest.fixture
async def browser(mac: Mac) -> Browser:
    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.comes(browser)
    return browser


async def asks(peer: Peer, question: str, answer: str, **payload: Any) -> Mapping[str, Any]:
    """Ask, and take the answer that names this question."""

    peer.say(question, "question_1", **payload)
    await until(
        lambda: any(f["correlation_id"] == "question_1" for f in peer.heard[-3:])
    )
    [found] = [f for f in peer.heard if f["correlation_id"] == "question_1"]
    assert found["type"] == answer, found
    peer.heard.remove(found)
    return dict(found["payload"])


def page(url: str = "https://a.org/two", read: str = "40% read") -> dict[str, object]:
    return {
        "content_id": url, "platform": "docs", "content_type": "documentation", "title": "Two",
        "url": url, "position_description": read, "duration_spent_s": 300,
        "last_visited": 1_900_000_000_000, "completion_pct": 40,
    }  # fmt: skip


# -- coming -----------------------------------------------------------------


async def test_whoever_comes_hears_first_what_may_be_done_and_then_the_day(
    mac: Mac, browser: Browser
) -> None:
    said = [frame["type"] for frame in browser.heard]
    assert said[:3] == ["AUTH_OK", "SETTINGS_SYNC", "DAY_VIEW"]
    [settings] = browser.told("SETTINGS_SYNC")
    assert settings == {
        "execution_mode": "authorized", "minimum_consent_revision": 0, "new_tab_page": None
    }, "a browser has no business with the rest"
    assert mac.settings["settings"]["suggestions"] is True


async def test_everybody_hears_of_a_change_that_concerns_them(mac: Mac, browser: Browser) -> None:
    await mac.chooses(new_tab_page=True)
    await until(lambda: browser.told("SETTINGS_SYNC")[-1]["new_tab_page"] is True)
    await mac.chooses(execution_mode="suggest_only")
    await until(lambda: browser.told("SETTINGS_SYNC")[-1]["execution_mode"] == "suggest_only")
    # What was agreed to under an older revision is good for nothing any more.
    await mac.daemon.desk.consent.withdraw("open_url")
    await mac.parts.reception.tell_settings()
    await until(lambda: browser.told("SETTINGS_SYNC")[-1]["minimum_consent_revision"] == 1)


async def test_whoever_comes_back_is_asked_again_at_once_for_what_it_has_missed(
    mac: Mac, browser: Browser
) -> None:
    """Otherwise it would hear of it only after a while, because it was asked just now."""

    browser.say("ACTIVITY_SYNC", activities=[page()])
    await until(lambda: mac.window.day.pick_up)
    mac.window.say("PICK_UP_ACT", ids=[mac.window.day.pick_up[0].id], request_id="press_1")
    await mac.window.sees("done")
    browser.hang()
    await mac.window.press("undo")
    await until(lambda: browser.missed("INTERVENTION_RESTORE"))
    await browser.goes()
    browser.forgets_what_it_missed()
    await browser.comes()
    await mac.window.sees("undone")
    assert browser.addresses == ["https://a.org/one"]


async def test_the_window_hears_which_programs_are_connected_whenever_that_changes(
    mac: Mac,
) -> None:
    assert mac.window.told("CONNECTED") == [{"programs": []}]
    chrome = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    cursor = Editor(mac.clock, "/a.py")
    cursor.program = "Cursor"
    await mac.comes(chrome)
    await mac.comes(cursor)
    now = await mac.window.hears("CONNECTED", 3)
    assert now == {"programs": [{"kind": "chrome", "name": ""}, {"kind": "vscode", "name": "Cursor"}]}
    second = Editor(mac.clock, "/b.py", name="editor_window_2")
    second.program = "Cursor"
    await mac.comes(second)
    assert (await mac.window.hears("CONNECTED", 4)) == now, "two windows of one program are one"
    await chrome.goes()
    await until(lambda: len(mac.window.told("CONNECTED")[-1]["programs"]) == 1)
    assert chrome.told("CONNECTED") == cursor.told("CONNECTED") == []


async def test_a_window_that_comes_later_hears_who_is_there(mac: Mac, browser: Browser) -> None:
    late = Peer(kind="desktop", name="desktop_2")
    await mac.comes(late)
    assert (await late.hears("CONNECTED"))["programs"] == [{"kind": "chrome", "name": ""}]


# -- what is in front -------------------------------------------------------


async def test_a_browser_that_says_itself_what_is_in_front_is_asked_no_more_often_than_that(
    mac: Mac, browser: Browser
) -> None:
    """An extension that is asked every ten seconds never sleeps."""

    mac.played.front = CHROME
    await mac.passes(MINUTE)
    assert browser.asked == 6, "this one has never said anything"
    browser.say("IN_FRONT", tab=FRONT)
    await until(lambda: mac.parts.programs.used(_line(mac, browser)))
    await mac.passes(5 * MINUTE)
    assert browser.asked == 7
    browser.say("IN_FRONT")
    browser.say("GOAL_SET", title="after that")
    await until(lambda: mac.parts.goals.title == "after that")
    await mac.passes(5 * MINUTE)
    assert browser.asked == 7, "it shows something that is nobody's business"


async def test_during_a_pause_nobody_takes_note_of_what_is_in_front(
    mac: Mac, browser: Browser
) -> None:
    await mac.pauses()
    browser.say("IN_FRONT", tab=FRONT)
    browser.say("GOAL_SET", title="after that")
    await until(lambda: mac.parts.goals.title == "after that")
    assert not mac.parts.programs.used(_line(mac, browser))


# -- settings ---------------------------------------------------------------


async def test_a_step_is_over_once_something_is_saved_has_run_or_was_judged(
    mac: Mac, browser: Browser
) -> None:
    """Then it is time for what is about the task. In a pause nobody takes note of it."""

    editor = Editor(mac.clock, "/a.py")
    await mac.comes(editor)

    async def is_over(program: Browser | Editor, about: str, **said: object) -> bool:
        """After this word."""

        mac.played.wait(MINUTE)
        at = mac.clock.continuous_ns() / 1e9
        program.say(about, **said)
        program.say("GOAL_SET", title=f"what comes after {at}")
        await until(lambda: mac.parts.goals.title == f"what comes after {at}")
        return mac.parts.moment.good(at, "the task", waits_since=at, hands=3.0) is not None

    async def is_judged(wrong: int) -> bool:
        said = {"problem_id": "two-sum", "wrong_answer_count": wrong}
        return await is_over(browser, "LEETCODE_CONTEXT_UPDATE", **said)

    assert await is_over(editor, "STEP", what="saved")
    assert [await is_judged(wrong) for wrong in (1, 1, 2)] == [False, False, True]
    assert mac.parts.following.going().failed is None
    assert await is_over(editor, "STEP", what="failed")
    assert mac.parts.following.going().failed == mac.clock.continuous_ns() / 1e9
    await mac.pauses()
    assert not await is_over(editor, "STEP", what="failed")
    assert not await is_judged(3)


async def test_only_the_window_can_change_settings(mac: Mac, browser: Browser) -> None:
    browser.say("SETTINGS_SYNC", change={"suggestions": False})
    browser.say("GOAL_SET", title="after that")
    await until(lambda: mac.window.day.title == "after that")
    assert mac.parts.settings.now.suggestions is True


async def test_what_cannot_hold_is_refused_by_name(mac: Mac) -> None:
    mac.window.say("SETTINGS_SYNC", change={"break_after_minutes": -1, "suggestions_an_hour": 3})
    await until(lambda: any(said["refused"] for said in mac.window.told("SETTINGS_SYNC")))
    [answer] = [said for said in mac.window.told("SETTINGS_SYNC") if said["refused"]]
    assert set(answer["refused"]) == {"break_after_minutes"}
    assert answer["settings"]["suggestions_an_hour"] == 3


async def test_what_an_older_window_has_kept_is_taken_over_once(mac: Mac) -> None:
    assert mac.settings["nothing_chosen"] is True
    mac.window.say("SETTINGS_SYNC", older={"daily_llm_budget_usd": 3.0, "webcam_enabled": True})
    await until(lambda: mac.settings["settings"]["dollars_a_day"] == 3.0)
    assert mac.settings["nothing_chosen"] is False
    mac.window.say(
        "SETTINGS_SYNC", older={"daily_llm_budget_usd": 9.0}, change={"suggestions_an_hour": 3}
    )
    await until(lambda: mac.settings["settings"]["suggestions_an_hour"] == 3)
    assert mac.settings["settings"]["dollars_a_day"] == 3.0


async def test_a_new_key_is_used_at_once(mac: Mac, monkeypatch: pytest.MonkeyPatch) -> None:
    async def use() -> str:
        return "refused"

    monkeypatch.setattr(mac.parts.reception, "_ask", _with(mac, use_new_key=use))
    mac.window.say("SETTINGS_SYNC", new_key=True)
    await until(lambda: mac.window.told("TEST_PROVIDER_RESULT"))
    [told] = mac.window.told("TEST_PROVIDER_RESULT")
    assert (told["key"], told["ok"]) == ("refused", False), "and whoever gave it hears that"


async def test_nobody_waits_until_a_provider_has_said_whether_a_key_works(
    mac: Mac, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = asyncio.Event()

    async def use() -> str:
        await said.wait()
        return "works"

    monkeypatch.setattr(mac.parts.reception, "_ask", _with(mac, use_new_key=use))
    mac.window.say("SETTINGS_SYNC", new_key=True)
    await mac.pauses()
    assert mac.window.told("TEST_PROVIDER_RESULT") == []
    said.set()
    await until(lambda: mac.window.told("TEST_PROVIDER_RESULT"))


async def test_what_is_said_to_a_key_is_never_said_of_another_provider(
    mac: Mac, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody pastes a key of Anthropic, and goes on through Amazon before there is an answer."""

    asked, said = asyncio.Event(), asyncio.Event()

    async def use() -> str:
        asked.set()
        await said.wait()
        return "refused"

    monkeypatch.setattr(mac.parts.reception, "_ask", _with(mac, use_new_key=use))
    mac.window.say("SETTINGS_SYNC", new_key=True)
    await asked.wait()
    await mac.chooses(claude_through="bedrock")
    said.set()
    await until(lambda: mac.window.told("TEST_PROVIDER_RESULT"))
    [told] = mac.window.told("TEST_PROVIDER_RESULT")
    assert (told["provider"], told["ok"], told["key"]) == ("direct", False, "refused")


async def test_of_two_keys_only_what_is_said_to_the_last_one_is_told(
    mac: Mac, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = ["workspace_missing", "refused"]

    async def use() -> str:
        answer = answers.pop()
        if answers:
            await asyncio.sleep(0.05)
        return answer

    monkeypatch.setattr(mac.parts.reception, "_ask", _with(mac, use_new_key=use))
    mac.window.say("SETTINGS_SYNC", new_key=True)
    await until(lambda: len(answers) == 1)
    mac.window.say("SETTINGS_SYNC", new_key=True)
    await asyncio.sleep(0.1)
    told = mac.window.told("TEST_PROVIDER_RESULT")
    assert [one["key"] for one in told] == ["workspace_missing"]


# -- questions --------------------------------------------------------------


async def test_the_days_and_sessions_can_be_asked_for(mac: Mac) -> None:
    mac.window.say("GOAL_SET", title="finish the parser")
    await mac.passes(12 * MINUTE)
    days = await asks(mac.window, "REQUEST_DAYS", "DAYS_VIEW")
    assert days["days"]
    mac.parts.sessions.look()
    await mac.parts.sessions.keep()
    today = mac.window.day.day
    sessions = await asks(mac.window, "REQUEST_SESSIONS", "SESSIONS", day=today)
    assert [s["goal_title"] for s in sessions["sessions"]] == ["finish the parser"]


async def test_while_others_see_the_screen_nobody_is_told_what_the_day_was_made_of(
    mac: Mac,
) -> None:
    mac.window.say("GOAL_SET", title="a private goal")
    await until(lambda: mac.parts.goals.title)
    await mac.passes(12 * MINUTE)
    mac.parts.sessions.look()
    day = mac.window.day.day
    mac.played.mirrored = True
    mac.parts.today.changed()
    await until(lambda: mac.window.day.hide_words)
    sessions = await asks(mac.window, "REQUEST_SESSIONS", "SESSIONS", day=day)
    assert (sessions["sessions"], sessions["error"]) == ([], None)
    days = await asks(mac.window, "REQUEST_DAYS", "DAYS_VIEW")
    assert days["days"] and "private" not in str(days)
    mac.played.mirrored = False
    sessions = await asks(mac.window, "REQUEST_SESSIONS", "SESSIONS", day=day)
    assert [session["goal_title"] for session in sessions["sessions"]] == ["a private goal"]


async def test_what_is_damaged_is_counted_and_costs_no_other(mac: Mac) -> None:
    mac.window.say("GOAL_SET", title="finish the parser")
    await mac.passes(12 * MINUTE)
    await mac.parts.write_down()
    [file] = (mac.daemon.home.storage / "sessions").glob("session_*.json")
    file.write_text("{", encoding="utf-8")
    kept = await asks(mac.window, "REQUEST_SESSIONS", "SESSIONS", day=mac.window.day.day)
    # What goes on now is known from memory. The damaged one is of the same day.
    assert (kept["unreadable"], kept["error"]) == (1, None)


@pytest.mark.parametrize(
    ("what", "does"),
    [("falls asleep", "falls_asleep"), ("is awake", "is_awake"), ("clock was set", "look_now")],
)
async def test_what_happens_to_this_mac_is_seen_to_before_it_is_answered(
    mac: Mac, monkeypatch: pytest.MonkeyPatch, what: str, does: str
) -> None:
    did: list[str] = []

    async def falls_asleep() -> None:
        did.append("falls_asleep")

    monkeypatch.setattr(mac.parts.link, "falls_asleep", falls_asleep)
    for name in ("is_awake", "look_now"):
        monkeypatch.setattr(mac.parts.link, name, partial(did.append, name))
    assert await asks(mac.window, "MAC_NEWS", "MAC_NEWS", what=what) == {"what": what}
    assert did == [does]


async def test_a_question_that_makes_no_sense_is_answered_too(mac: Mac) -> None:
    answer = await asks(mac.window, "REQUEST_SESSIONS", "ERROR", day="yesterday")
    assert answer["code"] == "no_answer"


async def test_what_claude_has_cost_in_the_last_24_hours(mac: Mac) -> None:
    await mac.chooses(dollars_a_day=2.0)
    assert await mac.parts.spending.reserve(750_000)
    cost = await asks(mac.window, "COST_REQUEST", "COST_RESPONSE")
    assert (cost["spent_usd"], cost["limit_usd"], cost["one_more_fits"]) == (0.75, 2.0, True)
    assert await mac.parts.spending.reserve(1_249_000)
    cost = await asks(mac.window, "COST_REQUEST", "COST_RESPONSE")
    assert cost["spent_usd"] < 2.0 and not cost["one_more_fits"]
    mac.clock.advance(wall_ms=25 * 3_600_000, monotonic_ns=25 * 3_600 * 10**9)
    cost = await asks(mac.window, "COST_REQUEST", "COST_RESPONSE")
    assert cost["spent_usd"] == 0


async def test_whether_claude_could_be_asked(mac: Mac) -> None:
    told = await asks(mac.window, "TEST_PROVIDER", "TEST_PROVIDER_RESULT", provider="direct")
    assert (told["ok"], told["error"]) == (False, "claude_is_off")
    told = await asks(mac.window, "TEST_PROVIDER", "TEST_PROVIDER_RESULT", provider="vertex")
    assert (told["ok"], told["error"]) == (False, "another provider is chosen")


async def test_cortex_quits_only_for_whoever_shows_the_key_again(
    mac: Mac, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []
    monkeypatch.setattr(
        mac.parts.reception, "_ask", _with(mac, quit=lambda: asked.append(True))
    )
    mac.window.say("SHUTDOWN", auth_token="a guess")
    mac.window.say("GOAL_SET", title="after that")
    await until(lambda: mac.window.day.title == "after that")
    assert asked == []
    mac.window.say("SHUTDOWN", auth_token=load_or_create_token())
    await until(lambda: asked)


# -- the camera, and Diagnostics --------------------------------------------


async def test_only_the_window_can_open_the_camera(mac: Mac, browser: Browser) -> None:
    browser.say("CAMERA_ACT", what="look", on=True)
    browser.say("GOAL_SET", title="after that")
    await until(lambda: mac.window.day.title == "after that")
    assert mac.eyes.uses == []


async def test_diagnostics_is_told_for_as_long_as_it_wants_to_be(
    mac: Mac, browser: Browser
) -> None:
    telling = asyncio.create_task(mac.parts.diagnostics.run())
    await settled(50)
    assert mac.window.told("STATE_UPDATE") == []
    mac.window.say("STATE_WATCH", on=True)
    state = await mac.window.hears("STATE_UPDATE")
    assert state["store"] == {"degraded": False, "set_aside": 0}
    assert state["connected_clients"] == ["chrome", "desktop"]
    assert state["happened"][0]["text"] == "Chrome has connected."
    await browser.goes()
    state = await mac.window.hears("STATE_UPDATE", 2)
    assert state["happened"][0]["text"] == "Chrome has left."
    mac.window.say("STATE_WATCH", on=False)
    mac.window.say("GOAL_SET", title="after that")
    await until(lambda: mac.window.day.title == "after that")
    await browser.comes()
    await settled(50)
    assert len(mac.window.told("STATE_UPDATE")) == 2
    assert browser.told("STATE_UPDATE") == []
    telling.cancel()


# -- pages to go on with ----------------------------------------------------


async def test_a_press_on_a_row_opens_exactly_that_page_and_it_can_be_undone(
    mac: Mac, browser: Browser
) -> None:
    browser.say("ACTIVITY_SYNC", activities=[page(), page("https://a.org/three", "page 2 of 9")])
    await until(lambda: len(mac.window.day.pick_up) == 2)
    wanted = next(row for row in mac.window.day.pick_up if row.href == "https://a.org/two")
    mac.window.say("PICK_UP_ACT", ids=[wanted.id], request_id="press_1")
    await mac.window.sees("done")
    assert browser.addresses == ["https://a.org/one", "https://a.org/two"]
    await mac.window.press("undo")
    await mac.window.sees("undone")
    assert browser.addresses == ["https://a.org/one"]


async def test_a_row_that_is_another_one_by_now_opens_nothing(mac: Mac, browser: Browser) -> None:
    browser.say("ACTIVITY_SYNC", activities=[page()])
    await until(lambda: mac.window.day.pick_up)
    [old] = mac.window.day.pick_up
    browser.say("ACTIVITY_SYNC", activities=[{**page(read="80% read"), "completion_pct": 80}])
    await until(lambda: [row.id for row in mac.window.day.pick_up] != [old.id])
    told = len(mac.window.days)
    mac.window.say("PICK_UP_ACT", ids=[old.id], request_id="press_1")
    await until(lambda: len(mac.window.days) > told)
    assert [row.detail for row in mac.window.day.pick_up] == ["80% read"], "the answer to it"
    assert browser.addresses == ["https://a.org/one"]
    assert mac.window.views == []


async def test_what_is_for_tomorrow_is_not_opened_now(mac: Mac, browser: Browser) -> None:
    browser.say("ACTIVITY_SYNC", activities=[page()])
    await until(lambda: len(mac.window.day.pick_up) == 1)
    before = mac.window.day
    mac.window.say(
        "PICK_UP_ACT", ids=[before.pick_up[0].id], tomorrow=True, request_id="press_1"
    )
    await until(lambda: mac.window.day.rev > before.rev)
    await mac.waits(1)
    assert browser.addresses == ["https://a.org/one"]


async def test_without_a_browser_a_row_says_why_it_cannot_be_opened(
    mac: Mac, browser: Browser
) -> None:
    browser.say("ACTIVITY_SYNC", activities=[page()])
    await until(lambda: mac.window.day.pick_up)
    assert mac.window.day.pick_up[0].note is None
    await browser.goes()
    await until(lambda: mac.window.day.pick_up[0].note == "No browser is connected")


async def test_during_a_pause_nobody_takes_note_of_pages(mac: Mac, browser: Browser) -> None:
    await mac.pauses()
    browser.say("ACTIVITY_SYNC", activities=[page()])
    browser.say("GOAL_SET", title="after that")
    await until(lambda: mac.parts.goals.title == "after that")
    assert mac.parts.rows.latest(mac.clock.unix_ms()) == []


# -- what is asked of the clients -------------------------------------------


async def test_a_break_ends_when_the_window_says_so_and_is_noted(mac: Mac) -> None:
    await mac.passes(12 * MINUTE)
    mac.parts.sessions.look()
    mac.window.answers("BREATHING_SCREEN", elapsed_seconds=300.0, completed=True)
    await mac.parts.breathe()
    [screen] = mac.window.told("BREATHING_SCREEN")
    assert screen["duration_seconds"] == 300
    await mac.parts.sessions.keep()
    sessions = await asks(mac.window, "REQUEST_SESSIONS", "SESSIONS", day=mac.window.day.day)
    assert [s["breaks_taken"] for s in sessions["sessions"]] == [1]


async def test_without_a_window_there_is_no_break(mac: Mac) -> None:
    await mac.window.goes()
    done = await mac.parts.reception.breathe(BreathingScreen(duration_seconds=60))
    assert done == BreathingDone(elapsed_seconds=0, completed=False)


async def test_browser_and_editor_are_asked_to_erase_everything_and_the_window_is_not(
    mac: Mac, browser: Browser
) -> None:
    editor = Editor(mac.clock, "/a.py")
    await mac.comes(editor)
    for program in (browser, editor):
        program.answers("FORGET_EVERYTHING", forgotten=True)
    assert await mac.parts.forgetting.everything() == ()
    assert [len(p.told("FORGET_EVERYTHING")) for p in (browser, editor, mac.window)] == [1, 1, 0]


async def test_pages_from_before_are_not_shown_again_when_a_browser_comes_back(
    mac: Mac, browser: Browser
) -> None:
    """It tells of them before it hears that they are erased."""

    old = {**page(), "last_visited": mac.clock.unix_ms() - 1_000}
    browser.say("ACTIVITY_SYNC", activities=[old])
    await until(lambda: mac.window.day.pick_up)
    await browser.goes()
    await mac.daemon.home.maintenance.erase(("all",))
    await mac.parts.forgetting.everything()
    await until(lambda: not mac.window.day.pick_up)
    mac.clock.advance(wall_ms=1_000)
    new = {**page("https://a.org/new"), "title": "New", "last_visited": mac.clock.unix_ms()}
    await browser.comes()
    browser.say("ACTIVITY_SYNC", activities=[old, new])
    await until(lambda: mac.window.day.pick_up)
    assert [row.title for row in mac.window.day.pick_up] == ["New"]
    assert len(browser.told("FORGET_EVERYTHING")) == 1


async def test_a_program_takes_back_what_it_did_before_it_erases_how(
    mac: Mac, browser: Browser
) -> None:
    browser.answers("FORGET_EVERYTHING", forgotten=False)
    assert await mac.parts.forgetting.everything() != ()
    browser.say("ACTIVITY_SYNC", activities=[page()])
    await until(lambda: mac.window.day.pick_up)
    mac.window.say("PICK_UP_ACT", ids=[mac.window.day.pick_up[0].id], request_id="press_1")
    await mac.window.sees("done")
    await browser.goes()
    await mac.window.press("undo")
    before = len(browser.heard)
    await browser.comes()
    await browser.hears("FORGET_EVERYTHING", 2)
    said = [frame["type"] for frame in browser.heard[before:]]
    assert said.index("INTERVENTION_RESTORE") < said.index("FORGET_EVERYTHING")
    await mac.window.sees("undone")


def _line(mac: Mac, peer: Peer) -> Line:
    [line] = [line for line in mac.daemon.server.connected() if line.id == peer.name]
    return line


def _with(mac: Mac, **changes: Callable[..., object]) -> Any:
    return replace(mac.parts.reception._ask, **changes)  # type: ignore[arg-type]
