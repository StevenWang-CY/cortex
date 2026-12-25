"""What arrives at a provider, compared as a whole with what it has to be."""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import suppress
from pathlib import Path
from typing import Any, get_args

import pytest

from cortex.libs.config.settings import LLMConfig, LogicalModelId
from cortex.libs.llm import providers, wire
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.client import FOR_A_CARD, PlannerError
from cortex.services.llm_engine.prompts import SYSTEM_PROMPT
from cortex.tests.support.claude import (
    KEY,
    NEVER,
    NOTHING,
    Desk,
    Reply,
    Server,
    Sit,
    certificate,
    message,
    outbound,
    refused,
    text,
)
from cortex.tests.support.google import TOKEN, signed_in

FIELDS = ["headline", "summary", "page", "name", "search"]
SCHEMA = {
    "type": "object",
    "properties": {name: {"type": "string"} for name in FIELDS},
    "required": FIELDS,
    "additionalProperties": False,
}
WORDS = """\
The same error for eight minutes.
parser.py, line 88 (Pyright, reportCallIssue): 'str' object is not callable
Cortex would open reportCallIssue in the Pyright manual, github.com.
Another error in line 87 (Pyright): "log" is not defined
The code in sight, in parse_row:
80  def parse_row(row):
81      str = row[0]
82      name = str.strip()
83      if not name:
84          return None
85      # The second cell is a number.
86      count = row[1]
87      log(name)
88      return str(count)"""
BODY: dict[str, Any] = {
    "max_tokens": 4_096,
    "system": SYSTEM_PROMPT,
    "messages": [{"role": "user", "content": WORDS}],
    "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
}

FROM_THE_SDK = {
    "accept": "application/json", "accept-encoding": "gzip, deflate", "connection": "keep-alive",
    "content-length": r"\d+", "content-type": "application/json", "host": r"127\.0\.0\.1:\d+",
    "user-agent": r"AsyncAnthropic(Bedrock|Vertex)?/Python [\d.]+", "x-stainless-arch": r"\w+",
    "x-stainless-async": "async:asyncio", "x-stainless-lang": "python", "x-stainless-os": r"\w+",
    "x-stainless-package-version": r"[\d.]+", "x-stainless-read-timeout": r"180\.0",
    "x-stainless-retry-count": "0", "x-stainless-runtime": "CPython",
    "x-stainless-runtime-version": r"3\.\d+\.\d+", "x-stainless-timeout": r"180\.0",
}  # fmt: skip
"""Which SDK it is, which kind of computer, and how long it waits. Nothing about the person or this
Mac."""


@pytest.mark.filterwarnings("ignore:The load_credentials_from_dict:DeprecationWarning")
@pytest.mark.parametrize("model", get_args(LogicalModelId))
@pytest.mark.parametrize(
    ("config", "path", "body", "headers"),
    [
        (
            {"provider": "direct"},
            "/v1/messages",
            {**BODY, "model": "{model}"},
            {"x-api-key": KEY, "anthropic-version": "2023-06-01"},
        ),
        (
            {"provider": "bedrock", "bedrock": {"aws_region": "us-west-2"}},
            "/model/us.anthropic.{model}/invoke",
            {**BODY, "anthropic_version": "bedrock-2023-05-31"},
            {"authorization": f"Bearer {KEY}"},
        ),
        (
            {"provider": "bedrock", "bedrock": {"aws_region": "eu-central-1"}},
            "/model/global.anthropic.{model}/invoke",
            {**BODY, "anthropic_version": "bedrock-2023-05-31"},
            {"authorization": f"Bearer {KEY}"},
        ),
        (
            {"provider": "vertex", "google_region": "eu"},
            "/v1/projects/a-shop/locations/eu/publishers/anthropic/models/{model}:rawPredict",
            {**BODY, "anthropic_version": "vertex-2023-10-16"},
            {"authorization": f"Bearer {TOKEN}"},
        ),
    ],
    ids=["Anthropic", "Amazon in the United States", "Amazon elsewhere", "Google"],
)
async def test_a_request_is_exactly_this(
    sit: Sit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model: str,
    config: dict[str, Any], path: str, body: dict[str, Any], headers: dict[str, str],
) -> None:  # fmt: skip
    signed_in(monkeypatch, tmp_path, project="a-shop")
    desk = await sit(Reply(), model_default=model, **config)
    await desk.asks(what=outbound())
    [arrived] = desk.server.seen
    assert (arrived.method, arrived.path) == ("POST", path.format(model=model))
    assert arrived.body == json.loads(json.dumps(body).replace("{model}", model))
    assert [*arrived.body["output_config"]["format"]["schema"]["properties"]] == FIELDS, "in this order"
    ours = {name: value for name, value in arrived.headers.items() if name not in FROM_THE_SDK}
    assert ours == headers, "whatever ANTHROPIC_CUSTOM_HEADERS says"
    for name, value in arrived.headers.items() - ours.items():
        assert re.fullmatch(FROM_THE_SDK[name], value), name


