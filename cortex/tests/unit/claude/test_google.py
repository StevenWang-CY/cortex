"""Google is opened by the sign-in that its own programs keep on this Mac."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm import google
from cortex.libs.llm.google import NobodyPays, SignedOut, SignIns
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.tests.support.claude import ANSWER, NEVER, Desk, Reply, Sit
from cortex.tests.support.google import write_sign_in

pytestmark = pytest.mark.filterwarnings("ignore:The load_credentials_from_dict:DeprecationWarning")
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


async def test_whoever_has_signed_in_again_is_let_in_at_once(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Until then nobody is told that Claude could be asked."""

    desk = await sits(sit, monkeypatch, tmp_path, Reply({"error": "invalid_grant"}, 400))
    await desk.fails()
    assert desk.planner.state == "credentials_missing"
    assert not desk.planner.reload_credentials(), "it is still the same sign-in"
    assert (await desk.fails()).reason == "credentials_missing"
    write_sign_in(monkeypatch, tmp_path, refresh_token="1//another-long-word")
    assert desk.planner.reload_credentials()
    desk.server.replies = [PASS, Reply()]
    assert (await desk.asks()).headline == ANSWER["headline"]
    shown = [parse_qs(one.body.decode())["refresh_token"][0] for one in desk.server.seen[:2]]
    assert shown == ["1//a-long-word", "1//another-long-word"]


async def test_two_at_once_share_a_pass(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = await sits(sit, monkeypatch, tmp_path, replace(PASS, after=0.2), Reply(), Reply())
    await asyncio.gather(desk.asks(), desk.asks())
    assert [one.path for one in desk.server.seen].count("/token") == 1


async def test_google_is_not_waited_for_for_ever(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(google, "_WITHIN", 0.2)
    desk = await sits(sit, monkeypatch, tmp_path, *[NEVER] * 9)
    signed_in = SignIns().find(desk.config)
    assert signed_in is not None
    async with asyncio.timeout(10):
        with pytest.raises(ConnectionError):
            await asyncio.to_thread(signed_in.show)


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


def _who_pays(config: LLMConfig) -> str:
    signed_in = SignIns().find(config)
    assert signed_in is not None
    signed_in._credentials = SimpleNamespace(valid=True, token="a-pass")
    return signed_in.show().project


def test_who_pays_is_said_by_a_setting_or_by_the_sign_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    nobody_chose = LLMConfig(provider="vertex")
    write_sign_in(monkeypatch, tmp_path, project="")
    with pytest.raises(NobodyPays):
        SignIns().find(nobody_chose)
    assert AnthropicPlanner(nobody_chose).state == "project_missing"
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "one-of-the-environment")
    write_sign_in(monkeypatch, tmp_path, project="one-of-the-sign-in")
    chosen = LLMConfig(provider="vertex", google_project="one-of-the-settings")
    assert _who_pays(chosen) == "one-of-the-settings"
    assert _who_pays(nobody_chose) == "one-of-the-environment"
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    assert _who_pays(nobody_chose) == "one-of-the-sign-in"
    assert AnthropicPlanner(nobody_chose).state == "ready"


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
