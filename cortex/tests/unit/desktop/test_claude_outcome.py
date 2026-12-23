"""What is said of a request that has no answer: it went, it did not go, or nobody can tell."""

from __future__ import annotations

from typing import Any
from urllib.error import URLError

import pytest

from cortex.apps.desktop_shell.context_privacy_controller import ContextPrivacyController
from cortex.apps.desktop_shell.views.claude.outcome import (
    NO_ANSWER,
    answer_in,
    proves_whose_it_is,
    what_happened,
    why_nothing,
)
from cortex.scripts.desktop_scenes.claude import answer
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.anthropic_planner import _TERMINAL
from cortex.services.llm_engine.client import (
    TRANSPORT_CREDENTIALS_MISSING,
    TRANSPORT_DISABLED,
    TRANSPORT_KEYCHAIN_SILENT,
    TRANSPORT_PROJECT_MISSING,
)
from cortex.tests.support.claude import NEVER, Desk, Reply, Server, message, refused, text

WENT, STAYED, WHO_KNOWS = (
    "It went, and nothing came of it.", "It did not go.", "Cortex can’t tell if it went.",
)


# -- whether it went --------------------------------------------------------


@pytest.mark.parametrize(("replies", "dollars", "title"), [
    ([Reply(message(text("not json")))] * 2, 20, WENT),
    ([Reply(message(stopped="refusal"))], 20, WENT),
    ([Reply(message(stopped="max_tokens"))], 20, WENT),
    ([Reply(message(stopped="model_context_window_exceeded"))], 20, WENT),
    ([Reply(refused("authentication_error"), 401)], 20, WENT),
    ([Reply(refused("not_found_error"), 404)], 20, WENT),
    ([Reply(refused("invalid_request_error"), 400)], 20, WENT),
    ([Reply(refused("rate_limit_error"), 429)] * 2, 20, WENT),
    ([Reply(refused("billing_error"), 402)], 20, WENT),
    ([Reply(refused("api_error"), 500)] * 2, 20, WENT),
    ([Reply(cut=True)] * 2, 20, WENT),
    ([], 0, STAYED),
])
async def test_what_is_said_holds_for_what_the_planner_has_done(
    monkeypatch: pytest.MonkeyPatch, replies: list[Reply], dollars: float, title: str
) -> None:
    """This is the real one, with its attempts and its account, and a provider that is played."""

    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.0, 0.0))
    async with Server(*replies) as provider:
        error = await Desk(monkeypatch, provider, dollars=dollars).fails()
        left = len(provider.seen)
    assert left == len(replies)
    assert what_happened(error.reason, error.went).title == title
    from_the_reason_alone = what_happened(error.reason)
    assert from_the_reason_alone.title == title
    assert from_the_reason_alone.text != what_happened("something newer").text, "it has words of its own"


async def test_one_that_took_too_long_may_have_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    async with Server(NEVER) as provider:
        error = await Desk(monkeypatch, provider).fails(within=0.5)
        assert len(provider.seen) == 1
    assert what_happened(error.reason).title == WHO_KNOWS
    assert what_happened(error.reason, error.went).title == WENT


async def test_one_that_reached_nobody_did_not_go(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.0, 0.0))
    async with Server() as provider:
        desk = Desk(monkeypatch, provider)
    error = await desk.fails()
    assert what_happened(error.reason).title == what_happened(error.reason, error.went).title == STAYED


def test_if_cortex_says_whether_it_went_that_is_what_holds() -> None:
    for reason in ("budget_reached", "out_of_time", "invalid_response", "something newer", ""):
        assert what_happened(reason, went=True).title == WENT
        assert what_happened(reason, went=False).title == STAYED
    assert what_happened("budget_reached", went=True).text.startswith("There was no room for it below your limit")


def test_what_came_back_unreadable_has_gone() -> None:
    told = what_happened("invalid_response")
    assert told.title == WENT
    assert told.text.startswith("It came back unreadable, and nothing was done with it.")


