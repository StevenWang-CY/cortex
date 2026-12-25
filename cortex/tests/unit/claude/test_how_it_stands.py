"""The first line about Claude in Settings says what is so, and not what somebody has chosen."""

from __future__ import annotations

from datetime import UTC
from typing import Any

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import route
from cortex.libs.ports.spending import Spent, Verdict
from cortex.libs.schemas.views import ClaudeView
from cortex.services.llm_engine.client import (
    CLAUDE_IS_OFF,
    KEYCHAIN_SILENT,
    NO_KEY,
    NO_PROJECT,
    READY,
)
from cortex.services.llm_engine.last_word import STAYS, WORKS, LastWord
from cortex.services.presentation.claude import ASKED_WHEN_WANTED, GOES_AHEAD, How, tell_claude
from cortex.services.presentation.words import HOUR_MS, Calendar

NOW = 1_797_949_680_000
"""Tuesday, 22 December 2026, 14:28."""


def told(
    came: str = WORKS, ago: int = 0, *, state: str = READY, room: Verdict = Verdict(True),
    ahead: bool = False, spent: int = 420_000, limit: int | None = 1_500_000, **config: Any,
) -> ClaudeView:  # fmt: skip
    how = How(
        route(LLMConfig(**config)), state, LastWord(came, NOW - ago), Spent(spent, limit), room, ahead
    )
    return tell_claude(how, NOW, Calendar(UTC))


def test_as_long_as_all_is_well_it_says_when_claude_is_asked() -> None:
    for came in ("", WORKS):
        assert (told(came).title, told(came).text) == ASKED_WHEN_WANTED
        assert (told(came, ahead=True).title, told(came, ahead=True).text) == GOES_AHEAD


@pytest.mark.parametrize("ahead", [False, True])
@pytest.mark.parametrize(
    ("came", "title", "until"),
    [
        ("auth_error", "Anthropic does not take the key.", "there is another one"),
        (
            "workspace_missing", "The key is for a whole organization.",
            "there is one for a single workspace",
        ),
        ("account_limit", "The account at Anthropic is at its limit.", "there is room again"),
        ("model_unavailable", "The key gives no access to Claude Sonnet 5.6.", "it does"),
        (
            "retention_too_short", "The account at Anthropic does not allow Claude Sonnet 5.6.",
            "it lets a request be kept for 30 days",
        ),
        ("bad_request", "Anthropic has turned the last request away.", "one is taken again"),
    ],
)  # fmt: skip
def test_what_will_not_pass_by_itself_is_said_with_what_would_help(
    came: str, title: str, until: str, ahead: bool
) -> None:
    today = told(came, HOUR_MS, ahead=ahead)
    assert (today.title, today.text, today.came) == (
        title, f"Cortex writes by itself until {until}.", came,
    )  # fmt: skip
    for days, since in ((1, "yesterday"), (3, "Saturday"), (13, "9 Dec")):
        before = told(came, days * 24 * HOUR_MS, ahead=ahead)
        assert before.title == title
        assert before.text == f"Cortex has written by itself since {since}, and will until {until}."


def test_there_is_a_sentence_for_each_of_them() -> None:
    assert len({told(came).title for came in STAYS}) == len(STAYS)
    assert not any("_" in f"{told(came).title}{told(came).text}" for came in STAYS)


def test_of_a_sign_in_nothing_is_said_as_if_it_were_a_key() -> None:
    assert told("auth_error", provider="vertex").title == "Google Vertex AI does not take the sign-in."
    assert told("auth_error", provider="bedrock").title == "Amazon Bedrock does not take the key."


@pytest.mark.parametrize(
    ("came", "why"),
    [
        ("no_connection", "The other side could not be reached"),
        ("no_answer", "The connection broke"),
        ("out_of_time", "It took longer than Cortex waits"),
        ("busy", "There was too much to do on the other side"),
        ("server_error", "Something went wrong on the other side"),
        ("refusal", "Claude did not want to answer"),
        ("max_tokens_truncated", "The answer broke off in the middle"),
        ("invalid_response", "Nobody could read what came back"),
        ("unusable", "What came back could not be used"),
        ("failed", "Something went wrong in Cortex itself"),
    ],
)
def test_what_may_pass_is_said_as_well_although_nobody_had_read_the_request(
    came: str, why: str
) -> None:
    now = told(came, HOUR_MS, ahead=True)
    assert (now.title, now.text) == (
        "Nothing came of the last request.", f"{why}, so Cortex wrote by itself.",
    )  # fmt: skip
    before = told(came, 26 * HOUR_MS, ahead=True)
    assert before.title == "Nothing has come of any request since yesterday."


@pytest.mark.parametrize(
    ("state", "title", "until"),
    [
        (NO_KEY, "Claude needs a key.", "there is one"),
        (KEYCHAIN_SILENT, "Cortex can’t get at the key.", "it can"),
        (NO_PROJECT, "Google asks which project pays.", "one is named"),
        (
            CLAUDE_IS_OFF, "Cortex can’t ask Claude at the moment.",
            "Claude is switched off and on again",
        ),
    ],
)
def test_without_a_key_that_is_the_first_thing_to_say(state: str, title: str, until: str) -> None:
    view = told("auth_error", state=state)
    assert (view.title, view.text) == (title, f"Cortex writes by itself until {until}.")
    assert told("", state=NO_KEY, provider="vertex").title == "Claude needs a sign-in."


def test_without_room_it_says_whether_the_limit_is_reached_or_nobody_can_tell() -> None:
    full = told(room=Verdict(False, "enough"), ahead=True)
    assert (full.title, full.text) == (
        "Claude is at its limit.", "Cortex writes by itself until there is room again.",
    )  # fmt: skip
    alone = told(room=Verdict(False, "out of touch"), ahead=True)
    assert alone.title == "Your other Macs can’t be reached."
    assert "until it can tell what is left" in alone.text


def test_a_mac_that_has_not_been_told_its_share_of_the_limit_makes_no_words_of_it() -> None:
    """That is so in any pause, and for a moment wherever somebody sits down."""

    for how in ({"ahead": True}, {"came": "busy"}, {}):
        assert told(room=Verdict(False, "not yet"), **how) == told(**how)


@pytest.mark.parametrize(
    ("spent", "limit", "says"),
    [
        (0, 1_500_000, "In any 24 hours. Nothing was spent."),
        (3_000, 1_500_000, "In any 24 hours. Less than a cent was spent."),
        (420_000, 1_500_000, "In any 24 hours. $0.42 was spent."),
        (0, None, "Nothing was spent in the last 24 hours."),
        (12_500_000, None, "$12.50 was spent in the last 24 hours."),
    ],
)
def test_beside_the_limit_stands_how_much_of_it_is_gone(
    spent: int, limit: int | None, says: str
) -> None:
    assert told(spent=spent, limit=limit).limit == says
