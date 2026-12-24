"""What can be asked over HTTP, and what is answered. Everybody who answers is real."""

from __future__ import annotations

import asyncio
import errno
import json
from collections.abc import AsyncIterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import websockets

from cortex.libs.auth import calling, local_token
from cortex.storage.database import SQLiteDatabase, StorageCapacityError, StorageError
from cortex.tests.support.daemon import running
from cortex.tests.support.greeting import greets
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
        # A row that somebody writes just now would put it right again.
        monkeypatch.setattr(SQLiteDatabase, "last_error", property(lambda _: "disk I/O error"))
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


async def test_cortex_proves_that_it_knows_the_key_before_anybody_shows_it(tmp_path: Path) -> None:
    async with running(tmp_path) as daemon:
        there, key = ("127.0.0.1", daemon.config.api.port), local_token.load_or_create_token()
        await asyncio.sleep(0.05)
        code, said = await asyncio.to_thread(
            calling.ask, *there, "POST", "/dashboard/raise", key=key, within=5
        )
        assert (code, json.loads(said)["raised"]) == (200, False)
        assert await asyncio.to_thread(calling.is_cortex, *there, key, within=5)
        assert not await asyncio.to_thread(calling.is_cortex, *there, "0" * 64, within=5)


async def test_another_key_sends_away_whoever_has_come_in_with_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody else may have seen it. The window needs none, because it is in this process."""

    monkeypatch.setattr(local_token, "auth_token_path", lambda: tmp_path / "key")
    async with running(tmp_path) as daemon:
        old = local_token.load_token_or_none()
        address = f"ws://127.0.0.1:{daemon.config.api.ws_port}"
        said: list[str] = []
        await daemon.join("desktop_1", lambda about, *_: said.append(about))
        async with websockets.connect(address) as editor, asking(daemon, key=old or "") as http:
            await greets(editor, old)
            assert (await http.post("/key/another")).json()["sent_away"] == 1
            with pytest.raises(websockets.ConnectionClosed):
                while True:
                    await editor.recv()
            assert editor.close_code == 1011, "that is how it knows that it needs another one"
            assert (await http.post("/key/another")).status_code == 401
        assert daemon.server.connected("desktop")
        assert local_token.load_token_or_none() != old
        async with websockets.connect(address) as editor:
            await greets(editor, local_token.load_token_or_none())


async def test_if_there_is_no_other_key_the_old_one_still_holds(
    mac: Mac, http: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full() -> str:
        raise OSError(errno.ENOSPC, "no room")

    monkeypatch.setattr("cortex.services.api_gateway.routes.rotate_token", full)
    refused = await http.post("/key/another")
    assert (refused.status_code, refused.json()["detail"]) == (503, "It could not be saved.")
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


async def test_one_day_is_erased_by_its_date(mac: Mac, http: httpx.AsyncClient) -> None:
    editor = Editor(mac.clock, "/a.py")
    await mac.comes(editor)
    await mac.passes(5 * MINUTE)
    day = mac.window.day.day
    assert mac.window.day.table.strokes
    for body in ({"day": day}, {"day": "yesterday", **ERASE}, {"day": day, "scopes": ["all"], **ERASE}, ERASE):
        assert (await http.post("/storage/delete/day", json=body)).status_code == 422, body
    editor.answers("FORGET_DAYS")
    erased = await http.post("/storage/delete/day", json={"day": day, **ERASE})
    assert (erased.status_code, erased.json()["may_stay"]) == (200, [
        "VS Code has not said that it has erased that day. Cortex asks it again."
    ])  # fmt: skip
    [asked] = editor.told("FORGET_DAYS")
    [[first, until]] = asked["between"]
    assert first < until == mac.clock.unix_ms() + 1
    assert not (await mac.parts.day.all())


@pytest.mark.parametrize(
    ("step", "why"),
    [
        (1, "Nothing was erased, because nothing can be written down now."),
        (2, "Some of it is still there. Cortex tries again at its next start."),
    ],
)
async def test_a_day_that_could_not_be_erased_is_not_said_to_be_gone(
    mac: Mac, http: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, step: int, why: str
) -> None:
    """The disk takes nothing any more, from the first write on or from the second."""

    await mac.passes(5 * MINUTE)
    await mac.parts.day.keep(now=True)
    database, left = mac.daemon.home.database, step
    writes = database.transaction

    async def transaction(*what: Any, **how: Any) -> Any:
        nonlocal left
        left -= 1
        if left <= 0:
            raise StorageError("the disk is gone")
        return await writes(*what, **how)

    asked = {"day": mac.window.day.day, **ERASE}
    with monkeypatch.context() as patch:
        patch.setattr(database, "transaction", transaction)
        refused = await http.post("/storage/delete/day", json=asked)
    assert (refused.status_code, refused.json()["detail"]) == (503, why)
    if step == 1:
        # And it does not go some other time, after they have read that nothing was erased.
        before = (date.fromisoformat(asked["day"]) - timedelta(days=1)).isoformat()
        assert (await http.post("/storage/delete/day", json={**asked, "day": before})).status_code == 200
        await mac.parts.erasing.load()
        assert await mac.parts.day.all()
    assert (await http.post("/storage/delete/day", json=asked)).status_code == 200
    assert not (await mac.parts.day.all())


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
    day = {"day": mac.window.day.day, **ERASE}
    assert (await http.post("/storage/delete/day", json=day)).status_code == 409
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


def _page() -> dict[str, Any]:
    return {
        "content_id": "two", "platform": "docs", "content_type": "documentation", "title": "Two",
        "url": "https://a.org/two", "position_description": "40% read", "duration_spent_s": 300,
        "last_visited": 1_900_000_000_000, "completion_pct": 40,
    }  # fmt: skip
