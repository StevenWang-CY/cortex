"""What arrives at a provider, compared as a whole with what it has to be."""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from typing import Any, get_args

import pytest

from cortex.libs.config.settings import LLMConfig, LogicalModelId
from cortex.libs.llm import providers, wire
from cortex.libs.llm.google import SignIn
from cortex.libs.llm.keys import Pass
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.client import FOR_A_CARD, PlannerError
from cortex.services.llm_engine.prompts import SYSTEM_PROMPT
from cortex.tests.support.claude import (
    KEY,
    NEVER,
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

STEP = {
    "type": "object",
    "description": "What the button does.",
    "properties": {
        "kind": {"type": "string", "enum": ["open_page", "search", "go_to_tab", "show_line", "nothing"]},
        "address": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "For open_page: the whole https address, without a question mark",
        },
        "name": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "For open_page: what the page is called",
        },
        "search": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "For search, and for open_page as well: what to look for",
        },
        "tab": {
            "anyOf": [{"type": "integer"}, {"type": "null"}],
            "description": "For go_to_tab: the number after the word Tab",
        },
        "line": {
            "anyOf": [{"type": "integer"}, {"type": "null"}],
            "description": "For show_line: the number of the line",
        },
    },
    "required": ["kind", "address", "name", "search", "tab", "line"],
    "additionalProperties": False,
}  # fmt: skip
SCHEMA = {
    "$defs": {"DraftStep": STEP},
    "type": "object",
    "description": "One suggestion.",
    "properties": {
        "headline": {
            "type": "string",
            "description": "What is wrong or has happened, in at most twelve words",
        },
        "step": {"$ref": "#/$defs/DraftStep"},
        "summary": {"type": "string", "description": "What helps with it, in one sentence"},
    },
    "required": ["headline", "step", "summary"],
    "additionalProperties": False,
}
WORDS = """\
<NOTICED>
The same error for eight minutes.
parser.py, line 88: 'str' object is not callable
It appeared eight minutes ago, while you were working on parser.py.
</NOTICED>
<CONTEXT>
In front: the editor
They are working on: finish the parser
File: parser.py
In: parse_row
Error in line 88: 'str' object is not callable
Code in sight:
str = row[0]
return str(row[1])
Tab 0 [other, in front]: Rain, https://www.youtube.com
Tab 1 [other]: str.split, https://docs.python.org
</CONTEXT>
<NOTE>
Is there a shorter way?
</NOTE>"""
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
    await desk.asks(what=outbound(note="Is there a shorter way?"))
    [arrived] = desk.server.seen
    assert (arrived.method, arrived.path) == ("POST", path.format(model=model))
    assert arrived.body == json.loads(json.dumps(body).replace("{model}", model))
    assert list(arrived.body["output_config"]["format"]["schema"]["properties"]) == [
        "headline", "step", "summary",
    ], "in this order Claude writes them"  # fmt: skip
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
        assert await desk.planner.does_the_key_work() == "no_answer"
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
        (Reply({"data": [], "has_more": False}), "works"),
        (Reply(FOR_ALL_OF_IT, 400), "workspace_missing"),
        *((Reply({}, status), "refused") for status in (400, 401, 402, 403, 404, 422)),
        *((Reply({}, status), "no_answer") for status in (307, 408, 409, 429, 500, 503, 529)),
        (Reply(cut=True), "no_answer"),
        (Reply("<html>", kind="text/html"), "no_answer"),
    ],
    ids=lambda case: f"{case.status}" if isinstance(case, Reply) else case,
)
async def test_anthropic_says_whether_a_key_works_and_hears_nothing_else(
    sit: Sit, reply: Reply, said: str
) -> None:
    desk = await sit(reply)
    assert await desk.planner.does_the_key_work() == said
    [arrived] = desk.server.seen
    assert (arrived.method, arrived.path, arrived.body) == ("GET", "/v1/models?limit=1", b"")
    assert arrived.headers["x-api-key"] == KEY
    assert desk.spent == 0


async def test_somebody_who_has_pasted_a_key_does_not_wait_for_ever(
    sit: Sit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(anthropic_planner, "_ABOUT_A_KEY", 0.5)
    desk = await sit(NEVER)
    async with asyncio.timeout(10):
        assert await desk.planner.does_the_key_work() == "no_answer"
    await desk.server.is_left()


async def test_the_others_have_no_such_question(
    sit: Sit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    signed_in(monkeypatch, tmp_path)
    for provider in ("bedrock", "vertex"):
        desk = await sit(provider=provider)
        assert await desk.planner.does_the_key_work() == "unknown"
        assert desk.server.seen == []


NOT_NOW = Reply(refused("overloaded_error"), 529)


@pytest.mark.parametrize(
    ("replies", "said"),
    [
        ([Reply()], "works"),
        ([Reply(message(text("not json")))] * 2, "works"),
        ([Reply(refused("authentication_error"), 401)], "refused"),
        ([Reply(refused("permission_error"), 403)], "refused"),
        ([Reply(FOR_ALL_OF_IT, 400)], "workspace_missing"),
        ([Reply(refused("billing_error"), 402)], "account_limit"),
        ([Reply(refused("invalid_request_error"), 400)], None),
        ([NOT_NOW, NOT_NOW], None),
        ([Reply(cut=True)] * 2, None),
    ],
)
async def test_every_request_says_something_about_the_key_as_well(
    sit: Sit, replies: list[Reply], said: str | None
) -> None:
    desk = await sit(*replies)
    assert desk.planner.key_answer is None, "it was not asked anything yet"
    with suppress(PlannerError):
        await desk.asks()
    assert desk.planner.key_answer == said


async def test_what_was_said_last_to_the_key_that_is_there_holds(sit: Sit) -> None:
    refuses, does_not_answer = Reply(refused("authentication_error"), 401), Reply({}, 500)
    desk = await sit(refuses, does_not_answer)
    await desk.fails()
    assert await desk.planner.does_the_key_work() == "no_answer"
    assert desk.planner.reload_credentials() and desk.planner.key_answer == "refused", "the same one"
    desk.server.replies = [Reply({"data": [], "has_more": False})]
    assert await desk.planner.does_the_key_work() == desk.planner.key_answer == "works"
    desk.keychain.keep("direct", f"{KEY}-another")
    assert desk.planner.reload_credentials() and desk.planner.key_answer is None
    # Somebody puts a third one in its place while the second is still on its way.
    desk.server.replies = [replace(refuses, held=True)]
    asking = asyncio.create_task(desk.fails())
    while len(desk.server.seen) < 4:
        await asyncio.sleep(0.005)
    desk.keychain.keep("direct", f"{KEY}-the-third")
    desk.planner.reload_credentials()
    desk.server.let_go()
    assert (await asking).reason == "auth_error"
    assert desk.planner.key_answer is None


async def test_of_a_sign_in_nothing_is_said_as_if_it_were_a_key(
    sit: Sit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    signed_in(monkeypatch, tmp_path)
    monkeypatch.setattr(SignIn, "show", lambda self: Pass("a-pass"))
    desk = await sit(Reply(refused("permission_error"), 403), provider="vertex")
    assert (await desk.fails()).reason == "auth_error"
    assert desk.planner.key_answer is None
