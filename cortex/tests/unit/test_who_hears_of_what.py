"""Who hears of what, one line of the wiring after the other, through the whole of Cortex.

Each owner has its own tests, and they do not show whether anybody tells it. That is what these are
for: somebody presses something or says something, and something else has to follow from it.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from cortex.application.pace import next_look
from cortex.libs.schemas.views import FocusView
from cortex.services.context_engine import Programs
from cortex.services.llm_engine.client import CLAUDE_IS_OFF, READY
from cortex.services.runtime_daemon import CortexDaemon
from cortex.services.suggesting.suggestions import LOOK
from cortex.storage.key_value_store import LASTING, SQLiteKeyValueStore
from cortex.tests.support.daemon import Wire, running
from cortex.tests.support.mac import Mac
from cortex.tests.support.planner import PlayedPlanner
from cortex.tests.support.played import CHROME, CODE, PlayedMac
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Browser, Editor, Surface, Tab, Window, until
from cortex.tests.support.socket import settled

MINUTE = 60.0
DAY_MS = 24 * 3_600_000
DOCS = Tab(1, "Docs", "https://docs.example.org/", "documentation")
PROBLEM = Tab(1, "Two Sum", "https://leetcode.com/problems/two-sum/")
EVERYTHING = ("all",)

Begin = Callable[..., Awaitable[Mac]]


@pytest.fixture
async def begin(tmp_path: Path) -> AsyncIterator[Begin]:
    macs: list[Mac] = []

    async def begin(
        make: Callable[[Mac], tuple[Surface, ...]] = lambda mac: (), **others: Any
    ) -> Mac:
        macs.append(mac := Mac(tmp_path, **others))
        await mac.begins(*make(mac))
        return mac

    yield begin
    for mac in macs:
        await mac.ends()


async def _an_error_stays(mac: Mac, editor: Editor) -> None:
    """Until there is a suggestion about it."""

    await mac.passes(MINUTE)
    editor.finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
    await mac.passes(9 * MINUTE)
    await until(lambda: mac.window.views and mac.window.card.phase == "proposed")


def _in_front(programs: Programs, program: str) -> bool:
    return programs.word(program) is not None


# -- a pause ------------------------------------------------------------------


async def test_a_pause_stands_on_the_day_at_once_and_so_does_its_end(begin: Begin) -> None:
    mac = await begin()
    await mac.pauses()
    await until(lambda: mac.window.day.quieted is not None)
    await mac.pauses("resume")
    await until(lambda: mac.window.day.quieted is None)


async def test_one_that_cannot_stop_keeps_no_other_from_it(
    begin: Begin, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Nor is the pause forgotten because of it."""

    def fails() -> None:
        raise RuntimeError("it is stuck")

    mac = await begin()
    mac.window.say("CAMERA_ACT", what="breath", on=True)
    await until(lambda: mac.eyes.is_open)
    for part, name in ((mac.parts.claude, "break_off"), (mac.parts.programs, "pause")):
        monkeypatch.setattr(part, name, fails)
    await mac.pauses()
    await until(lambda: not mac.eyes.is_open and mac.window.day.quieted is not None)
    assert mac.parts.following.estimate.now().unknown == "paused"
    assert caplog.text.count("does not stop for a pause") == 2
    lasting = SQLiteKeyValueStore(mac.daemon.home.database, key_prefix=LASTING, clock=mac.clock)
    assert (await _kept(lasting, "quiet"))["kind"] == "pause"


@pytest.mark.parametrize("how", ["a pause", "a switch"])
async def test_nothing_is_estimated_from_the_moment_somebody_does_not_want_it(
    begin: Begin, how: str
) -> None:
    """And not only from the next look on. The page about it says so, too."""

    mac = await begin()
    mac.window.say("PAGE_WATCH", page="focus", on=True)
    await mac.window.hears("FOCUS_VIEW")
    estimate = mac.parts.following.estimate
    assert estimate.now().unknown != "paused"
    if how == "a pause":
        await mac.pauses()
    else:
        await mac.chooses(keyboard_and_mouse=False)
    assert estimate.now().unknown == "paused"
    after = FocusView.model_validate(await mac.window.hears("FOCUS_VIEW", 2))
    assert after.on is (how == "a pause")


