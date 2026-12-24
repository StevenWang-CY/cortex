"""Every way in which an answer comes, or does not come, over the real SDK."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from cortex.tests.support.claude import (
    ANSWER,
    NEVER,
    NOTHING,
    Reply,
    Sit,
    message,
    refused,
    text,
)
from cortex.tests.support.google import signed_in


async def test_an_answer_becomes_a_plan_with_one_step(sit: Sit) -> None:
    desk = await sit(Reply())
    plan = await desk.asks()
    assert plan.headline == "A name hides the function str."
    assert plan.situation_summary == ANSWER["summary"]
    [step] = plan.suggested_actions
    assert (step.action_type, step.target, step.label) == (
        "open_url", "https://docs.python.org/3/library/functions.html", "functions in the Python docs",
    )  # fmt: skip


# -- where the answer stands ------------------------------------------------

THOUGHT = {"type": "thinking", "thinking": "", "signature": "x"}


@pytest.mark.parametrize(
    "content",
    [
        [THOUGHT, text()],
        [text({**ANSWER, "headline": "A first try."}), text()],
        [THOUGHT, text("Let me see."), {"type": "redacted_thinking", "data": "x"}, text()],
    ],
    ids=["behind a thought", "behind a first try", "behind all kinds of things"],
)
async def test_the_last_text_is_the_answer(sit: Sit, content: list[dict[str, Any]]) -> None:
    desk = await sit(Reply(message(*content)))
    assert (await desk.asks()).headline == ANSWER["headline"]


# -- why Claude stopped -----------------------------------------------------


@pytest.mark.parametrize(
    ("stopped", "reason"),
    [("refusal", "refusal"), ("max_tokens", "max_tokens_truncated")],
)
async def test_what_would_end_the_same_way_is_not_asked_twice(
    sit: Sit, stopped: str, reason: str
) -> None:
    desk = await sit(Reply(message(stopped=stopped)), Reply())
    error = await desk.fails()
    assert (error.reason, error.went, error.first) == (reason, True, "")
    assert len(desk.server.seen) == 1


@pytest.mark.parametrize(
    "details",
    [None, {"type": "refusal", "category": "cyber", "explanation": "a private sentence"}],
)
async def test_a_refusal_is_one_with_details_and_without(
    sit: Sit, details: dict[str, str] | None, caplog: pytest.LogCaptureFixture
) -> None:
    desk = await sit(Reply(message(stopped="refusal", content=[], stop_details=details)))
    with caplog.at_level("DEBUG"):
        error = await desk.fails()
    assert (error.reason, str(error)) == ("refusal", "refusal")
    assert "private" not in caplog.text


@pytest.mark.parametrize(
    "stopped",
    ["schema_enforcement_failed", "stop_sequence", "tool_use", "pause_turn", "newer", None],
)
async def test_an_answer_that_was_not_finished_is_none_whatever_stands_in_it(
    sit: Sit, stopped: str | None
) -> None:
    desk = await sit(Reply(message(stop_reason=stopped)), Reply())
    assert (await desk.asks()).headline == ANSWER["headline"]
    assert len(desk.server.seen) == 2


@pytest.mark.parametrize(
    "said",
    [
        "not json", "[1, 2]", "42", "", json.dumps(ANSWER)[:-20],
        {**ANSWER, "consent_level": "autonomous_act"},
        {**ANSWER, "page": None},
        {**ANSWER, "page": ["https://docs.python.org/3/"]},
        {"headline": "Without a step.", "summary": "Nothing to press."},
    ],
)  # fmt: skip
async def test_an_answer_in_the_wrong_form_is_asked_for_once_more(sit: Sit, said: Any) -> None:
    desk = await sit(Reply(message(text(said))), Reply())
    assert (await desk.asks()).headline == ANSWER["headline"]
    desk.server.replies = [Reply(message(text(said)))] * 2
    error = await desk.fails()
    assert (error.reason, error.went, error.first) == ("invalid_response", True, "invalid_response")
    assert len(desk.server.seen) == 4, "twice, and no more"


@pytest.mark.parametrize(
    "reply",
    [
        Reply(message(content=[])),
        Reply(message(content=None)),
        Reply("<html>Welcome to our Wi-Fi</html>", kind="text/html"),
        Reply('{"id": "msg_1", "content": ['),
        Reply({}),
        Reply("[]"),
    ],
    ids=["no text", "no content", "a page", "half of it", "nothing in it", "something else"],
)
async def test_what_is_no_answer_at_all_is_not_taken_for_one(sit: Sit, reply: Reply) -> None:
    desk = await sit(reply, Reply())
    assert (await desk.asks()).headline == ANSWER["headline"]
    assert len(desk.server.seen) == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"headline": " "}, {"summary": ""}, {"summary": "Call +1 800 555 0199 now."},
        {"headline": "A name hides the function str, and that is why it is an error."},
        {"page": "https://evil.example/", "name": "", "search": ""},
    ],
    ids=["no headline", "no sentence", "a telephone", "too long", "nowhere to go"],
)  # fmt: skip
async def test_what_can_be_read_and_not_shown_is_not_asked_for_again(
    sit: Sit, changes: dict[str, str]
) -> None:
    """The same would come back, and would cost the same."""

    desk = await sit(Reply(message(text({**ANSWER, **changes}))), Reply())
    error = await desk.fails()
    assert (error.reason, error.went, error.first) == ("unusable", True, "")
    assert len(desk.server.seen) == 1


@pytest.mark.parametrize(
    "words", [{}, {"headline": "All is well.", "summary": "So it is."}], ids=["not said", "said"]
)
async def test_claude_may_know_nothing_that_would_help_more(sit: Sit, words: dict[str, str]) -> None:
    desk = await sit(Reply(message(text({**NOTHING, **words}))), Reply())
    error = await desk.fails()
    assert (error.reason, error.went, len(desk.server.seen)) == ("no_step", True, 1)


# -- what a provider answers instead ----------------------------------------


@pytest.mark.parametrize(
    ("status", "kind", "reason"),
    [
        (400, "invalid_request_error", "bad_request"),
        (401, "authentication_error", "auth_error"),
        (402, "billing_error", "account_limit"),
        (403, "permission_error", "auth_error"),
        (404, "not_found_error", "model_unavailable"),
        (413, "request_too_large", "bad_request"),
        (422, "invalid_request_error", "bad_request"),
        (307, "moved", "bad_request"),
    ],
)
async def test_what_would_fail_again_is_not_tried_again(
    sit: Sit, status: int, kind: str, reason: str
) -> None:
    desk = await sit(Reply(refused(kind), status, {"location": "/v1/elsewhere"}), Reply())
    error = await desk.fails()
    assert (error.reason, error.went) == (reason, True)
    assert len(desk.server.seen) == 1


@pytest.mark.parametrize(
    ("status", "kind", "reason"),
    [
        (408, "timeout_error", "server_error"),
        (409, "conflict_error", "server_error"),
        (424, "model_error", "server_error"),
        (429, "rate_limit_error", "busy"),
        (500, "api_error", "server_error"),
        (502, "api_error", "server_error"),
        (503, "overloaded_error", "busy"),
        (504, "timeout_error", "server_error"),
        (529, "overloaded_error", "busy"),
    ],
)
async def test_what_may_pass_is_tried_once_more(
    sit: Sit, status: int, kind: str, reason: str
) -> None:
    desk = await sit(Reply(refused(kind), status), Reply())
    assert (await desk.asks()).headline == ANSWER["headline"]
    desk.server.replies = [Reply(refused(kind), status), Reply(refused("not_found_error"), 404)]
    error = await desk.fails()
    assert (error.reason, error.first, error.went) == ("model_unavailable", reason, True)
    assert len(desk.server.seen) == 4


async def test_amazon_says_with_a_400_what_the_others_say_with_a_reason_to_stop(sit: Sit) -> None:
    never_fitted = Reply(
        {
            "message": "output_config.format: the response could not be completed to match the schema"
        },
        400,
    )
    desk = await sit(never_fitted, Reply(), provider="bedrock")
    assert (await desk.asks()).headline == ANSWER["headline"]
    desk.server.replies = [never_fitted, never_fitted]
    error = await desk.fails()
    assert (error.reason, error.first) == ("invalid_response", "invalid_response")


async def test_another_400_is_a_mistake_of_ours_and_stays_one(sit: Sit) -> None:
    desk = await sit(Reply({"message": "nullable: is not a keyword"}, 400), provider="bedrock")
    assert (await desk.fails()).reason == "bad_request"
    assert len(desk.server.seen) == 1


@pytest.mark.filterwarnings("ignore:The load_credentials_from_dict:DeprecationWarning")
@pytest.mark.parametrize(
    ("reason", "provider", "status", "answered"),
    [
        *(
            ("account_limit", "direct", 429, refused("rate_limit_error", error_code=code))
            for code in ("enforced_spend_limit_reached", "contract_spend_limit_reached")
        ),
        *(
            ("account_limit", "direct", 400, refused("invalid_request_error", words))
            for words in (
                "You have reached your specified API usage limits. You will regain access on",
                "You have reached your specified workspace API usage limits.",
                "Your credit balance is too low to access the Anthropic API.",
            )
        ),
        (
            "workspace_missing", "direct", 400,
            refused(
                "invalid_request_error",
                "This API key is not scoped to a workspace, so this request must include the"
                " anthropic-workspace-id header with the ID of the workspace to use.",
            ),
        ),
        (
            "retention_too_short", "direct", 400,
            refused(
                "invalid_request_error",
                "In order to access this model, your organization or workspace must have data"
                " retention enabled.",
            ),
        ),
        (
            "retention_too_short", "vertex", 403,
            {"error": {"code": 403, "message": "The model requires data sharing to be on."}},
        ),
    ],
)  # fmt: skip
async def test_what_an_account_lacks_is_named_and_not_asked_for_again(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    reason: str, provider: str, status: int, answered: dict[str, Any],
) -> None:  # fmt: skip
    """By its status it would be too many requests, a wrong key, or a mistake of ours."""

    signed_in(monkeypatch, tmp_path)
    desk = await sit(Reply(answered, status), Reply(), provider=provider)
    error = await desk.fails()
    assert (error.reason, error.went, desk.spent) == (reason, True, 0)
    assert len(desk.server.seen) == 1


async def test_a_provider_may_say_whether_to_try_again(sit: Sit) -> None:
    compiling = refused("rate_limit_error", error_code="schema_compilation_rate_limit_exceeded")
    desk = await sit(Reply(compiling, 429), Reply())
    assert (await desk.asks()).headline == ANSWER["headline"]
    desk.server.replies = [Reply(refused("api_error"), 500, {"x-should-retry": "false"}), Reply()]
    assert (await desk.fails()).reason == "server_error"
    assert len(desk.server.seen) == 3


# -- no answer --------------------------------------------------------------


async def test_an_answer_that_ends_in_the_middle_went_and_is_asked_for_again(sit: Sit) -> None:
    desk = await sit(Reply(cut=True), Reply())
    assert (await desk.asks()).headline == ANSWER["headline"]
    desk.server.replies = [Reply(cut=True), Reply(cut=True)]
    error = await desk.fails()
    assert (error.reason, error.went) == ("no_answer", True)


@pytest.mark.parametrize("status", [200, 500])
@pytest.mark.parametrize("packed", [False, True])
async def test_one_that_does_not_stop_is_broken_off(sit: Sit, status: int, packed: bool) -> None:
    """Nothing else goes on in Cortex while somebody makes sense of it."""

    body = json.dumps(message(junk="a" * 3_000_000)).encode()
    headers = {"content-encoding": "gzip"} if packed else {}
    endless = Reply(gzip.compress(body) if packed else body, status, headers)
    desk = await sit(endless, endless)
    error = await desk.fails()
    assert (error.reason, error.first, error.went) == ("no_answer", "no_answer", True)


async def test_one_that_never_comes_went(sit: Sit) -> None:
    desk = await sit(NEVER)
    error = await desk.fails(within=1.0)
    assert (error.reason, error.went) == ("out_of_time", True)


async def test_where_nobody_is_nothing_went(sit: Sit) -> None:
    desk = await sit()
    await desk.server.__aexit__()
    error = await desk.fails()
    assert (error.reason, error.first, error.went) == ("no_connection", "no_connection", False)
    assert (desk.server.seen, desk.spent) == ([], 0)
