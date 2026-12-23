"""Google is opened by the sign-in that its own programs keep on this Mac."""

from __future__ import annotations

import asyncio
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.google import NobodyPays, SignedOut, SignIns
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.tests.support.claude import ANSWER, Desk, Reply, Sit
from cortex.tests.support.google import write_sign_in

pytestmark = pytest.mark.filterwarnings("ignore:The load_credentials_from_file:DeprecationWarning")
PASS = Reply({"access_token": "a-pass", "expires_in": 3_600, "token_type": "Bearer"})


async def sits(sit: Sit, patch: pytest.MonkeyPatch, folder: Path, *replies: Reply) -> Desk:
    """A server that is Google in both of its parts: whoever hands out a pass, and Claude."""

    from google.oauth2 import credentials

    write_sign_in(patch, folder)
    desk = await sit(*replies, provider="vertex")
    patch.setattr(credentials, "_GOOGLE_OAUTH2_TOKEN_ENDPOINT", f"{desk.server.address}/token")
    return desk


async def test_a_pass_is_asked_for_once_and_then_used(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = await sits(sit, monkeypatch, tmp_path, PASS, Reply(), Reply())
    assert (desk.planner.state, desk.server.seen) == ("ready", []), "nobody was asked for that"
    assert (await desk.asks()).headline == ANSWER["headline"]
    await desk.asks()
    first, *others = desk.server.seen
    assert first.path == "/token"
    assert parse_qs(first.body.decode())["refresh_token"] == ["1//a-long-word"]
    assert [one.headers["authorization"] for one in others] == ["Bearer a-pass"] * 2


async def test_a_sign_in_that_is_over_says_so_before_anything_goes(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    over = Reply(
        {"error": "invalid_grant", "error_description": "somebody@example.org has to sign in"}, 400
    )
    desk = await sits(sit, monkeypatch, tmp_path, over)
    with caplog.at_level("INFO"):
        error = await desk.fails()
    assert (error.reason, error.went, desk.spent) == ("credentials_missing", False, 0)
    assert len(desk.server.seen) == 1
    assert "example.org" not in caplog.text and "a-long-word" not in caplog.text
    desk.server.replies = [over]
    signed_in = SignIns().find(desk.config)
    assert signed_in is not None
    with pytest.raises(SignedOut, match="^RefreshError$") as refused:
        await asyncio.to_thread(signed_in.show)
    assert refused.value.__context__ is None


async def test_without_a_connection_to_google_nothing_goes(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from google.oauth2 import credentials

    desk = await sits(sit, monkeypatch, tmp_path)
    monkeypatch.setattr(credentials, "_GOOGLE_OAUTH2_TOKEN_ENDPOINT", "http://127.0.0.1:9/token")
    error = await desk.fails()
    assert (error.reason, error.first, error.went) == ("no_connection", "no_connection", False)
    assert desk.spent == 0


async def test_trouble_at_google_is_no_sign_in_that_is_over(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = await sits(sit, monkeypatch, tmp_path, *[Reply({"error": "internal_failure"}, 500)] * 6)
    monkeypatch.setattr("google.auth._exponential_backoff.time.sleep", lambda _: None)
    error = await desk.fails()
    assert (error.reason, error.went, desk.spent) == ("no_connection", False, 0)


# -- what is known without asking anybody -----------------------------------


def test_who_pays_is_said_by_a_setting_or_by_the_sign_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    google = LLMConfig(provider="vertex")
    write_sign_in(monkeypatch, tmp_path, project="")
    with pytest.raises(NobodyPays):
        SignIns().find(google)
    assert AnthropicPlanner(google).state == "project_missing"
    assert SignIns().find(LLMConfig(provider="vertex", google_project="a-shop")) is not None
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "a-shop")
    assert SignIns().find(google) is not None
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    write_sign_in(monkeypatch, tmp_path, project="a-shop")
    assert AnthropicPlanner(google).state == "ready"


@pytest.mark.parametrize("written", [None, "{", "[]", ""])
def test_a_file_that_is_no_sign_in_is_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, written: str | None
) -> None:
    file = write_sign_in(monkeypatch, tmp_path)
    if written is None:
        file.unlink()
    else:
        file.write_text(written)
    assert AnthropicPlanner(LLMConfig(provider="vertex")).state == "credentials_missing"


def test_a_file_that_the_environment_names_goes_before_the_usual_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(tmp_path / "elsewhere.json"))
    write_sign_in(monkeypatch, tmp_path)
    assert SignIns().find(LLMConfig(provider="vertex")) is None