async def test_what_programs_said_before_a_pause_counts_for_nothing_after_it(begin: Begin) -> None:
    browser: list[Browser] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        browser.append(Browser(mac.clock, DOCS))
        return tuple(browser)

    mac = await begin(one)
    browser[0].comes_to_the_front("Docs")
    await until(lambda: _in_front(mac.parts.programs, CHROME))
    await mac.pauses()
    assert not _in_front(mac.parts.programs, CHROME)
    await mac.pauses("resume")
    assert not _in_front(mac.parts.programs, CHROME), "it has to say so anew"


async def test_an_attempt_from_before_a_pause_is_none_after_it(begin: Begin) -> None:
    browser: list[Browser] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        browser.append(Browser(mac.clock, PROBLEM))
        return tuple(browser)

    mac = await begin(one)
    mac.played.front = CHROME

    async def is_at_it() -> bool:
        told = await mac.parts.programs.everything()
        return mac.parts.attempts.at(told.context) is not None

    browser[0].say("LEETCODE_CONTEXT_UPDATE", problem_id="two-sum", wrong_answer_count=1)
    await until(lambda: mac.parts.attempts._heard is not None)
    assert await is_at_it()
    await mac.pauses()
    await mac.pauses("resume")
    assert not await is_at_it()


async def test_a_window_that_comes_back_has_to_say_anew_what_it_shows(begin: Begin) -> None:
    editor: list[Editor] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        editor.append(Editor(mac.clock, "/a.py"))
        return tuple(editor)

    mac = await begin(one)
    editor[0].say("IN_FRONT", file={"path": "/a.py"})
    await until(lambda: _in_front(mac.parts.programs, CODE))
    await editor[0].goes()
    await mac.comes(editor[0])
    assert not _in_front(mac.parts.programs, CODE)


# -- what Cortex has said -------------------------------------------------------


async def test_what_cortex_suggests_is_marked_on_the_day_kept_and_noted(begin: Begin) -> None:
    editor: list[Editor] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        editor.append(Editor(mac.clock, "/work/parser.py"))
        return tuple(editor)

    mac = await begin(one)
    assert mac.window.day.table.marks == ()
    await _an_error_stays(mac, editor[0])
    await until(lambda: len(mac.window.day.table.marks) == 1)
    assert _notes(mac)[0] == "Cortex has suggested something."
    [session] = await _sessions(mac)
    assert [one.title for one in session.suggestions] == [mac.window.card.title]


async def test_what_became_of_it_is_kept_and_noted_as_well(begin: Begin) -> None:
    editor: list[Editor] = []

    def two(mac: Mac) -> tuple[Surface, ...]:
        editor.append(Editor(mac.clock, "/work/parser.py"))
        return editor[0], Browser(mac.clock, DOCS)

    mac = await begin(two)
    await _an_error_stays(mac, editor[0])
    await mac.window.press("do")
    await mac.window.sees("done")
    await mac.window.press("undo")
    await mac.window.sees("undone")
    await until(lambda: _notes(mac)[0] == "Something that was agreed to was taken back.")
    [session] = await _sessions(mac)
    assert [one.became for one in session.suggestions] == ["undone"]


async def test_a_break_that_is_offered_is_too(begin: Begin) -> None:
    mac = await begin()
    await mac.chooses(offer_breaks="every", break_after_minutes=30)
    await mac.passes(40 * MINUTE)
    assert len(mac.window.day.table.marks) == 1
    assert _notes(mac)[0] == "Cortex has offered a break."
    [session] = await _sessions(mac)
    assert session.breaks_recommended == 1


async def test_whoever_takes_ten_minutes_has_them_in_quiet(begin: Begin) -> None:
    mac = await begin()
    await mac.passes(100 * MINUTE)
    await mac.window.press("do")
    over = mac.clock.unix_ms() + round(10 * MINUTE * 1000)
    await until(lambda: mac.parts.quiet.now is not None)
    held = mac.parts.quiet.now
    assert held is not None and (held.kind, held.until) == ("quiet", over)
    learned = SQLiteKeyValueStore(mac.daemon.home.database, clock=mac.clock)
    async with asyncio.timeout(5):
        # Once they have got up before that, it was a break.
        while (await _kept(learned, "breaks"))["offers"][0][1] != over:
            await asyncio.sleep(0.01)


