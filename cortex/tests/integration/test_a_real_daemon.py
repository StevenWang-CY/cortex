"""The daemon as it runs, with programs that connect to its sockets.

Only the Mac under it is played: who is at it, its camera, and in the long story its clock.
"""

from __future__ import annotations

import asyncio
import json
import socket
import urllib.request
from pathlib import Path

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.auth import load_or_create_token
from cortex.libs.schemas.intervention import (
    InterventionPlan,
    MicroStep,
    SuggestedAction,
    UIPlan,
)
from cortex.services.intervention_engine.manifest import build_action_manifest
from cortex.services.runtime_daemon import CortexDaemon
from cortex.services.suggesting.card import Suggestion
from cortex.tests.support.daemon import Wire, running
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played import CODE, PlayedMac
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Browser, Editor, Tab, Window, until

THESIS, SHOP = "github.com/me/thesis", "github.com/me/shop"
PARSER = "/work/thesis/parser.py"
DOCS = Tab(1, "str.split", "https://docs.python.org/3/library/stdtypes.html", "documentation")
MINUTE = 60.0


async def _works(mac: PlayedMac) -> None:
    """Somebody writes and thinks, and writes again."""

    while True:
        mac.is_typed_on()
        await asyncio.sleep(7)


def test_a_morning_with_cortex(tmp_path: Path) -> None:
    """From the first start to the last end, with the loops of the daemon and through its real
    sockets, in played time."""

    async def story(time: PlayedTime) -> None:
        mac, eyes = PlayedMac(time.clock), PlayedEyes()
        browser = Browser(time.clock, DOCS)
        editor = Editor(time.clock, PARSER, repository=THESIS)
        working = asyncio.create_task(_works(mac))

        async with running(tmp_path, clock=time.clock, mac=mac, eyes=eyes) as daemon:
            # Everybody connects, and hears how things stand.
            wire = Wire(daemon)
            window = await Window().comes(wire)
            assert window.told("SETTINGS_SYNC")[-1]["nothing_chosen"] is True
            assert window.day.title_is_goal is False
            await editor.comes(wire)
            await browser.comes(wire)
            assert [one["kind"] for one in window.told("CONNECTED")[-1]["programs"]] == [
                "chrome", "vscode"
            ]  # fmt: skip

            # Settings, a goal and a day.
            window.say("SETTINGS_SYNC", change={"suggestions_an_hour": 3, "reasons_off": ["adrift"]})
            chosen = await window.hears("SETTINGS_SYNC", 2)
            assert (chosen["settings"]["suggestions_an_hour"], chosen["refused"]) == (3, {})
            window.say("GOAL_SET", title="finish the parser")
            await until(lambda: browser.days[-1].title == "finish the parser")
            await time.passes(2 * MINUTE)
            assert len(window.day.table.strokes) == 1, window.day.table

            # Something is wrong in the file, and stays wrong.
            mac.front = CODE
            editor.finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
            await time.passes(8.5 * MINUTE)
            assert window.cards == [], "they are in the middle of a line"
            editor.says_step("saved")
            await time.passes(7)
            [card] = window.cards
            assert card.title == "The same error for eight minutes."
            assert editor.asked > 0 and browser.asked == 0, "only the program in front is asked"
            await window.press("do")
            await window.sees("done")
            assert len(browser.addresses) == 2
            await window.press("undo")
            await window.sees("undone")
            assert browser.addresses == [DOCS.address]

            # Diagnostics is open for a while, and somebody looks into the camera.
            window.say("STATE_WATCH", on=True)
            assert (await window.hears("STATE_UPDATE"))["store"]["degraded"] is False
            window.say("CAMERA_ACT", what="look", on=True)
            await until(lambda: eyes.is_open)
            await time.passes(MINUTE)
            eyes.finds()
            look = await window.hears("LOOK_VIEW", 2)
            assert look["pulse"]["value"] == 71.6 and not eyes.is_open
            state = await window.hears("STATE_UPDATE", 3)
            assert "The camera was open" in state["happened"][0]["text"]
            window.say("STATE_WATCH", on=False)
            window.say("GOAL_SET", title="finish the parser, really")
            await until(lambda: window.day.title.endswith("really"))
            told = len(window.told("STATE_UPDATE"))
            await time.passes(MINUTE)
            assert len(window.told("STATE_UPDATE")) == told

            # A pause: nobody is asked for anything, and the camera stays closed.
            window.say("PAUSE_ACT", kind="pause", minutes=60)
            await until(lambda: window.day.quieted is not None)
            asked = editor.asked, browser.asked
            mac.asked.clear()
            window.say("CAMERA_ACT", what="look", on=True)
            assert (await window.hears("LOOK_VIEW", 3))["refused"] == "Cortex is paused"
            await time.passes(5 * MINUTE)
            assert (editor.asked, browser.asked) == asked
            assert set(mac.asked) <= {"others_see_it", "microphone_in_use"}, "about the person"
            window.say("PAUSE_ACT", kind="resume")
            await until(lambda: window.day.quieted is None)

            # A window that has the camera crashes.
            window.say("CAMERA_ACT", what="breath", on=True)
            await until(lambda: eyes.is_open)
            await wire.breaks(window)
            await until(lambda: not eyes.is_open)
            assert [line.kind for line in daemon.server.connected()] == ["chrome", "vscode"]
            await window.comes(wire)

            # Cortex is started again in the middle of an undo.
            await _offers_to_show_a_file(daemon, THESIS, time.clock)
            await window.sees("proposed")
            await window.press("do")
            await window.sees("done")
            assert editor.file.path == "src/parser.py"
            await editor.goes()
            await window.press("undo")
            await window.goes()
            await browser.goes()
            ports = daemon.config.api.port, daemon.config.api.ws_port
        for port in ports:
            socket.create_server(("127.0.0.1", port)).close()

        async with running(tmp_path, clock=time.clock, mac=mac, eyes=eyes) as daemon:
            wire = Wire(daemon)
            await window.comes(wire)
            assert window.day.title == "finish the parser, really"
            assert window.told("SETTINGS_SYNC")[-1]["settings"]["suggestions_an_hour"] == 3
            await window.sees("undoing")
            await editor.comes(wire)
            await window.sees("undone")
            assert editor.file.path == PARSER
            await window.goes()
            await editor.goes()
        working.cancel()
        assert eyes.uses == ["look", "breath"] and not eyes.is_open

    in_played_time(story, within=20)


