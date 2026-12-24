"""No key, and nothing of the person's, in a log, an error, an object that is printed, or the
environment of a program that Cortex starts."""

from __future__ import annotations

import gc
import logging
import os
import subprocess
import sys
import traceback
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.schemas.privacy import (
    ContextPreviewConfirmationRequest,
    ContextPreviewRequest,
    CurrentContextPreviewRequest,
)
from cortex.services.llm_engine import create_llm_client
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner
from cortex.tests.support.claude import (
    AGREED,
    ANSWER,
    EVERYTHING,
    FACTS,
    KEY,
    NEVER,
    STEP,
    WORK,
    Reply,
    Sit,
    message,
    outbound,
    refused,
    text,
)

OF_THE_PERSON = ("eight minutes", "not callable", "parser.py", "finish the", "str.split", "shop")
OF_CLAUDE = ("hides the function", "Another name")
ECHO = f"{KEY} and {outbound().words}"
"""A provider that repeats everything it has got in the words of its error."""

REPLIES = {
    "a good answer": [Reply()],
    "an answer in no form": [Reply(message(text(ECHO)))] * 2,
    "a step that leads nowhere": [
        Reply(message(text({**ANSWER, "step": {**STEP, "address": f"http://{ECHO}"}})))
    ] * 2,
    "an address that is none": [
        Reply(message(text({**ANSWER, "step": {**STEP, "address": "https://[parser.py]/shop"}})))
    ] * 2,
    "a refusal": [Reply(message(stopped="refusal", stop_details={"explanation": ECHO}))],
    "a reason nobody knows": [Reply(message(stop_reason=ECHO))] * 2,
    "a wrong key": [Reply(refused("authentication_error", ECHO), 401)],
    "a wrong request": [Reply(refused("invalid_request_error", ECHO), 400)],
    "too much to do": [Reply(refused("overloaded_error", ECHO), 529, {"retry-after": ECHO[:9]})] * 2,
    "cut off": [Reply(cut=True)] * 2,
    "a page": [Reply(ECHO, kind="text/html")] * 2,
    "never": [NEVER],
}  # fmt: skip


@pytest.fixture
def listening(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> Any:
    """Somebody wants to read as much as there is, from Cortex and from every library."""

    monkeypatch.setenv("ANTHROPIC_LOG", "debug")
    for name in ("", "anthropic", "httpx", "httpcore", "cortex", "cortex.services.llm_engine"):
        caplog.set_level(logging.DEBUG, logger=name or None)
    return caplog


@pytest.mark.parametrize("replies", REPLIES.values(), ids=REPLIES)
@pytest.mark.parametrize("provider", ["direct", "bedrock"])
async def test_nothing_that_was_sent_or_answered_is_written_down(
    sit: Sit, listening: Any, provider: str, replies: list[Reply]
) -> None:
    desk = await sit(*replies, provider=provider)
    told = ""
    try:
        await desk.asks(within=1.0 if replies == [NEVER] else 8.0)
    except PlannerError as error:
        told = "".join(traceback.format_exception(error)) + repr(error) + str(error.__dict__)
        assert error.__cause__ is None and error.__context__ is None
    await desk.planner.close()
    told += listening.text + repr(desk.planner) + repr(vars(desk.planner))
    for part in (KEY, KEY[:20], *OF_THE_PERSON, *OF_CLAUDE):
        assert part not in told, part
    assert "Claude: ended=" in listening.text, "that it was asked is written down"


async def test_an_error_holds_on_to_nothing(sit: Sit) -> None:
    """Whoever keeps it, or looks into it with a debugger, finds no request behind it."""

    desk = await sit(Reply(refused("authentication_error", ECHO), 401))
    error = await desk.fails()
    seen: set[int] = set()
    todo: list[Any] = [error]
    while todo:
        thing = todo.pop()
        if id(thing) in seen or isinstance(thing, type | FrameType) or callable(thing):
            continue
        seen.add(id(thing))
        assert not isinstance(thing, str) or KEY not in thing
        todo += [part for part in gc.get_referents(thing) if not hasattr(part, "tb_frame")]
        assert len(seen) < 10_000


# -- what is printed --------------------------------------------------------


async def test_no_message_between_window_and_daemon_prints_what_it_carries(sit: Sit) -> None:
    desk = await sit(Reply())
    client = create_llm_client(
        desk.config, clock=desk.clock, spending=desk.money, book=desk.paper
    )
    assert isinstance(client, PrivacyAwarePlanner)
    asked = ContextPreviewRequest(task_context=WORK, selection=EVERYTHING, extra_context="a note")
    shown = await client.preview_external_request(asked, facts=FACTS)
    confirmed = ContextPreviewConfirmationRequest(
        preview_id=shown.preview_id, confirmation_phrase=shown.confirmation_phrase
    )
    printed = " ".join(
        f"{thing!r} {thing}"
        for thing in (
            asked, shown, confirmed, CurrentContextPreviewRequest(extra_context="a note"),
            client, outbound(), FACTS,
        )
    )  # fmt: skip
    for part in (shown.preview_id, KEY, "a note", *OF_THE_PERSON):
        assert part not in printed, part


# -- the environment --------------------------------------------------------


async def test_the_key_never_gets_into_the_environment(sit: Sit) -> None:
    before = dict(os.environ)
    for provider in ("direct", "bedrock"):
        desk = await sit(Reply(), Reply(), provider=provider)
        await desk.asks()
        desk.planner.reload_credentials()
        await desk.asks()
        changed = {
            name: value for name, value in os.environ.items()
            if before.get(name) != value and name != "NO_PROXY"
        }  # fmt: skip
        assert changed == {}
    inherited = subprocess.run(
        [sys.executable, "-c", "import os; print(os.environ)"], capture_output=True, text=True,
        timeout=30,
    )  # fmt: skip
    assert KEY not in inherited.stdout


# -- what is loaded, and when ------------------------------------------------

HEAVY = ("anthropic", "httpx", "google.auth", "requests", "keyring", "boto3", "botocore")
ASKING = """
import asyncio, sys
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm import google, keys, providers, wire
from cortex.libs.llm.keys import Pass

async def ask(config, shown):
    way = providers.route(config)
    departure = wire.Departure()
    return await wire.ask(way, shown, {"model": way.model_there, "max_tokens": 9, "messages": []}, departure)
"""


def loaded(code: str, home: Path, **env: str) -> set[str]:
    """What a fresh Python has loaded after this."""

    done = subprocess.run(
        [sys.executable, "-c", f"{code}\nimport sys\nprint('loaded', *(m for m in {HEAVY!r} if sys.modules.get(m)))"],
        capture_output=True, text=True, timeout=55,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p), "HOME": str(home), **env},
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return set(done.stdout.splitlines()[-1].split()) - {"loaded"}