def test_somebody_who_waits_for_a_card_waits_for_eight_seconds() -> None:
    assert FOR_A_CARD == 8.0


@pytest.mark.parametrize(
    ("config", "address"),
    [
        ({"provider": "direct"}, "https://api.anthropic.com"),
        (
            {"provider": "bedrock", "bedrock": {"aws_region": "ap-south-1"}},
            "https://bedrock-runtime.ap-south-1.amazonaws.com",
        ),
        ({"provider": "vertex"}, "https://aiplatform.googleapis.com/v1"),
        (
            {"provider": "vertex", "google_region": "us"},
            "https://aiplatform.us.rep.googleapis.com/v1",
        ),
        (
            {"provider": "vertex", "google_region": "eu"},
            "https://aiplatform.eu.rep.googleapis.com/v1",
        ),
    ],
)
def test_it_goes_to_the_address_of_the_receiver(config: dict[str, Any], address: str) -> None:
    assert providers.route(LLMConfig(**config)).address == address


async def test_it_does_not_follow_whoever_sends_it_on(sit: Sit) -> None:
    elsewhere = await sit(Reply())
    desk = await sit(Reply("", 307, {"location": f"{elsewhere.server.address}/v1/messages"}))
    error = await desk.fails()
    assert error.went
    assert (len(desk.server.seen), elsewhere.server.seen) == (1, [])


async def test_each_question_has_a_connection_of_its_own_and_leaves_none_behind(sit: Sit) -> None:
    desk = await sit(Reply(), Reply())
    await desk.asks()
    await desk.server.is_left(1)
    await desk.asks()
    await desk.server.is_left(2)


# -- somebody in between ----------------------------------------------------


async def test_whoever_cannot_prove_to_be_the_provider_learns_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async with Server(Reply(), Reply(), tls=certificate(tmp_path)) as somebody:
        desk = Desk(monkeypatch, somebody)
        error = await desk.fails()
        assert await desk.planner.ask_about_the_key() == "no_connection"
        assert (error.reason, error.went, desk.spent) == ("no_connection", False, 0)
        assert somebody.seen == [], "neither the key nor the words"


async def test_a_proxy_that_refuses_has_not_got_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """It is asked for a way first, and learns the name of the provider. That is not the request."""

    async with Server(*[Reply(b"", 407)] * 2) as proxy, Server(tls=certificate(tmp_path)) as behind:
        desk = Desk(monkeypatch, behind)
        monkeypatch.delenv("NO_PROXY")
        monkeypatch.setenv("HTTPS_PROXY", proxy.address)
        error = await desk.fails()
    assert (error.reason, error.went, desk.spent) == ("no_connection", False, 0)
    assert [asked.method for asked in proxy.seen] == ["CONNECT"] * 2
    assert KEY not in repr(proxy.seen) and behind.seen == []


class Mute(Server):
    """Takes a connection, and has nothing to say to somebody who wants to speak in secret."""

    @property
    def address(self) -> str:
        return f"https://127.0.0.1:{self.port}"


async def test_whoever_lets_a_connection_wait_is_not_waited_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(wire, "_CONNECTS_WITHIN", 0.2)
    monkeypatch.setattr(anthropic_planner, "_LEAST", 100.0)
    async with asyncio.timeout(20), Mute() as somebody:
        desk = Desk(monkeypatch, somebody)
        error = await desk.fails(within=15)
    assert (error.reason, error.went) == ("no_connection", False)


