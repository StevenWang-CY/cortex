"""What the app asks of Cortex over HTTP, with somebody at the other end."""

from __future__ import annotations

import errno
import json
import socket
import threading
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, get_args

import pytest

from cortex.apps.desktop_shell.app import over_http
from cortex.apps.desktop_shell.app.over_http import Refused
from cortex.apps.desktop_shell.views.settings.linking import (
    GiveKey,
    Help,
    HideCode,
    Leave,
    LetIn,
    MacsPress,
    Rename,
    Share,
    ShowCode,
    SpeakApart,
    StopWaiting,
    Unlink,
    UseCode,
)
from cortex.libs.auth import load_or_create_token
from cortex.libs.config.settings import APIConfig, CortexConfig, StorageConfig
from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.services.api_gateway import link_routes
from cortex.tests.support.daemon import a_free_port
from cortex.tests.support.greeting import KnowsTheKey

MOMENT = {"observed_at_unix_ms": 1, "observed_at_mono_ns": 1, "boot_id": "0" * 32}
DOOR, CODE = "a door key for this test", "K7QM-2XPD-9RTW-4HNB"


class Cortex:
    """Answers what a test wants, and remembers what it was asked."""

    def __init__(self, folder: Path) -> None:
        self.answers: tuple[int, Any] = (200, {})
        self.asked: list[tuple[str, str, Any]] = []
        self.keys: list[str | None] = []
        self.ours = False
        """Whether macOS says that it belongs to this account."""
        cortex = self

        class Handler(KnowsTheKey):
            def answer(self) -> None:
                said = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                cortex.asked.append((self.command, self.path, json.loads(said) if said else None))
                cortex.keys.append(self.headers.get("X-Cortex-Auth-Token"))
                code, body = cortex.answers
                self.says(code, body if isinstance(body, bytes) else json.dumps(body).encode())

            do_POST = answer

        self.handler = Handler
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.config = CortexConfig(
            storage=StorageConfig(path=str(folder)), api=APIConfig(port=self.server.server_port)
        )
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def cortex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Cortex]:
    """It has run here before, so there is a key."""

    load_or_create_token()
    there = Cortex(tmp_path / "data")
    monkeypatch.setattr(DaemonProcess, "is_ours", lambda self, port: there.ours)
    yield there
    there.server.shutdown()
    there.server.server_close()


