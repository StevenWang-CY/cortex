"""What came of a request, in words: Claude's answer, or why there is none.

Of a request that somebody has sent there are three things to say when no answer comes: it
did not go, it went, or nobody can tell. They are never mixed up, and "nobody can tell" is
said whenever a reason is not known here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Final
from urllib.parse import urlsplit

from cortex.libs.schemas.intervention import SuggestedAction
from cortex.libs.schemas.privacy import ContextPreviewConfirmationResponse


@dataclass(frozen=True, slots=True)
class Answer:
    """What Claude wrote. It is words, and has changed nothing."""

    headline: str
    summary: str
    step: str
    where: str
    address: str = ""
    """Of a page that can be opened."""


def answer_in(payload: Mapping[str, Any]) -> Answer:
    """Raises ``ValueError`` if it is not to be understood."""

    plan = ContextPreviewConfirmationResponse.model_validate(payload).plan
    first = plan.suggested_actions[0] if plan.suggested_actions else None
    if first is None:
        return Answer(plan.headline, plan.situation_summary, plan.primary_focus, "")
    return Answer(
        plan.headline, plan.situation_summary, first.label, _where(first),
        first.target if first.action_type == "open_url" and proves_whose_it_is(first.target) else "",
    )


def proves_whose_it_is(address: str) -> bool:
    """Whether what opens there comes from whom the address names."""

    try:
        at = urlsplit(address)
        return at.scheme == "https" and bool(at.hostname) and "@" not in at.netloc
    except ValueError:
        return False


def _where(action: SuggestedAction) -> str:
    """An address by its real name, whatever Claude calls it. Of the others, which program."""

    if action.action_type == "open_url":
        return urlsplit(action.target).hostname or "" if proves_whose_it_is(action.target) else ""
    return {
        "search_error": "a search", "highlight_tab": "a tab", "resume_last_active_file": "the editor",
    }.get(action.action_type, "")


# -- after somebody has pressed Send ----------------------------------------


@dataclass(frozen=True, slots=True)
class Trouble:
    title: str
    text: str
    again: bool = False
    """Whether something else may come of the same request if somebody tries it once more."""


_STAYED: Final = "It did not go."
_WENT: Final = "It went, and nothing came of it."
_WHO_KNOWS: Final = "Cortex can’t tell if it went."
_ANEW: Final = "Each request can be sent once, so this one is used up."
NOT_READABLE: Final = "invalid planner response"

_OFF: Final = "Claude is switched off."
_NO_KEY: Final = "Claude needs a key or a sign-in first."
_LOCKED: Final = "The Keychain does not say whether there is a key. Unlock it first."
_NO_PROJECT: Final = "Google asks which project pays, and this Mac names none."
_GONE: Final = Trouble(_STAYED, "It was no longer ready to be sent.", again=True)
_NOT_READ: Final = Trouble(
    _WENT, "It came back unreadable, and nothing was done with it.", again=True
)

_AFTERWARDS: Final[Mapping[str, Trouble]] = {
    # Before anything has left this Mac.
    "claude_is_off": Trouble(_STAYED, _OFF),
    "external_context_disabled": Trouble(_STAYED, _OFF),
    "external planning is not enabled": Trouble(_STAYED, _OFF),
    "credentials_missing": Trouble(_STAYED, _NO_KEY),
    "keychain_silent": Trouble(_STAYED, _LOCKED),
    "project_missing": Trouble(_STAYED, _NO_PROJECT),
    "context_preview_missing_or_replayed": _GONE,
    "context_preview_confirmation_invalid": _GONE,
    "context_preview_expired": Trouble(_STAYED, "Its time was over.", again=True),
    "budget_reached": Trouble(_STAYED, "There was no room for it below your limit for 24 hours."),
    "budget_unaccountable": Trouble(
        _STAYED, "Cortex can’t tell what was spent so far, so it spends nothing."
    ),
    "no_connection": Trouble(
        _STAYED, "The other side could not be reached. This Mac may be offline.", again=True
    ),
    # Afterwards.
    "no_answer": Trouble(_WENT, "The connection broke before there was an answer.", again=True),
    "auth_error": Trouble(_WENT, "The key was not accepted. Look at it in Settings, under Claude."),
    "workspace_missing": Trouble(
        _WENT, "The key is for a whole organization. Make one for a single workspace."
    ),
    "retention_too_short": Trouble(
        _WENT,
        "This model is only for accounts that let what is sent be kept for 30 days, and yours does"
        " not.",
    ),
    "account_limit": Trouble(
        _WENT, "The account behind the key has no money left, or has reached a limit of its own."
    ),
    "model_unavailable": Trouble(_WENT, "This key gives no access to the model Cortex asks."),
    "bad_request": Trouble(_WENT, "It was turned away as it was."),
    "context_window_exceeded": Trouble(_WENT, "It was too long for Claude. Leave something out."),
    "busy": Trouble(_WENT, "There is too much to do on the other side just now.", again=True),
    "server_error": Trouble(_WENT, "Something went wrong on the other side.", again=True),
    "refusal": Trouble(_WENT, "Claude did not want to answer this."),
    "max_tokens_truncated": Trouble(_WENT, "The answer broke off in the middle."),
    "invalid_response": _NOT_READ,
    NOT_READABLE: _NOT_READ,
    "no_step": Trouble(_WENT, "Claude knows nothing that would help here."),
    # Nobody knows whether it was before or afterwards.
    "broken_off": Trouble(_WHO_KNOWS, "It was broken off.", again=True),
    "out_of_time": Trouble(_WHO_KNOWS, "It took longer than Cortex waits.", again=True),
    "failed": Trouble(_WHO_KNOWS, "Something went wrong in Cortex itself.", again=True),
}
"""By the words in which Cortex gives its reasons. They stand with their meaning in
``cortex/services/llm_engine/client.py``."""


def what_happened(reason: str, went: bool | None = None) -> Trouble:
    """There is no answer from Claude. ``went``: whether a request had left this Mac. If Cortex
    does not say so, the reason has to."""

    known = _AFTERWARDS.get(reason, Trouble(_WHO_KNOWS, "There was no answer.", again=True))
    title = known.title if went is None else _WENT if went else _STAYED
    return replace(known, title=title, text=f"{known.text} {_ANEW}")


# -- when there is nothing to read ------------------------------------------

NO_ANSWER: Final = "Cortex didn’t answer. Try again in a moment."
NOT_RUNNING: Final = "Cortex isn’t running on this Mac."
UNREADABLE: Final = "Cortex prepared something that this window can’t read, so it can’t be sent."

_BEFOREHAND: Final[Mapping[str, str]] = {
    "claude_is_off": _OFF, "external_context_disabled": _OFF, "external planning is not enabled": _OFF,
    "credentials_missing": _NO_KEY, "keychain_silent": _LOCKED, "project_missing": _NO_PROJECT,
    NOT_RUNNING: NOT_RUNNING,
    "Cortex is paused": "Cortex is paused, so it does not know what is in front of you.",
    "redacted outbound prompt exceeds the hard privacy bound": (
        "That would be more than Cortex sends at once. Leave something out."
    ),
    UNREADABLE: UNREADABLE,
}


def why_nothing(reason: str) -> str:
    """Cortex has prepared no request."""

    return _BEFOREHAND.get(reason, NO_ANSWER)


__all__ = [
    "NOT_READABLE", "NOT_RUNNING", "NO_ANSWER", "UNREADABLE", "Answer", "Trouble", "answer_in",
    "proves_whose_it_is", "what_happened", "why_nothing",
]
