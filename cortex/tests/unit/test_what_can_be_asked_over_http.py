"""What can be asked over HTTP, and what is answered. Everybody who answers is real."""

from __future__ import annotations

import errno
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import websockets

from cortex.application.clock import SYSTEM_CLOCK, FakeClock
from cortex.libs.auth import local_token
from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.ws_message import WSMessage
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner
from cortex.services.llm_engine.facts import Outbound
from cortex.storage.database import StorageCapacityError, StorageError
from cortex.tests.support.daemon import running
from cortex.tests.support.http import asking
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Browser, Editor, Tab, until

MINUTE = 60.0
ERASE = {"confirmation": "DELETE CORTEX DATA"}


@pytest.fixture
async def mac(tmp_path: Path) -> AsyncIterator[Mac]:
    mac = Mac(tmp_path)
    await mac.begins()
    yield mac
    await mac.ends()


@pytest.fixture
async def http(mac: Mac) -> AsyncIterator[httpx.AsyncClient]:
    async with asking(mac.daemon) as client:
        yield client


# -- whether Cortex is well --------------------------------------------------


async def test_whether_cortex_is_there_is_answered_without_the_key_and_from_memory(
    mac: Mac, http: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever starts it asks this again and again, and any page on this Mac could."""

    looked = (await http.get("/storage/status")).json()["storage"]

    async def nobody(*_: object, **__: object) -> None:
        raise AssertionError("somebody without the key has made Cortex look at the disk")

    monkeypatch.setattr(mac.daemon.home.database, "_submit_raw", nobody)
    mac.played.wait(90)
    async with asking(mac.daemon, key="") as stranger:
        health = (await stranger.get("/health")).json()
    assert health["storage"] == looked
    assert (health["ready"], health["ws_listening"]) == (False, False), "it has not been started"
    assert health["status"] == "unhealthy"
    assert health["store_degraded"] is False


async def test_a_database_in_trouble_is_said(mac: Mac, monkeypatch: pytest.MonkeyPatch) -> None:
    async with asking(mac.daemon, is_ready=lambda: True) as http:
        assert (await http.get("/health")).json()["status"] == "healthy"
        monkeypatch.setattr(mac.daemon.home.database, "_last_error", "disk I/O error")
        health = (await http.get("/health")).json()
    assert (health["status"], health["store_degraded"]) == ("unhealthy", True)


async def test_an_answer_says_when_it_was_given_by_the_clock_of_the_daemon(
    mac: Mac, http: httpx.AsyncClient
) -> None:
    mac.played.wait(90)
    said = (await http.get("/health")).json()
    assert said["uptime_seconds"] == 90
    assert said["observed_at_unix_ms"] == mac.clock.unix_ms()
    assert said["observed_at_mono_ns"] == mac.clock.monotonic_ns()
    assert said["boot_id"] == str(mac.clock.boot_id)


# -- quitting, and the window ------------------------------------------------


async def test_cortex_quits_once_the_answer_has_gone_out(mac: Mac) -> None:
    asked: list[bool] = []
    async with asking(mac.daemon, quit=lambda: asked.append(True)) as http:
        answer = await http.post("/shutdown")
    assert (answer.status_code, answer.json()["status"], asked) == (200, "shutting_down", [True])


async def test_the_window_is_brought_to_the_front_if_there_is_one(
    mac: Mac, http: httpx.AsyncClient
) -> None:
    raised = (await http.post("/dashboard/raise", json={"target": "settings"})).json()
    assert (raised["raised"], raised["target"]) == (True, "settings")
    assert await mac.window.hears("RAISE_DASHBOARD") == {"target": "settings"}
    await mac.window.goes()
    assert (await http.post("/dashboard/raise")).json()["raised"] is False


async def test_another_key_sends_away_whoever_has_shown_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody else may have seen it. The window needs none, because it is in this process."""

    monkeypatch.setattr(local_token, "auth_token_path", lambda: tmp_path / "auth.token")
    async with running(tmp_path) as daemon:
        old = local_token.load_token_or_none()
        address = f"ws://127.0.0.1:{daemon.config.api.ws_port}"
        said: list[str] = []
        await daemon.join("desktop_1", lambda about, *_: said.append(about))
        async with websockets.connect(address) as editor, asking(daemon, key=old or "") as http:
            await editor.send(_shows(old))
            assert json.loads(await editor.recv())["type"] == "AUTH_OK"
            assert (await http.post("/key/another")).json()["sent_away"] == 1
            with pytest.raises(websockets.ConnectionClosed):
                while True:
                    await editor.recv()
            assert editor.close_code == 1011, "that is how it knows that it needs another one"
            assert (await http.post("/key/another")).status_code == 401
        assert daemon.server.connected("desktop")
        async with websockets.connect(address) as editor:
            await editor.send(_shows(local_token.load_token_or_none()))
            assert json.loads(await editor.recv())["type"] == "AUTH_OK"


def _shows(key: str | None) -> str:
    message = WSMessage.from_clock(clock=SYSTEM_CLOCK, type="AUTH", payload={"auth_token": key})
    return message.to_json()


async def test_if_there_is_no_other_key_the_old_one_still_holds(
    mac: Mac, http: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full() -> str:
        raise OSError(errno.ENOSPC, "no room")

    monkeypatch.setattr("cortex.services.api_gateway.routes.rotate_token", full)
    refused = await http.post("/key/another")
    assert (refused.status_code, refused.json()["detail"]) == (503, "It could not be written down.")
    assert (await http.post("/dashboard/raise")).status_code == 200


# -- what is stored ----------------------------------------------------------


async def test_what_is_stored_and_for_how_long(mac: Mac, http: httpx.AsyncClient) -> None:
    told = (await http.get("/storage/status")).json()
    assert told["storage"]["healthy"] is True
    assert told["retention_days"]["sessions"] == mac.daemon.config.storage.session_retention_days


async def test_a_copy_of_everything_has_what_was_just_done(
    tmp_path: Path, mac: Mac, http: httpx.AsyncClient
) -> None:
    """Also what would have been written down in a few minutes only."""

    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.comes(browser)
    mac.window.say("GOAL_SET", title="A thesis on owls")
    await until(lambda: mac.parts.goals.title)
    await mac.passes(6 * MINUTE)
    browser.say("ACTIVITY_SYNC", activities=[_page()])
    await until(lambda: mac.window.day.pick_up)
    mac.window.say("PICK_UP_ACT", ids=[mac.window.day.pick_up[0].id], request_id="press")
    done = await mac.window.sees("done")

    told = (await http.post("/storage/copy")).json()
    path = tmp_path / "exports" / told["filename"]
    assert told["bytes_written"] == path.stat().st_size
    kept = json.loads(path.read_text("utf-8"))
    [session] = [file for name, file in kept["files"].items() if name.startswith("sessions/")]
    assert session["goal_title"] == "A thesis on owls"
    tables = {name: table["rows"] for name, table in kept["database"].items()}
    assert [row["intervention_id"] for row in tables["intervention_transactions"]] == [done.id]
    names = {row["key"]: row["value_json"] for row in tables["key_values"]}
    assert names["goals"]["current"]["title"] == "A thesis on owls"
    [day] = [names[name] for name in names if name.startswith("day:")]
    assert day["stays"][-1][1] - day["stays"][-1][0] >= 5 * MINUTE * 1000


@pytest.mark.parametrize(
    ("trouble", "why"),
    [
        (OSError(errno.ENOSPC, "full"), "There is no room for it on this Mac."),
        (StorageCapacityError("full"), "There is no room for it on this Mac."),
        (PermissionError(errno.EACCES, "no"), "It could not be made."),
        (StorageError("nobody can read it"), "It could not be made."),
    ],
)
async def test_if_there_can_be_no_copy_it_is_said_why(
    mac: Mac, http: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, trouble: Exception, why: str
) -> None:
    async def fail() -> Path:
        raise trouble

    monkeypatch.setattr(mac.daemon.home.copy, "make", fail)
    answer = await http.post("/storage/copy")
    assert (answer.status_code, answer.json()["detail"]) == (503, why)


async def test_nothing_is_erased_by_accident(mac: Mac, http: httpx.AsyncClient) -> None:
    for body in (
        {"scopes": ["sessions"]}, {"scopes": [], **ERASE}, {"scopes": ["all", "consent"], **ERASE},
        {"scopes": ["sessions"], "confirmation": "delete"},
    ):  # fmt: skip
        assert (await http.post("/storage/delete", json=body)).status_code == 422, body


async def test_the_programs_are_asked_to_erase_what_they_keep_only_with_everything(
    mac: Mac, http: httpx.AsyncClient
) -> None:
    editor = Editor(mac.clock, "/a.py")
    await mac.comes(editor)
    editor.answers("FORGET_EVERYTHING")
    one = await http.post("/storage/delete", json={"scopes": ["sessions"], **ERASE})
    assert (one.status_code, one.json()["may_stay"]) == (200, [])
    assert editor.told("FORGET_EVERYTHING") == []
    everything = await http.post("/storage/delete", json={"scopes": ["all"], **ERASE})
    assert everything.json()["may_stay"] == [
        "VS Code has not said that it has erased everything. Cortex asks it again."
    ]
    assert everything.json()["vacuumed"] is True


async def test_what_could_not_be_erased_is_said_in_a_sentence(
    mac: Mac, http: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("one", "two"):
        (tmp_path / "sessions").mkdir(exist_ok=True)
        (tmp_path / "sessions" / f"session_{name}.json").write_text("{}")
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path.name.startswith("session_"):
            raise PermissionError(path)
        unlink(path, missing_ok)

    async def fail(_: object) -> None:
        raise StorageError("the disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse)
        patch.setattr(mac.daemon.home.database, "maintenance", fail)
        told = (await http.post("/storage/delete", json={"scopes": ["all"], **ERASE})).json()
    assert told["may_stay"] == [
        "Two files could not be removed.", "Cortex tries again at its next start.",
        "Traces of it may still be in Cortex’s own file, which could not be written anew.",
    ]
    told = (await http.post("/storage/delete", json={"scopes": ["all"], **ERASE})).json()
    assert (told["may_stay"], list((tmp_path / "sessions").iterdir())) == ([], [])


async def test_consent_withdrawn_a_moment_before_it_is_erased_is_not_forgotten(
    mac: Mac, http: httpx.AsyncClient
) -> None:
    """Whoever withdraws it wants the page closed again, also if they erase that right away."""

    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.comes(browser)
    browser.say("ACTIVITY_SYNC", activities=[_page()])
    await until(lambda: mac.window.day.pick_up)
    mac.window.say("PICK_UP_ACT", ids=[mac.window.day.pick_up[0].id], request_id="press")
    opened = await mac.window.sees("done")
    assert len(browser.tabs) == 2
    await mac.daemon.desk.consent.withdraw("open_url")
    erased = await http.post("/storage/delete", json={"scopes": ["consent"], **ERASE})
    assert erased.status_code == 200
    known = await mac.daemon.desk.coordinator.get_transaction(opened.id)
    assert known is not None and known.state == "restoring", "also if Cortex ends right now"
    await mac.waits(1)
    await until(lambda: len(browser.tabs) == 1)


async def test_nothing_is_erased_while_something_is_just_being_done(
    mac: Mac, http: httpx.AsyncClient
) -> None:
    browser = Browser(mac.clock, Tab(1, "One", "https://a.org/one"))
    await mac.comes(browser)
    browser.say("ACTIVITY_SYNC", activities=[_page()])
    await until(lambda: mac.window.day.pick_up)
    browser.hang()
    mac.window.say("PICK_UP_ACT", ids=[mac.window.day.pick_up[0].id], request_id="press")
    await mac.window.sees("working")
    refused = await http.post("/storage/delete", json={"scopes": ["all"], **ERASE})
    assert refused.status_code == 409
    browser.go_on()
    await mac.window.sees("done")
    assert (await http.post("/storage/delete", json={"scopes": ["all"], **ERASE})).status_code == 200


# -- a request that is wrong -------------------------------------------------


@pytest.mark.parametrize("wrong", [float("nan"), float("-inf"), "a private sentence"])
async def test_what_is_wrong_is_said_and_never_what_was_sent(
    http: httpx.AsyncClient, wrong: object
) -> None:
    answer = await http.post(
        "/storage/delete", content=json.dumps({"scopes": wrong, **ERASE}),
        headers={"Content-Type": "application/json"},
    )  # fmt: skip
    assert answer.status_code == 422
    mistakes = answer.json()["detail"]
    assert any(mistake["loc"] == ["body", "scopes"] for mistake in mistakes)
    assert all(set(mistake) == {"type", "loc", "msg"} for mistake in mistakes)
    assert "private" not in answer.text and "NaN" not in answer.text


# -- asking Claude -----------------------------------------------------------

SELECTED = {"noticed": True, "editor_metadata": True, "editor_content": True}
CONFIRMED = "SEND PREVIEWED CONTEXT ONCE"
PREVIEW, CONFIRM = "/privacy/context/preview/current", "/privacy/context/confirm"
THROWN_AWAY = "/privacy/context/preview"


class Transport:
    """Would send it, or fails."""

    model = "test-model"
    state = "ready"

    def __init__(self) -> None:
        self.sent: list[Outbound] = []
        self.fails: Exception | None = None
        self.closed = False

    async def write_plan(self, outbound: Outbound, *, within: float) -> InterventionPlan:
        self.sent.append(outbound)
        if self.fails is not None:
            raise self.fails
        return InterventionPlan.model_validate(
            {
                "level": "overlay_only", "headline": "From Claude",
                "situation_summary": "It works.", "primary_focus": "auth.py",
                "micro_steps": ["auth.py"], "ui_plan": {},
            }
        )  # fmt: skip

    def reload_credentials(self) -> bool:
        return True

    def break_off(self) -> None:
        """Whatever went was read before, so it goes on."""

    async def close(self) -> None:
        self.closed = True


class Asked:
    """Somebody at a Mac with a file in front of them, who has switched Claude on."""

    def __init__(self, mac: Mac, http: httpx.AsyncClient, transport: Transport) -> None:
        self.mac = mac
        self.http = http
        self.transport = transport

    async def previews(self, **selection: bool) -> httpx.Response:
        return await self.http.post(PREVIEW, json={"selection": selection or SELECTED})

    async def confirms(self, name: str) -> httpx.Response:
        body = {"preview_id": name, "confirmation_phrase": CONFIRMED}
        return await self.http.post(CONFIRM, json=body)


@pytest.fixture
async def asked(tmp_path: Path) -> AsyncIterator[Asked]:
    transport = Transport()
    config = LLMConfig(
        provider="direct",
        privacy=LLMPrivacyConfig(
            planner_mode="external_redacted", external_context_enabled=True,
            consent_revision="context-disclosure-v1",
        ),
    )  # fmt: skip
    clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
    planner = PrivacyAwarePlanner(config, transport, clock=clock)  # type: ignore[arg-type]
    mac = Mac(tmp_path, clock=clock, claude=planner)
    editor = Editor(mac.clock, "/Users/alice/private/auth.py")
    await mac.begins(editor)
    await mac.switches_claude_on()
    async with asking(mac.daemon) as http:
        yield Asked(mac, http, transport)
    await mac.ends()


async def test_nobody_can_ask_claude_who_has_not_switched_it_on(http: httpx.AsyncClient) -> None:
    answer = (await http.post(PREVIEW, json={})).json()
    assert (answer["phase"], answer["text"], answer["words"]) == (
        "nothing", "Claude is switched off.", "",
    )  # fmt: skip
    confirm = {"preview_id": "ctx_" + "x" * 40, "confirmation_phrase": CONFIRMED}
    answer = (await http.post(CONFIRM, json=confirm)).json()
    assert (answer["phase"], answer["title"]) == ("failed", "It did not go.")


async def test_it_is_shown_confirmed_and_sent_once(asked: Asked) -> None:
    shown = await asked.previews()
    assert shown.status_code == 200
    view = shown.json()
    assert (view["phase"], view["send"]) == ("shown", "Send it once")
    assert "auth.py" in view["words"] and "alice" not in shown.text
    assert asked.transport.sent == []
    name = view["id"]
    assert (await asked.http.post(CONFIRM, json={"preview_id": name})).status_code == 422
    answer = (await asked.confirms(name)).json()
    assert (answer["phase"], answer["reply"]["headline"]) == ("answered", "From Claude")
    assert (await asked.confirms(name)).json()["phase"] == "failed"
    assert [sent.words for sent in asked.transport.sent] == [view["words"]]


async def test_what_was_noticed_goes_along_if_it_was_selected(asked: Asked) -> None:
    mac, [editor] = asked.mac, [s for s in asked.mac._there if isinstance(s, Editor)]
    await mac.passes(MINUTE)
    editor.finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
    await mac.passes(9 * MINUTE)
    assert mac.window.card.title == "The same error for eight minutes."
    for selection, told in ({"noticed": True}, True), ({"editor_metadata": True}, False):
        shown = await asked.previews(**selection)
        assert ("The same error for eight minutes." in shown.json()["words"]) is told


async def test_an_example_can_be_read_and_never_sent(asked: Asked) -> None:
    body = {"selection": {"noticed": True}, "example": True}
    view = (await asked.http.post(PREVIEW, json=body)).json()
    assert (view["example"], view["send"]) == (True, "Go ahead")
    assert (await asked.confirms(view["id"])).json()["phase"] == "failed"
    assert asked.transport.sent == []


async def test_while_cortex_is_paused_nothing_is_prepared(asked: Asked) -> None:
    await asked.mac.pauses()
    view = (await asked.previews()).json()
    assert (view["phase"], view["words"]) == ("nothing", "")
    assert view["text"] == "Cortex is paused, so it does not know what is in front of you."


async def test_what_was_shown_can_be_thrown_away(asked: Asked) -> None:
    name = (await asked.previews()).json()["id"]
    thrown_away = await asked.http.delete(f"{THROWN_AWAY}/{name}")
    assert thrown_away.json()["phase"] == "gone"
    assert (await asked.confirms(name)).json()["phase"] == "failed"
    assert asked.transport.sent == []
    assert (await asked.http.delete(f"{THROWN_AWAY}/anything-else-that-is-long-enough")).status_code == 422


async def test_what_was_shown_before_everything_was_erased_is_never_sent(asked: Asked) -> None:
    """It holds what somebody had in front of them then."""

    name = (await asked.previews()).json()["id"]
    erased = await asked.http.post("/storage/delete", json={"scopes": ["all"], **ERASE})
    assert erased.status_code == 200
    view = (await asked.confirms(name)).json()
    assert (view["phase"], view["title"]) == ("failed", "It did not go.")
    assert asked.transport.sent == []


@pytest.mark.parametrize(
    ("error", "title", "text"),
    [
        (
            PlannerError("budget_reached", "today's limit is reached"), "It did not go.",
            "There is no room for it below your limit for 24 hours.",
        ),
        (
            PlannerError("out_of_time", went=True), "It went, and nothing came of it.",
            "It took longer than Cortex waits.",
        ),
        (
            RuntimeError("a private address"), "Cortex can’t tell if it went.",
            "Something went wrong in Cortex itself.",
        ),
    ],
)
async def test_a_failure_says_why_and_whether_it_went_and_no_more(
    asked: Asked, error: Exception, title: str, text: str
) -> None:
    asked.transport.fails = error
    answer = await asked.confirms((await asked.previews()).json()["id"])
    view = answer.json()
    assert (answer.status_code, view["phase"], view["title"]) == (200, "failed", title)
    assert view["text"].startswith(text) and "a private address" not in answer.text


async def test_at_the_end_nothing_is_on_its_way_to_claude_any_more(asked: Asked) -> None:
    """Whoever sends it breaks it off, and writes down what it can have cost."""

    await asked.mac.parts.write_down()
    assert asked.transport.closed


def _page() -> dict[str, Any]:
    return {
        "content_id": "two", "platform": "docs", "content_type": "documentation", "title": "Two",
        "url": "https://a.org/two", "position_description": "40% read", "duration_spent_s": 300,
        "last_visited": 1_900_000_000_000, "completion_pct": 40,
    }  # fmt: skip