async def _offers_to_show_a_file(
    daemon: CortexDaemon, repository: str, clock: Clock = SYSTEM_CLOCK
) -> None:
    step = SuggestedAction(
        action_type="open_workspace_file",
        target="src/parser.py",
        label="parser.py, line 88",
        metadata={"repository": repository, "path": "src/parser.py", "line": 88},
    )
    plan = InterventionPlan(
        level="overlay_only", headline="It broke here", situation_summary="",
        primary_focus="parser.py", micro_steps=[MicroStep.model_validate({"text": "Look"})],
        ui_plan=UIPlan.model_validate({}), suggested_actions=[step],
    )  # fmt: skip
    manifest = build_action_manifest(plan, consent_policy=daemon.desk.policy, clock=clock)

    async def nothing_against_it() -> None:
        return None

    why = await daemon.parts.card.offer(Suggestion("adrift", manifest, plan), nothing_against_it)
    assert why is None, why


def test_a_card_at_work_says_after_five_seconds_that_nobody_has_to_wait(tmp_path: Path) -> None:
    """Not at the next time somebody happens to look, and without a look more than that."""

    async def story(time: PlayedTime) -> None:
        async with running(tmp_path, clock=time.clock) as daemon:
            wire = Wire(daemon)
            window = await Window().comes(wire)
            editor = await Editor(time.clock, "/a.py", repository=THESIS).comes(wire)
            # Somebody has just looked, and would not do so again for more than seven seconds.
            await time.passes(5 - time() % 5 + 2.6)
            await _offers_to_show_a_file(daemon, THESIS, time.clock)
            await window.sees("proposed")
            editor.hang()
            window.say(
                "SUGGESTION_ACT", id=window.card.id, act="do", request_id="press",
                manifest_sha256=window.card.manifest_sha256, step_ids=window.card.step_ids,
            )  # fmt: skip
            await window.sees("working")
            pressed = time()
            await time.passes(4.9)
            assert window.card.asides == ()
            await time.passes(0.2)
            await until(lambda: window.card.asides)
            assert time() - pressed < 5.5
            await window.press("close")
            assert window.card.phase == "gone"
            await time.passes(5)
            editor.go_on()
            await window.sees("done")
            await window.goes()
            await editor.goes()

    in_played_time(story)