BEFORE = {
    "claude_is_off": False, TRANSPORT_DISABLED: False, TRANSPORT_CREDENTIALS_MISSING: False,
    TRANSPORT_KEYCHAIN_SILENT: False, TRANSPORT_PROJECT_MISSING: False, "budget_reached": False,
    "budget_unaccountable": False, "no_connection": True, "context_preview_expired": True,
    "context_preview_missing_or_replayed": True, "context_preview_confirmation_invalid": True,
}
AFTERWARDS = {
    **dict.fromkeys(_TERMINAL.values(), False), "auth_error": False, "account_limit": False,
    "model_unavailable": False, "bad_request": False, "no_step": False, "no_answer": True, "busy": True,
    "server_error": True, "invalid_response": True,
}
EITHER = {"broken_off": True, "out_of_time": True, "failed": True}
"""Every reason in ``llm_engine/client.py``, and whether something else may come of it if the same
is sent once more. Nobody is sent round in circles."""


@pytest.mark.parametrize(("title", "reasons"), [(STAYED, BEFORE), (WENT, AFTERWARDS), (WHO_KNOWS, EITHER)])
def test_every_reason_is_said_in_words(title: str, reasons: dict[str, bool]) -> None:
    unknown = what_happened("something newer")
    assert unknown.title == WHO_KNOWS
    for reason, again in reasons.items():
        told = what_happened(reason)
        assert (told.title, told.again) == (title, again), reason
        assert told.text.endswith("Each request can be sent once, so this one is used up.")
        assert "_" not in told.text and reason not in told.text, "no codes"
        assert told.text != unknown.text, f"{reason} has no words of its own"


@pytest.mark.parametrize(("reason", "said"), [
    (TRANSPORT_DISABLED, "Claude is switched off."),
    ("claude_is_off", "Claude is switched off."),
    (TRANSPORT_CREDENTIALS_MISSING, "Claude needs a key or a sign-in first."),
    (TRANSPORT_KEYCHAIN_SILENT, "The Keychain does not say whether there is a key. Unlock it first."),
    (TRANSPORT_PROJECT_MISSING, "Google asks which project pays, and this Mac names none."),
    ("Cortex is paused", "Cortex is paused, so it does not know what is in front of you."),
    ("redacted outbound prompt exceeds the hard privacy bound", "Leave something out."),
])
def test_why_there_is_nothing_to_read_is_said_in_words(reason: str, said: str) -> None:
    assert why_nothing(reason).endswith(said)


def test_the_words_of_whoever_carries_a_request_are_understood() -> None:
    """``ContextPrivacyController`` gives its reasons as sentences."""

    def said(operation: str, error: Exception) -> str:
        return ContextPrivacyController._friendly_error(operation, error)

    assert why_nothing(said("preview", URLError("connection refused"))) == "Cortex isn’t running on this Mac."
    assert why_nothing(said("preview", TimeoutError())) == NO_ANSWER
    for error in (URLError("reset"), TimeoutError(), ValueError()):
        assert what_happened(said("confirm", error)).title == WHO_KNOWS


# -- the answer -------------------------------------------------------------


def suggesting(target: str, kind: str = "open_url") -> dict[str, Any]:
    payload = answer()
    payload["plan"]["suggested_actions"][0].update(action_type=kind, label="the Python docs", target=target)
    return payload


def test_an_address_is_shown_by_its_real_name() -> None:
    """Whatever the answer calls it."""

    evil = answer_in(suggesting("https://docs.python.org.evil.example/3/"))
    assert (evil.step, evil.where) == ("the Python docs", "docs.python.org.evil.example")
    payload = answer()
    payload["plan"]["suggested_actions"] = []
    assert (answer_in(payload).step, answer_in(payload).where) == ("re.match in the Python docs", "")


@pytest.mark.parametrize(("address", "proves"), [
    ("https://docs.python.org/3/library/re.html#re.match", True),
    ("http://docs.python.org/3/", False), ("file:///etc/passwd", False), ("javascript:alert(1)", False),
    ("https://docs.python.org@evil.example/", False), ("https://", False), ("https://[", False), ("", False),
])
def test_only_a_page_that_proves_whose_it_is_can_be_opened(address: str, proves: bool) -> None:
    assert proves_whose_it_is(address) is proves


def test_what_is_no_page_cannot_be_opened_from_here() -> None:
    """It is a suggestion in words. Nothing on this Mac is changed by it."""

    found = answer_in(suggesting("the third tab", "highlight_tab"))
    assert found.address == "" and found.where == "a tab"