# -- whether a key works ----------------------------------------------------

FOR_ALL_OF_IT = refused(
    "invalid_request_error",
    "This API key is not scoped to a workspace, so this request must include the"
    " anthropic-workspace-id header with the ID of the workspace to use. Add the header, or use an"
    " API key that is scoped to a workspace.",
)


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (Reply({"id": "claude", "type": "model"}), "works"),
        (Reply(FOR_ALL_OF_IT, 400), "workspace_missing"),
        (Reply({}, 401), "auth_error"),
        (Reply({}, 403), "auth_error"),
        (Reply({}, 402), "account_limit"),
        (Reply({}, 404), "model_unavailable"),
        (Reply({}, 422), "bad_request"),
        (Reply({}, 429), "busy"),
        (Reply({}, 529), "busy"),
        (Reply({}, 500), "server_error"),
        (Reply(cut=True), "no_answer"),
    ],
    ids=lambda case: f"{case.status}" if isinstance(case, Reply) else case,
)
async def test_anthropic_says_whether_a_key_opens_the_model_and_hears_nothing_else(
    sit: Sit, reply: Reply, said: str
) -> None:
    desk = await sit(reply, model_default="claude-opus-5-6")
    assert await desk.planner.ask_about_the_key() == said
    [arrived] = desk.server.seen
    assert (arrived.method, arrived.path, arrived.body) == ("GET", "/v1/models/claude-opus-5-6", b"")
    assert arrived.headers["x-api-key"] == KEY
    assert (desk.spent, desk.paper.went) == (0, {})


async def test_somebody_who_has_pasted_a_key_does_not_wait_for_ever(
    sit: Sit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(anthropic_planner, "_ABOUT_A_KEY", 0.5)
    desk = await sit(NEVER)
    async with asyncio.timeout(10):
        assert await desk.planner.ask_about_the_key() == "out_of_time"
    await desk.server.is_left()


async def test_the_others_have_no_such_question(
    sit: Sit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    signed_in(monkeypatch, tmp_path)
    for provider in ("bedrock", "vertex"):
        desk = await sit(provider=provider)
        assert await desk.planner.ask_about_the_key() == ""
        assert desk.server.seen == []


NOT_NOW = Reply(refused("overloaded_error"), 529)


@pytest.mark.parametrize(
    ("replies", "heard"),
    [
        ([Reply()], ["works"]),
        ([Reply(message(text(NOTHING)))], ["works"]),
        ([Reply(message(text("not json"))), Reply()], ["invalid_response", "works"]),
        ([Reply(refused("authentication_error"), 401)], ["auth_error"]),
        ([Reply(refused("permission_error"), 403)], ["auth_error"]),
        ([Reply(FOR_ALL_OF_IT, 400)], ["workspace_missing"]),
        ([Reply(refused("billing_error"), 402)], ["account_limit"]),
        ([Reply(refused("invalid_request_error"), 400)], ["bad_request"]),
        ([NOT_NOW, NOT_NOW], ["busy", "busy"]),
        ([Reply(cut=True)] * 2, ["no_answer"] * 2),
    ],
)
async def test_every_request_says_how_it_is_with_claude(
    sit: Sit, replies: list[Reply], heard: list[str]
) -> None:
    desk = await sit(*replies)
    with suppress(PlannerError):
        await desk.asks()
    assert desk.heard == heard


async def test_what_was_said_to_a_key_that_is_not_there_any_more_is_not_passed_on(sit: Sit) -> None:
    """Somebody has put another one in its place while a request with the first was on its way."""

    desk = await sit(Reply(refused("authentication_error"), 401, held=True), Reply())
    asking = asyncio.create_task(desk.fails())
    while not desk.server.seen:
        await asyncio.sleep(0.005)
    desk.keychain.keep("direct", f"{KEY}-another")
    desk.planner.reload_credentials()
    desk.server.let_go()
    assert (await asking).reason == "auth_error"
    assert desk.heard == []
    await desk.asks()
    assert desk.heard == ["works"]