async def test_nobody_is_offered_a_break_from_a_film(begin: Begin) -> None:
    mac = await begin()
    browser = Browser(mac.clock, Tab(1, "Ten hours of rain", "https://www.youtube.com/", "video"))
    await mac.comes(browser)
    mac.played.front, mac.played.plays = CHROME, True
    browser.comes_to_the_front("Ten hours of rain")
    await until(lambda: _in_front(mac.parts.programs, CHROME))
    await mac.passes(100 * MINUTE)
    assert mac.window.views == []
    mac.played.plays = False
    await mac.passes(MINUTE)
    assert mac.window.card.title.endswith("without a break.")


async def test_whoever_has_breathed_along_has_had_a_break(begin: Begin) -> None:
    mac = await begin()
    await mac.passes(100 * MINUTE)
    assert mac.parts.breaks.lately().worked >= 90 * MINUTE * 1000
    mac.window.answers("BREATHING_SCREEN", elapsed_seconds=300.0, completed=True)
    await mac.window.press("breathe")
    await until(lambda: mac.parts.breaks.lately().worked == 0)
    [session] = await _sessions(mac)
    assert [taken.duration_seconds for taken in session.break_records] == [300]


async def test_whoever_gets_up_without_a_press_has_taken_the_break(begin: Begin) -> None:
    mac = await begin()
    await mac.passes(91 * MINUTE)
    assert mac.window.card.phase == "proposed"
    mac.touched = None
    await mac.waits(6 * MINUTE)
    mac.touched = 12.0
    await mac.passes(MINUTE)
    assert mac.window.card.phase == "gone", "nobody reads that it is time for what they have had"
    assert mac.daemon.desk.helpfulness.spoken().taken == 1


def _notes(mac: Mac) -> list[str]:
    return [one.text for one in mac.parts.diagnostics.now().happened]


async def _sessions(mac: Mac) -> list[Any]:
    mac.parts.sessions.look()
    [day] = await mac.parts.day.all()
    return list((await mac.parts.sessions.of(day)).reports)


# -- everything is erased ---------------------------------------------------------


async def test_what_was_only_remembered_goes_with_everything_else(begin: Begin) -> None:
    """None of it is on the disk, and all of it is about the person."""

    browser: list[Browser] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        browser.append(Browser(mac.clock, PROBLEM))
        return tuple(browser)

    mac = await begin(one)
    parts, mac.played.front = mac.parts, CHROME
    browser[0].comes_to_the_front("Two Sum")
    browser[0].say("LEETCODE_CONTEXT_UPDATE", problem_id="two-sum", wrong_answer_count=1)
    await until(lambda: parts.attempts._heard is not None and _in_front(parts.programs, CHROME))
    for _ in range(2):
        mac.window.say("CAMERA_ACT", what="look", on=True)
        await until(lambda: mac.eyes.is_open)
        mac.eyes.finds()
        await until(lambda: not mac.eyes.is_at_work)
    assert mac.eyes.earlier == (71.6,), "the second look is told what the first has found"
    assert len(_notes(mac)) > 1

    await mac.daemon.home.maintenance.erase(EVERYTHING)
    assert not _in_front(parts.programs, CHROME)
    assert parts.attempts.at((await parts.programs.everything()).context) is None
    assert _notes(mac) == []
    mac.window.say("CAMERA_ACT", what="look", on=True)
    await until(lambda: mac.eyes.is_open)
    assert mac.eyes.earlier == ()
    mac.eyes.finds()


@pytest.mark.parametrize("where", ["here", "at another Mac"])
async def test_nobody_speaks_of_what_was_noticed_before_everything_was_erased(
    begin: Begin, where: str
) -> None:
    editor: list[Editor] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        editor.append(Editor(mac.clock, "/work/parser.py"))
        return tuple(editor)

    mac = await begin(one)
    await mac.passes(MINUTE)
    editor[0].finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
    await mac.passes(7 * MINUTE)
    maintenance = mac.daemon.home.maintenance
    if where == "here":
        await maintenance.erase(EVERYTHING)
    else:
        # This one hears of it a little later, or of another day, since which nothing has changed.
        await maintenance.erase_between(0, mac.clock.unix_ms() - 5_000)
    await mac.passes(20 * MINUTE)
    assert mac.window.views == []