async def test_one_of_two_editor_windows_is_away_during_the_undo(tmp_path: Path) -> None:
    """The other one stays connected all the time. It must not hide that this one is back."""

    async with running(tmp_path) as daemon:
        wire = Wire(daemon)
        window = await Window().comes(wire)
        shop = await Editor(SYSTEM_CLOCK, "/shop/a.py", name="shop_window", repository=SHOP).comes(wire)
        thesis = await Editor(
            SYSTEM_CLOCK, "/thesis/notes.md", name="thesis_window", repository=THESIS
        ).comes(wire)
        await _offers_to_show_a_file(daemon, THESIS)
        await window.sees("proposed")
        await window.press("do")
        await window.sees("done")
        assert (thesis.file.path, shop.file.path) == ("src/parser.py", "/shop/a.py")

        await thesis.goes()
        await window.press("undo")
        await asyncio.sleep(0.2)
        assert window.card.phase == "undoing", "the only one who can take it back is away"
        assert shop.undone == [], "and nobody else is asked"

        await thesis.comes(wire)
        await window.sees("undone")
        assert (thesis.file.path, shop.file.path) == ("/thesis/notes.md", "/shop/a.py")
        for surface in (window, shop, thesis):
            await surface.goes()


async def test_an_undo_ends_although_cortex_was_started_again_meanwhile(tmp_path: Path) -> None:
    async with running(tmp_path) as daemon:
        wire = Wire(daemon)
        window = await Window().comes(wire)
        editor = await Editor(SYSTEM_CLOCK, "/a.py", repository=THESIS).comes(wire)
        await _offers_to_show_a_file(daemon, THESIS)
        await window.sees("proposed")
        await window.press("do")
        await window.sees("done")
        await editor.goes()
        await window.press("undo")
        await window.goes()

    async with running(tmp_path) as daemon:
        wire = Wire(daemon)
        window = await Window().comes(wire)
        await window.sees("undoing")
        await editor.comes(wire)
        await window.sees("undone")
        assert editor.file.path == "/a.py"
        await window.goes()
        await editor.goes()


def test_an_undo_that_may_have_got_lost_is_asked_for_again_and_again(tmp_path: Path) -> None:
    """After half a minute, and then after one, two and four."""

    async def story(time: PlayedTime) -> None:
        async with running(tmp_path, clock=time.clock) as daemon:
            wire = Wire(daemon)
            window = await Window().comes(wire)
            editor = await Editor(time.clock, "/a.py", repository=THESIS).comes(wire)
            await _offers_to_show_a_file(daemon, THESIS, time.clock)
            await window.sees("proposed")
            await window.press("do")
            await window.sees("done")
            editor.hang()
            await window.press("undo")
            asked = []
            for minutes in (2, 2, 5):
                await time.passes(minutes * MINUTE)
                asked.append(sum(frame["type"] == "INTERVENTION_RESTORE" for frame in editor.missing))
            assert asked == [3, 4, 5]
            assert window.card.phase == "gone", "it goes on without the card"
            editor.go_on()
            await until(lambda: editor.file.path == "/a.py")
            await window.goes()
            await editor.goes()

    in_played_time(story)