def test_before_somebody_switches_claude_on_nothing_large_is_loaded(tmp_path: Path) -> None:
    code = (
        "from cortex.services.llm_engine import create_llm_client, NoPlanner\n"
        "from cortex.libs.config.settings import CortexConfig\n"
        "from cortex.services.llm_engine.context_broker import provider_retention_disclosure\n"
        "from cortex.libs.llm.providers import PROVIDERS\n"
        "from cortex.services.runtime_daemon import CortexDaemon\n"
        "CortexDaemon(CortexConfig())\n"
        "config = CortexConfig().llm\n"
        "assert isinstance(create_llm_client(config), NoPlanner)\n"
        "provider_retention_disclosure(config)\n"
        "assert PROVIDERS['direct'].opens.why_not('x')\n"
    )
    assert loaded(code, tmp_path) == set()


def test_switched_on_and_without_a_key_nothing_large_is_loaded(tmp_path: Path) -> None:
    code = (
        "from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig\n"
        "from cortex.services.llm_engine import create_llm_client\n"
        f"privacy = LLMPrivacyConfig(**{AGREED.model_dump()!r})\n"
        "for provider in ('direct', 'bedrock', 'vertex'):\n"
        "    client = create_llm_client(LLMConfig(provider=provider, privacy=privacy, use_keychain=False))\n"
        "    assert client.transport_state == 'credentials_missing', client.transport_state\n"
    )
    assert loaded(code, tmp_path) == set()


@pytest.mark.parametrize(
    ("provider", "shown"),
    [
        ("direct", "Pass('sk-ant-api03-x')"),
        ("bedrock", "Pass('ABSKx')"),
        ("vertex", "Pass('ya29.x', 'a-shop')"),
    ],
)
@pytest.mark.parametrize("amazon", ["installed", "not installed"])
async def test_with_a_key_nobody_needs_the_library_of_amazon(
    sit: Sit, tmp_path: Path, provider: str, shown: str, amazon: str
) -> None:
    """A whole request is sent and answered. What that library is for, signing with the
    credentials of an account, nobody does here. So it is not loaded, and the app has none."""

    from asyncio import to_thread

    desk = await sit(Reply())
    none = "sys.modules.update(dict.fromkeys(('boto3', 'botocore')))\n"
    code = (
        f"import sys\n{'' if amazon == 'installed' else none}"
        + ASKING
        + (
            "from dataclasses import replace\n"
            "from types import MappingProxyType\n"
            f"here = '{desk.server.address}'\n"
            "providers.PROVIDERS = MappingProxyType({name: replace(row, places=tuple("
            "replace(place, address=here) for place in row.places)) for name, row in providers.PROVIDERS.items()})\n"
            f"heard = asyncio.run(ask(LLMConfig(provider={provider!r}), {shown}))\n"
            "assert heard.stopped == 'end_turn', heard\n"
        )
    )
    assert await to_thread(loaded, code, tmp_path) == {"anthropic", "httpx"}
    assert len(desk.server.seen) == 1


def test_the_settings_alone_load_nothing(tmp_path: Path) -> None:
    code = "from cortex.libs.config.settings import get_config; get_config().llm.bedrock.aws_region"
    assert loaded(code, tmp_path, CORTEX_LLM__PROVIDER="bedrock") == set()
    assert LLMConfig().provider == "direct"