async def _has_learned_something(begin: Begin) -> Mac:
    """Somebody has worked for forty minutes with a goal, in one file, takes no break that is
    offered, and has let a suggestion pass."""

    def one(mac: Mac) -> tuple[Surface, ...]:
        return (Editor(mac.clock, "/work/parser.py", repository="github.com/me/work"),)

    mac = await begin(one)
    editor, parts = mac._there[1], mac.parts
    assert isinstance(editor, Editor)
    mac.window.say("GOAL_SET", title="finish the parser")
    await until(lambda: mac.window.day.title == "finish the parser")
    editor.comes_to_the_front()
    await mac.passes(40 * MINUTE)
    await parts.breaks.offered()
    await mac.daemon.desk.helpfulness.shown("int_1", "adrift")
    await mac.daemon.desk.helpfulness.ended("int_1", "turned_down")
    await parts.onward.keep()
    return mac


async def test_what_was_learned_of_somebody_goes_with_everything_else(begin: Begin) -> None:
    mac = await _has_learned_something(begin)
    parts, learned = mac.parts, SQLiteKeyValueStore(mac.daemon.home.database, clock=mac.clock)
    name, consent = parts.names.digest("github.com/me/work"), mac.daemon.desk.consent
    await consent.switch("open_url", on=False)
    assert (await _kept(learned, "onward"))["goals"] and (await _kept(learned, "breaks"))["offers"]

    await mac.daemon.home.maintenance.erase(EVERYTHING)
    assert parts.breaks.lately() == (0, 0)
    assert parts.names.digest("github.com/me/work") != name
    assert all((await consent.kinds()).values()), "as for somebody new"
    await parts.onward.keep()
    await parts.breaks.breathed(300)
    assert (await _kept(learned, "onward"))["goals"] == {}, "nor is it written down again"
    assert (await _kept(learned, "breaks"))["offers"] == []


@pytest.mark.parametrize("what", ["everything", "that day"])
async def test_nobody_remembers_when_they_were_on_a_goal_that_is_erased(begin: Begin, what: str) -> None:
    mac = await _has_learned_something(begin)
    day = date.fromisoformat(mac.window.day.day)
    mac.parts.sessions.look()
    await mac.parts.sessions.keep()
    mac.clock.sleep(DAY_MS)
    before, now = mac.parts.last_on_it, mac.clock.unix_ms()
    await until(lambda: before.of("finish the parser", now) is not None)
    if what == "everything":
        await mac.daemon.home.maintenance.erase(EVERYTHING)
    else:
        await mac.parts.erasing.day(*await mac.parts.today.edges(day))
    assert before.of("finish the parser", now) is None
    await settled(50)
    assert before.of("finish the parser", now) is None, "nor does anybody find it again"


async def test_where_they_were_a_moment_ago_is_in_a_copy_and_there_after_the_end(
    begin: Begin,
) -> None:
    """By itself it is written down every five minutes."""

    mac = await _has_learned_something(begin)
    learned = SQLiteKeyValueStore(mac.daemon.home.database, clock=mac.clock)

    async def ago() -> int:
        [there] = (await _kept(learned, "onward"))["goals"].values()
        return mac.clock.unix_ms() - int(there["at"])

    await mac.passes(2 * MINUTE)
    assert await ago() >= 2 * MINUTE * 1000
    copy = json.loads((await mac.daemon.home.copy.make()).read_text("utf-8"))
    assert await ago() == 0
    [session] = [file for name, file in copy["files"].items() if name.startswith("sessions/")]
    assert session["duration_seconds"] > 41 * MINUTE
    await mac.passes(2 * MINUTE)
    assert await ago() >= 2 * MINUTE * 1000
    await mac.parts.write_down()
    assert await ago() == 0
    await mac.passes(12 * MINUTE)
    assert 0 < await ago() <= 5 * MINUTE * 1000


async def test_what_is_too_old_to_count_goes_with_the_daily_round(begin: Begin) -> None:
    """Also if nobody opens anything that would have shown it."""

    mac = await _has_learned_something(begin)
    maintenance, database = mac.daemon.home.maintenance, mac.daemon.home.database
    learned = SQLiteKeyValueStore(database, clock=mac.clock)
    lasting = SQLiteKeyValueStore(database, key_prefix=LASTING, clock=mac.clock)
    await maintenance.enforce_retention()
    assert (await _kept(learned, "onward"))["goals"]
    assert (await _kept(learned, "what_was_said"))["said"]
    mac.clock.sleep(29 * DAY_MS)
    await maintenance.enforce_retention()
    assert (await _kept(learned, "onward"))["goals"] == {}
    assert (await _kept(learned, "what_was_said"))["said"] == []
    assert (await _kept(lasting, "programs"))["programs"], "whoever has been here is known longer"
    mac.clock.sleep(62 * DAY_MS)
    await maintenance.enforce_retention()
    assert (await _kept(lasting, "programs"))["programs"] == {}