def test_every_question_shows_the_key_and_goes_there_directly(
    cortex: Cortex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A proxy would see the key."""

    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "")
    key = load_or_create_token()
    cortex.answers = 200, {"raised": True}
    assert over_http.show_the_window(cortex.config) == ""
    assert cortex.asked == [("POST", "/dashboard/raise", None)]
    assert cortex.keys == [key]


@pytest.mark.parametrize(("answers", "why_not"), [
    ((200, {"raised": True}), ""), ((200, {"raised": False}), "no window"), ((401, {}), "other account"),
    ((403, {"detail": "no"}), "other account"), ((503, {}), "no answer"), ((200, b"nonsense"), "no answer"),
])  # fmt: skip
def test_whoever_runs_already_shows_its_window_or_there_is_a_reason(
    cortex: Cortex, answers: tuple[int, Any], why_not: str
) -> None:
    cortex.answers = answers
    assert over_http.show_the_window(cortex.config) == why_not


def test_a_cortex_of_another_account_sees_neither_the_key_nor_what_is_asked(
    cortex: Cortex,
) -> None:
    """It has the ports, so the one in this program has not begun. It may also be no Cortex at all."""

    cortex.handler.key = "of another account"
    assert over_http.show_the_window(cortex.config) == "other account"
    with pytest.raises(Refused) as refused:
        over_http.press_about_macs(cortex.config, GiveKey(DOOR))
    assert over_http.why(refused.value) == "Cortex isn’t running on this Mac."
    assert (cortex.asked, cortex.keys) == ([], [])


@pytest.mark.parametrize("key", ["of an earlier version", None])
def test_an_earlier_version_that_still_runs_does_not_belong_to_another_account(
    cortex: Cortex, monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    """Somebody has opened the new one before the old one was gone. It has another key, and the new
    one may never have had any."""

    cortex.ours = True
    if key is None:
        monkeypatch.setattr(over_http, "load_token_or_none", lambda: None)
    else:
        cortex.handler.key = key
    assert over_http.show_the_window(cortex.config) == "no answer"
    assert (cortex.asked, cortex.keys) == ([], [])


@pytest.mark.parametrize("key", ["of today", None])
@pytest.mark.parametrize(("refuses", "why_not"), [(401, "older"), (404, "older"), (503, "no answer")])
def test_one_that_knows_nothing_of_proofs_is_an_older_one(
    cortex: Cortex, monkeypatch: pytest.MonkeyPatch, key: str | None, refuses: int, why_not: str
) -> None:
    """0.4 did not know what it was asked, and 0.5 and 0.6 wanted their key first. A Cortex of today
    that has lost its key says that it has none."""

    cortex.ours = True
    monkeypatch.setattr(cortex.handler, "do_GET", lambda self: self.says(refuses))
    monkeypatch.setattr(over_http, "load_token_or_none", lambda: key)
    assert over_http.show_the_window(cortex.config) == why_not
    assert (cortex.asked, cortex.keys) == ([], []), "and it does not get to see the key"


def test_what_another_account_runs_is_not_looked_at_any_closer(
    cortex: Cortex, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cortex.handler, "do_GET", lambda self: self.says(401))
    assert over_http.show_the_window(cortex.config) == "other account"


def test_whoever_has_the_ports_is_ended_by_what_it_is(cortex: Cortex, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[object] = []
    monkeypatch.setattr(DaemonProcess, "end_who_has", lambda self, ports, note: asked.append(ports))
    over_http.end_the_other(cortex.config)
    assert asked == [(cortex.config.api.port, cortex.config.api.ws_port)]


def test_nothing_is_asked_while_there_is_no_key(
    cortex: Cortex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cortex leaves one when it begins. So whoever is there is somebody else."""

    monkeypatch.setattr(over_http, "load_token_or_none", lambda: None)
    assert over_http.show_the_window(cortex.config) == "other account"
    assert cortex.asked == []


def test_one_that_hangs_is_not_waited_for(cortex: Cortex, monkeypatch: pytest.MonkeyPatch) -> None:
    """Somebody looks at the window meanwhile."""

    assert over_http._AT_ONCE <= 3
    monkeypatch.setattr(over_http, "_AT_ONCE", 0.1)
    with socket.create_server(("127.0.0.1", 0)) as hangs:
        cortex.config.api.port = hangs.getsockname()[1]
        assert over_http.show_the_window(cortex.config) == "no answer"


def test_a_copy_ends_up_where_the_person_wants_it(cortex: Cortex, tmp_path: Path) -> None:
    exports = tmp_path / "data" / "exports"
    exports.mkdir(parents=True)
    (exports / "copy.json").write_text('{"all": "of it"}')
    cortex.answers = 200, {**MOMENT, "filename": "copy.json", "bytes_written": 16}
    over_http.save_copy(cortex.config, str(tmp_path / "Mine.json"))
    assert (tmp_path / "Mine.json").read_text() == '{"all": "of it"}'
    assert list(exports.iterdir()) == [], "nothing of it is left lying about"


def test_a_copy_that_does_not_fit_is_no_copy(
    cortex: Cortex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exports = tmp_path / "data" / "exports"
    exports.mkdir(parents=True)
    (exports / "copy.json").write_text("{}")
    cortex.answers = 200, {**MOMENT, "filename": "copy.json", "bytes_written": 2}

    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "no room")

    monkeypatch.setattr("cortex.apps.desktop_shell.views.days.export.put", full)
    with pytest.raises(Refused, match="There is no room left on the disk"):
        over_http.save_copy(cortex.config, str(tmp_path / "Mine.json"))
    assert list(exports.iterdir()) == []


def test_everything_is_erased_with_the_words_it_takes(cortex: Cortex) -> None:
    cortex.answers = 200, {**MOMENT, "deleted_counts": {}, "vacuumed": True, "may_stay": ["Edge was not open."]}
    for everywhere in (False, True):
        said = over_http.erase_everything(cortex.config, everywhere=everywhere)
        assert said == ("Edge was not open.",)
    words = {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"}
    assert cortex.asked == [
        ("POST", "/storage/delete", {**words, "everywhere": everywhere}) for everywhere in (False, True)
    ]


def test_a_day_is_erased_by_its_date(cortex: Cortex) -> None:
    cortex.answers = 200, {**MOMENT, "deleted_counts": {}, "vacuumed": True, "may_stay": ["Edge was not open."]}
    assert over_http.erase_a_day(cortex.config, "2026-12-21") == ("Edge was not open.",)
    asked = {"day": "2026-12-21", "confirmation": "DELETE CORTEX DATA"}
    assert cortex.asked == [("POST", "/storage/delete/day", asked)]


ABOUT_MACS: list[tuple[MacsPress, str, Any]] = [
    (ShowCode("relay.example.org", DOOR), "code", {"relay": "relay.example.org", "door_key": DOOR}),
    (ShowCode(), "code", {}), (HideCode(), "code/hide", None), (LetIn(True), "answer", {"yes": True}),
    (UseCode("relay.example.org", CODE), "join", {"relay": "relay.example.org", "code": CODE}),
    (StopWaiting(), "join/stop", None), (Rename("Studio"), "name", {"label": "Studio"}),
    (Unlink("0" * 32), "unlink", {"mac": "0" * 32}), (Leave(), "leave", None),
    (Share("workspace", True), "share", {"what": "workspace", "on": True}),
    (SpeakApart(False), "apart", {"on": False}), (GiveKey(DOOR), "door", {"door_key": DOOR}),
    (Help("retry"), "retry", None),
]


@pytest.mark.parametrize(("press", "where", "what"), ABOUT_MACS)
def test_a_press_about_the_macs_goes_where_cortex_expects_it(
    cortex: Cortex, press: MacsPress, where: str, what: Any
) -> None:
    cortex.answers = 200, {"ok": True}
    over_http.press_about_macs(cortex.config, press)
    assert cortex.asked == [("POST", f"/link/{where}", what)]
    [route] = [one for one in link_routes.router.routes if one.path == f"/link/{where}"]  # type: ignore[attr-defined]
    if what is not None:
        [body] = [part.field_info.annotation for part in route.dependant.body_params]  # type: ignore[attr-defined]
        body.model_validate(what)


def test_there_is_a_press_for_every_route_about_the_macs() -> None:
    asked = {f"/link/{where}" for _, where, _ in ABOUT_MACS}
    assert {one.path for one in link_routes.router.routes} == asked  # type: ignore[attr-defined]
    assert {type(press) for press, _, _ in ABOUT_MACS} == set(get_args(MacsPress))


def test_whoever_presses_too_often_is_told_so(cortex: Cortex) -> None:
    cortex.answers = 429, {"error": "rate_limited", "route": "/link/code", "retry_after_seconds": 12}
    with pytest.raises(Refused) as refused:
        over_http.press_about_macs(cortex.config, HideCode())
    assert over_http.why(refused.value) == "That was too often. Try again in a minute."


@pytest.mark.parametrize(("code", "body", "why"), [
    (503, {"detail": "There is no room for it on this Mac."}, "There is no room for it on this Mac."),
    (409, {"detail": "Something is being changed."}, "Something is being changed."),
    (500, b"<html>", "Its log says what happened."),
    (422, {"detail": [{"loc": ["body"]}]}, "Its log says what happened."),
    (429, {"error": "rate_limited"}, "That was too often. Try again in a minute."),
])
def test_why_not_is_what_cortex_says(cortex: Cortex, code: int, body: Any, why: str) -> None:
    cortex.answers = code, body
    with pytest.raises(Refused) as refused:
        over_http.make_another_key(cortex.config)
    assert str(refused.value) == why


def test_nobody_there_and_nonsense_are_two_things(cortex: Cortex) -> None:
    cortex.answers = 200, b"not json"
    with pytest.raises(Refused, match="Cortex didn’t answer"):
        over_http.make_another_key(cortex.config)
    nobody = CortexConfig(api=APIConfig(port=a_free_port()))
    with pytest.raises(Refused, match="Cortex isn’t running on this Mac"):
        over_http.make_another_key(nobody)


@pytest.mark.usefixtures("meant")
def test_the_person_reads_a_sentence_and_the_log_keeps_its_promise(
    caplog: pytest.LogCaptureFixture
) -> None:
    assert over_http.why(Refused("something is being changed")) == "Something is being changed."
    assert not caplog.records
    assert over_http.why(ValueError("list index")) == "Something went wrong here. Its log says what happened."
    assert "ValueError: list index" in caplog.text
