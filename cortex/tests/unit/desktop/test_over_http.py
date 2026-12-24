"""What the app asks of Cortex over HTTP, with somebody at the other end."""

from __future__ import annotations

import errno
import json
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, get_args

import pytest

from cortex.apps.desktop_shell.app import over_http
from cortex.apps.desktop_shell.app.over_http import Refused
from cortex.apps.desktop_shell.views.claude.what_goes import Choice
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
from cortex.libs.schemas.privacy import (
    CONTEXT_SEND_CONFIRMATION,
    ContextPreviewConfirmationRequest,
    CurrentContextPreviewRequest,
)
from cortex.scripts.desktop_scenes.claude import of_their_own
from cortex.services.api_gateway import link_routes
from cortex.tests.support.daemon import a_free_port

MOMENT = {"observed_at_unix_ms": 1, "observed_at_mono_ns": 1, "boot_id": "0" * 32}
DOOR, CODE = "a door key for this test", "K7QM-2XPD-9RTW-4HNB"


class Cortex:
    """Answers what a test wants, and remembers what it was asked."""

    def __init__(self, folder: Path) -> None:
        self.answers: tuple[int, Any] = (200, {})
        self.asked: list[tuple[str, str, Any]] = []
        self.keys: list[str | None] = []
        cortex = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self) -> None:
                said = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                cortex.asked.append((self.command, self.path, json.loads(said) if said else None))
                cortex.keys.append(self.headers.get("X-Cortex-Auth-Token"))
                code, body = cortex.answers
                self.send_response(code)
                self.end_headers()
                self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

            do_POST = do_DELETE = answer

            def log_message(self, *_: object) -> None: ...

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.config = CortexConfig(
            storage=StorageConfig(path=str(folder)), api=APIConfig(port=self.server.server_port)
        )
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def cortex(tmp_path: Path) -> Iterator[Cortex]:
    there = Cortex(tmp_path / "data")
    yield there
    there.server.shutdown()
    there.server.server_close()


def test_every_question_shows_the_key_and_goes_there_directly(
    cortex: Cortex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A proxy would see the key, and what somebody was about to send to Claude."""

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


def test_a_request_to_claude_is_prepared_sent_and_dropped(cortex: Cortex) -> None:
    """Each answer is a document like those that come by themselves."""

    view = of_their_own("shown")
    cortex.answers = 200, view.model_dump(mode="json")
    letter = {**Choice(frozenset({"noticed"}), "a note").letter(), "about": "int_1", "example": False}
    assert over_http.prepare_request(cortex.config, letter) == view
    assert over_http.send_request(cortex.config, view.id) == view
    over_http.drop_request(cortex.config, "ctx_/../1")
    phrase = {"preview_id": view.id, "confirmation_phrase": CONTEXT_SEND_CONFIRMATION}
    assert cortex.asked == [
        ("POST", "/privacy/context/preview/current", letter),
        ("POST", "/privacy/context/confirm", phrase),
        ("DELETE", "/privacy/context/preview/ctx_%2F..%2F1", None),
    ]
    CurrentContextPreviewRequest.model_validate(letter)
    ContextPreviewConfirmationRequest.model_validate(phrase)


@pytest.mark.parametrize(("code", "body", "why", "begun"), [
    (503, {"detail": "There is no room for it on this Mac."}, "There is no room for it on this Mac.", True),
    (409, {"detail": "Something is being changed."}, "Something is being changed.", False),
    (500, b"<html>", "Its log says what happened.", True),
    (422, {"detail": [{"loc": ["body"]}]}, "Its log says what happened.", False),
    (429, {"error": "rate_limited"}, "That was too often. Try again in a minute.", False),
])
def test_why_not_is_what_cortex_says(
    cortex: Cortex, code: int, body: Any, why: str, begun: bool
) -> None:
    """And whether it may have done some of it: not if it has turned the question away."""

    cortex.answers = code, body
    with pytest.raises(Refused) as refused:
        over_http.make_another_key(cortex.config)
    assert (str(refused.value), refused.value.begun) == (why, begun)


def test_nobody_there_and_nonsense_are_two_things(cortex: Cortex) -> None:
    cortex.answers = 200, b"not json"
    with pytest.raises(Refused, match="Cortex didn’t answer") as nonsense:
        over_http.make_another_key(cortex.config)
    nobody = CortexConfig(api=APIConfig(port=a_free_port()))
    with pytest.raises(Refused, match="Cortex isn’t running on this Mac") as refused:
        over_http.make_another_key(nobody)
    assert (nonsense.value.begun, refused.value.begun) == (True, False)


@pytest.mark.usefixtures("meant")
def test_the_person_reads_a_sentence_and_the_log_keeps_its_promise(
    caplog: pytest.LogCaptureFixture
) -> None:
    assert over_http.why(Refused("something is being changed")) == "Something is being changed."
    assert not caplog.records
    assert over_http.why(ValueError("list index")) == "Something went wrong here. Its log says what happened."
    assert "ValueError: list index" in caplog.text