async def _kept(store: SQLiteKeyValueStore, name: str) -> dict[str, Any]:
    kept = await store.get_json(name)
    assert kept is not None
    return kept


# -- a setting --------------------------------------------------------------------


async def test_whoever_wants_more_in_the_log_has_it_at_once(begin: Begin) -> None:
    mac = await begin()
    log = logging.getLogger("cortex")
    before = log.level
    try:
        await mac.chooses(verbose=True)
        assert log.getEffectiveLevel() == logging.DEBUG
        await mac.chooses(verbose=False)
        assert log.getEffectiveLevel() > logging.DEBUG
    finally:
        log.setLevel(before)


async def test_claude_is_there_from_the_moment_it_is_switched_on_until_it_is_switched_off(
    begin: Begin,
) -> None:
    planner = PlayedPlanner()
    mac = await begin(planner=planner)
    assert mac.parts.claude.state == CLAUDE_IS_OFF
    await mac.switches_claude_on()
    assert mac.parts.claude.state == READY and planner.closed == 0
    await until(lambda: mac.window.told("CLAUDE_VIEW"))
    assert mac.window.told("CLAUDE_VIEW")[-1]["title"] == "Claude is asked when you want it."
    await mac.chooses(claude=False)
    await until(lambda: planner.closed == 1)
    assert mac.parts.claude.state == CLAUDE_IS_OFF


async def test_the_page_about_claude_hears_whatever_changes_what_it_says(begin: Begin) -> None:
    planner = PlayedPlanner()
    mac = await begin(planner=planner)
    await mac.switches_claude_on()

    def first_line() -> str:
        return str(mac.window.told("CLAUDE_VIEW")[-1]["title"])

    await until(lambda: mac.window.told("CLAUDE_VIEW"))
    planner.heard("auth_error")
    await until(lambda: first_line() == "Anthropic does not take the key.")
    planner.heard("works")
    await until(lambda: first_line() == "Claude is asked when you want it.")
    await mac.says_go_ahead()
    await until(lambda: first_line() == "Claude is asked beforehand.")
    await mac.chooses(dollars_a_day=0.01)
    await until(lambda: first_line() == "Claude is at its limit.")


async def test_a_row_says_at_once_that_cortex_only_shows_things(begin: Begin) -> None:
    browser: list[Browser] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        browser.append(Browser(mac.clock, DOCS))
        return tuple(browser)

    mac = await begin(one)
    page = {
        "content_id": DOCS.address, "platform": "docs", "content_type": "documentation",
        "title": "Docs", "url": DOCS.address, "position_description": "40% read",
        "duration_spent_s": 300, "last_visited": mac.clock.unix_ms(), "completion_pct": 40,
    }  # fmt: skip
    browser[0].say("ACTIVITY_SYNC", activities=[page])
    await until(lambda: mac.window.day.pick_up)
    assert mac.window.day.pick_up[0].note is None
    await mac.chooses(execution_mode="suggest_only")
    await until(lambda: mac.window.day.pick_up[0].note == "Cortex only shows things")


async def test_once_cortex_only_shows_things_a_press_does_nothing(begin: Begin) -> None:
    """The window may not have heard of it when somebody presses."""

    editor: list[Editor] = []

    def two(mac: Mac) -> tuple[Surface, ...]:
        editor.append(Editor(mac.clock, "/work/parser.py"))
        return editor[0], Browser(mac.clock, DOCS)

    mac = await begin(two)
    await _an_error_stays(mac, editor[0])
    before = mac.window.card
    assert before.main is not None and before.main.act == "do"
    await mac.chooses(execution_mode="suggest_only")
    after = await mac.window.press("do", before)
    assert (after.phase, after.main) == ("proposed", None)


