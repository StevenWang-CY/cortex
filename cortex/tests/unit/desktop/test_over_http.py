"""What the app asks of Cortex over HTTP, with somebody at the other end."""

from __future__ import annotations

import errno
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from cortex.apps.desktop_shell.app import over_http
from cortex.apps.desktop_shell.app.over_http import Refused
from cortex.libs.auth import load_or_create_token
from cortex.libs.config.settings import APIConfig, CortexConfig, StorageConfig
from cortex.tests.support.daemon import a_free_port

MOMENT = {"observed_at_unix_ms": 1, "observed_at_mono_ns": 1, "boot_id": "0" * 32}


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
    assert over_http.show_the_window(cortex.config)
    assert cortex.asked == [("POST", "/dashboard/raise", None)]
    assert cortex.keys == [key]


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
    assert over_http.erase_everything(cortex.config) == ("Edge was not open.",)
    assert cortex.asked == [
        ("POST", "/storage/delete", {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"})
    ]


def test_a_request_to_claude_is_prepared_sent_and_dropped(cortex: Cortex) -> None:
    cortex.answers = 200, {"preview_id": "ctx_1"}
    wished = {"selection": {"screen": True}, "extra_context": "a note", "more": "than that"}
    assert over_http.prepare_request(cortex.config, wished) == {"preview_id": "ctx_1"}
    over_http.send_request(cortex.config, "ctx_1", "SEND")
    over_http.drop_request(cortex.config, "ctx_/../1")
    assert cortex.asked == [
        ("POST", "/privacy/context/preview/current", {"selection": {"screen": True}, "extra_context": "a note"}),
        ("POST", "/privacy/context/confirm", {"preview_id": "ctx_1", "confirmation_phrase": "SEND"}),
        ("DELETE", "/privacy/context/preview/ctx_%2F..%2F1", None),
    ]


@pytest.mark.parametrize(("code", "body", "why", "went"), [
    (503, {"detail": "There is no room for it on this Mac."}, "There is no room for it on this Mac.", None),
    (409, {"detail": {"reason": "context_preview_expired", "went": False}}, "context_preview_expired", False),
    (503, {"detail": {"reason": "server_error", "went": True}}, "server_error", True),
    (500, b"<html>", "Its log says what happened.", None),
    (422, {"detail": [{"loc": ["body"]}]}, "Its log says what happened.", None),
])
def test_why_not_is_what_cortex_says(
    cortex: Cortex, code: int, body: Any, why: str, went: bool | None
) -> None:
    cortex.answers = code, body
    with pytest.raises(Refused) as refused:
        over_http.make_another_key(cortex.config)
    assert (str(refused.value), refused.value.went) == (why, went)


def test_nobody_there_and_nonsense_are_two_things(cortex: Cortex) -> None:
    cortex.answers = 200, b"not json"
    with pytest.raises(Refused, match="Cortex didn’t answer"):
        over_http.make_another_key(cortex.config)
    nobody = CortexConfig(api=APIConfig(port=a_free_port()))
    with pytest.raises(Refused, match="Cortex isn’t running on this Mac"):
        over_http.make_another_key(nobody)


def test_the_person_reads_a_sentence() -> None:
    assert over_http.why(Refused("something is being changed")) == "Something is being changed."
    assert over_http.why(ValueError("list index")) == "Something went wrong here. Its log says what happened."