async def test_what_is_under_way_when_cortex_ends_is_taken_back_first(tmp_path: Path) -> None:
    async with running(tmp_path) as daemon:
        wire = Wire(daemon)
        window = await Window().comes(wire)
        editor = await Editor(SYSTEM_CLOCK, "/a.py", repository=THESIS).comes(wire)
        await _offers_to_show_a_file(daemon, THESIS)
        await window.sees("proposed")
        editor.hang()
        window.say(
            "SUGGESTION_ACT", id=window.card.id, act="do", request_id="press",
            manifest_sha256=window.card.manifest_sha256, step_ids=window.card.step_ids,
        )  # fmt: skip
        await until(lambda: editor.missed("WORKSPACE_REPORT"))
        editor.go_on(only="WORKSPACE_REPORT")
        await until(lambda: editor.missed("INTERVENTION_APPLY"))
        ending = asyncio.create_task(daemon.stop())
        async with asyncio.timeout(2):
            await window.sees("undoing")  # and not only when it is over
        editor.go_on()
        await ending
    assert editor.undone
    assert editor.file.path == "/a.py"


async def test_in_a_thread_of_the_app_it_runs_as_well(tmp_path: Path) -> None:
    """Signals reach the main thread alone, and that one belongs to the window."""

    async def live() -> bool:
        async with running(tmp_path) as daemon:
            return daemon.is_ready

    assert await asyncio.to_thread(asyncio.run, live())


async def test_whoever_erases_everything_hears_who_may_still_have_something(
    tmp_path: Path,
) -> None:
    async with running(tmp_path) as daemon:
        wire = Wire(daemon)
        window = await Window().comes(wire)
        editor = await Editor(SYSTEM_CLOCK, "/a.py").comes(wire)
        window.say("GOAL_SET", title="finish the parser")
        await until(lambda: window.day.title == "finish the parser")
        editor.answers("FORGET_EVERYTHING", forgotten=True)
        assert await asyncio.to_thread(_erases_everything, daemon) == []
        await until(lambda: window.day.title != "finish the parser")
        editor.answers("FORGET_EVERYTHING")
        assert await asyncio.to_thread(_erases_everything, daemon) == [
            "VS Code has not said that it has erased everything. Cortex asks it again."
        ]
        await window.goes()
        await editor.goes()


async def test_an_editor_that_was_not_open_erases_everything_as_soon_as_it_is(
    tmp_path: Path,
) -> None:
    editor = Editor(SYSTEM_CLOCK, "/a.py")
    editor.answers("FORGET_EVERYTHING", forgotten=True)
    async with running(tmp_path) as daemon:
        await editor.comes(Wire(daemon))
        await editor.goes()
        assert await asyncio.to_thread(_erases_everything, daemon) == [
            "VS Code was not open.", "It forgets as soon as it is."
        ]
    for start in ("the next one", "the one after that"):
        async with running(tmp_path) as daemon:
            await editor.comes(Wire(daemon))
            window = await Window().comes(Wire(daemon))
            window.say("GOAL_SET", title=start)
            await until(lambda start=start: editor.days[-1].title == start)
            assert len(editor.told("FORGET_EVERYTHING")) == 1, start
            await window.goes()
            await editor.goes()


def _erases_everything(daemon: CortexDaemon) -> list[str]:
    asked = urllib.request.Request(
        f"http://127.0.0.1:{daemon.config.api.port}/storage/delete",
        method="POST",
        data=json.dumps({"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"}).encode(),
        headers={
            "X-Cortex-Auth-Token": load_or_create_token(), "Content-Type": "application/json",
        },
    )  # fmt: skip
    with urllib.request.urlopen(asked, timeout=10) as answer:
        said: list[str] = json.load(answer)["may_stay"]
    return said