async def test_macos_asks_for_the_camera_when_somebody_wants_the_glances(begin: Begin) -> None:
    mac = await begin()
    mac.eyes.allowed = "not asked"
    await mac.chooses(camera="desk")
    await mac.chooses(look_if_there=True)
    await until(lambda: mac.eyes.uses == ["look"])
    await until(lambda: not mac.eyes.is_at_work)
    # On a Mac without a camera of its own nothing could be asked before one was chosen.
    await mac.chooses(camera="built-in")
    await until(lambda: mac.eyes.uses == ["look", "look"])


async def test_a_film_is_nothing_to_go_on_with_for_whoever_has_named_a_goal(begin: Begin) -> None:
    browser: list[Browser] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        browser.append(Browser(mac.clock, DOCS))
        return tuple(browser)

    def titles() -> list[str]:
        return [row.title for row in mac.window.day.pick_up]

    mac = await begin(one)
    paper = _half_read(mac, "Parsing expression grammars", "pdf")
    browser[0].say("ACTIVITY_SYNC", activities=[paper, _half_read(mac, "Ten best scenes", "video")])
    await until(lambda: len(titles()) == 2)
    mac.window.say("GOAL_SET", title="finish the parser")
    await until(lambda: titles() == ["Parsing expression grammars"])


def _half_read(mac: Mac, title: str, kind: str) -> dict[str, Any]:
    """As a browser tells of a page."""

    return {
        "content_id": title, "platform": "web", "content_type": kind, "title": title,
        "url": f"https://example.org/{kind}", "position_description": "half of it",
        "duration_spent_s": 600, "last_visited": mac.clock.unix_ms(), "completion_pct": 50,
    }  # fmt: skip


@pytest.mark.parametrize("change", [{"suggestions": False}, "its reason"])
async def test_a_suggestion_that_is_switched_off_goes_from_the_screen(
    begin: Begin, change: Any
) -> None:
    editor: list[Editor] = []

    def one(mac: Mac) -> tuple[Surface, ...]:
        editor.append(Editor(mac.clock, "/work/parser.py"))
        return tuple(editor)

    mac = await begin(one)
    await _an_error_stays(mac, editor[0])
    shown = mac.parts.card.current
    assert shown is not None
    await mac.chooses(**(change if isinstance(change, dict) else {"reasons_off": [shown.rule]}))
    await mac.window.sees("gone")


class AtWork:
    """Somebody at a Mac on which Cortex runs with its loops, who has a suggestion in front of them:
    a page in the browser would help with an error in the editor."""

    def __init__(self, time: PlayedTime, daemon: CortexDaemon) -> None:
        self.time, self.daemon = time, daemon
        self.window = Window()
        self.browser = Browser(time.clock, DOCS)
        self.editor = Editor(time.clock, "/work/parser.py", repository="github.com/me/work")

    async def gets_a_suggestion(self) -> None:
        wire = Wire(self.daemon)
        for surface in (self.window, self.browser, self.editor):
            await surface.comes(wire)
        await self.time.passes(2 * MINUTE)
        self.editor.finds(
            "'str' object is not callable", 88, source="Pyright", code="reportCallIssue"
        )
        while not self.window.views or self.window.card.phase != "proposed":
            await self.time.passes(10)

    async def goes(self) -> None:
        for surface in (self.window, self.browser, self.editor):
            await surface.goes()


def _at_work(folder: Path, story: Callable[[AtWork], Awaitable[None]]) -> None:
    async def told(time: PlayedTime) -> None:
        mac = PlayedMac(time.clock)

        async def types() -> None:
            """And thinks for a moment after every word."""

            while True:
                mac.is_typed_on()
                await asyncio.sleep(12)

        typing = asyncio.create_task(types())
        async with running(folder, clock=time.clock, mac=mac) as daemon:
            somebody = AtWork(time, daemon)
            await somebody.gets_a_suggestion()
            await story(somebody)
            await somebody.goes()
        typing.cancel()

    in_played_time(told)


def test_a_changed_setting_is_on_the_card_at_once(tmp_path: Path) -> None:
    """And not when somebody happens to look at it next, which may be in half a minute."""

    async def story(they: AtWork) -> None:
        assert they.window.card.main is not None
        they.window.say("SETTINGS_SYNC", change={"execution_mode": "suggest_only"})
        await they.time.passes(0.2)
        assert they.window.card.main is None

    _at_work(tmp_path, story)


