"""What arrives at a provider, compared as a whole with what it has to be."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_args

import pytest

from cortex.libs.config.settings import LLMConfig, LogicalModelId
from cortex.libs.llm import providers
from cortex.services.llm_engine.client import FOR_A_CARD
from cortex.services.llm_engine.prompts import SYSTEM_PROMPT
from cortex.tests.support.claude import KEY, Reply, Sit, outbound
from cortex.tests.support.google import TOKEN, signed_in

STEP = {
    "type": "object",
    "description": "What the button does.",
    "properties": {
        "kind": {"type": "string", "enum": ["open_page", "search", "go_to_tab", "show_line", "nothing"]},
        "address": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "For open_page: the whole https address",
        },
        "name": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "For open_page: what the page is called",
        },
        "search": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "For search: what to look for",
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
    "accept", "accept-encoding", "connection", "content-length", "content-type", "host",
    "user-agent", "x-stainless-arch", "x-stainless-async", "x-stainless-lang", "x-stainless-os",
    "x-stainless-package-version", "x-stainless-retry-count", "x-stainless-runtime",
    "x-stainless-runtime-version", "x-stainless-timeout",
}  # fmt: skip
"""Which SDK it is, and which kind of computer. Nothing about the person or this Mac."""


@pytest.mark.filterwarnings("ignore:The load_credentials_from_file:DeprecationWarning")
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
    assert ours == headers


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


async def test_nothing_in_the_environment_sends_it_elsewhere(
    sit: Sit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The SDK listens to these. Whoever has set one for another program has not agreed that
    their screen goes there."""

    for name in ("ANTHROPIC_BASE_URL", "ANTHROPIC_BEDROCK_BASE_URL", "ANTHROPIC_VERTEX_BASE_URL"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for provider in ("direct", "bedrock"):
        desk = await sit(Reply(), provider=provider)
        await desk.asks()
        assert len(desk.server.seen) == 1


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


# -- whether a key works ----------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (Reply({"data": [], "has_more": False}), "works"),
        (Reply({}, 401), "refused"),
        (Reply({}, 403), "refused"),
        (Reply({}, 429), "no_answer"),
        (Reply({}, 529), "no_answer"),
        (Reply(cut=True), "no_answer"),
    ],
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


async def test_the_others_have_no_such_question(
    sit: Sit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    signed_in(monkeypatch, tmp_path)
    for provider in ("bedrock", "vertex"):
        desk = await sit(provider=provider)
        assert await desk.planner.does_the_key_work() == "unknown"
        assert desk.server.seen == []