def test_whoever_has_just_said_something_aloud_is_left_alone_like_somebody_who_types(
    tmp_path: Path,
) -> None:
    async def story(time: PlayedTime) -> None:
        mac, window = PlayedMac(time.clock), Window()
        editor = Editor(time.clock, "/work/parser.py")
        async with running(tmp_path, clock=time.clock, mac=mac) as daemon:
            for surface in (window, editor):
                await surface.comes(Wire(daemon))
            # In the end they have rested for half a minute, but for a word to an assistant.
            mac.is_used_at(range(0, 9 * 60, 5))
            await time.passes(20)
            editor.finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
            await time.passes(8 * MINUTE)
            mac.listening = frozenset({"com.example.assistant"})
            # Until shortly before the next look.
            await time.passes(next_look(LOOK, time() + MINUTE) - time() - 0.5)
            assert window.views == []
            mac.listening = frozenset()
            await time.passes(9)
            assert window.views == []
            await time.passes(4)
            assert window.card.phase == "proposed"
            for surface in (window, editor):
                await surface.goes()

    in_played_time(story)


# -- what is looked up and written down meanwhile ----------------------------------


def test_a_session_is_written_down_while_it_goes_on_and_as_soon_as_it_is_over(
    tmp_path: Path,
) -> None:
    """Whoever pulls the plug loses five minutes of it at most, and nothing of the one before."""

    def kept() -> float:
        """Minutes."""

        [session] = (tmp_path / "sessions").glob("session_*.json")
        return float(json.loads(session.read_text("utf-8"))["duration_seconds"]) / 60

    async def story(they: AtWork) -> None:
        def so_far() -> float:
            stay = they.daemon.parts.day.stay
            assert stay is not None
            return (stay[1] - stay[0]) / 60_000

        await they.time.passes(19 * MINUTE)
        assert so_far() - 5 < kept() < so_far()
        they.window.say("GOAL_SET", title="write to the landlord")
        await they.time.passes(1)
        assert so_far() - 0.5 < kept()

    _at_work(tmp_path, story)


# -- a program that does not answer ------------------------------------------------


def test_what_a_browser_does_not_answer_is_asked_of_it_again_also_without_a_card(
    tmp_path: Path,
) -> None:
    """After half a minute. The card has gone by then, and what was done is still there."""

    async def story(they: AtWork) -> None:
        await they.window.press("do")
        await they.window.sees("done")
        await they.time.passes(61 - they.time() % 60)
        they.browser.hang()
        await they.window.press("undo")
        await they.window.sees("undoing")
        await they.window.press("close")
        await they.window.sees("gone")
        await they.time.passes(37)
        asked = [one for one in they.browser.missing if one["type"] == "INTERVENTION_RESTORE"]
        assert len(asked) == 2
        they.browser.go_on()

    _at_work(tmp_path, story)


# -- the end -----------------------------------------------------------------------


def test_the_end_waits_for_nobody_who_is_not_there(tmp_path: Path) -> None:
    """What a browser has to take back that is closed, it is asked for when it is back."""

    async def story(they: AtWork) -> None:
        await they.window.press("do")
        await they.window.sees("done")
        await they.browser.goes()
        await until(lambda: not they.daemon.server.connected("chrome"))
        await they.window.press("undo")
        await they.window.sees("undoing")
        before = they.time()
        await they.daemon.stop()
        assert they.time() - before < 1.0

    _at_work(tmp_path, story)


def test_during_the_end_nobody_can_agree_to_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It would be done, and nobody would be there to take it back."""

    async def story(they: AtWork) -> None:
        close, pressed = they.daemon.parts.looking.close, []

        async def slowly() -> None:
            """The first step of the end takes a moment, and the windows are heard meanwhile."""

            they.window.say(
                "SUGGESTION_ACT", id=they.window.card.id, act="do", request_id="late",
                manifest_sha256=they.window.card.manifest_sha256,
                step_ids=they.window.card.step_ids,
            )  # fmt: skip
            await asyncio.sleep(0.5)
            pressed.append(list(they.browser.addresses))
            await close()

        monkeypatch.setattr(they.daemon.parts.looking, "close", slowly)
        await they.daemon.stop()
        assert pressed == [[DOCS.address]] == [they.browser.addresses]

    _at_work(tmp_path, story)
