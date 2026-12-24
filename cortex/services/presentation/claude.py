"""How it stands with Claude, in words, for its page in Settings.

The first line says what is so, and not what was chosen. If the last request came to nothing, that is
what somebody has to hear there, also if nobody had read it and Cortex has written by itself since.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from cortex.libs.llm.models import MODELS
from cortex.libs.llm.providers import Route
from cortex.libs.ports.spending import MICROS, Spent, Verdict
from cortex.libs.schemas.views import ClaudeView
from cortex.services.llm_engine.client import (
    CLAUDE_IS_OFF,
    KEYCHAIN_SILENT,
    NO_KEY,
    NO_PROJECT,
    READY,
)
from cortex.services.llm_engine.last_word import LastWord
from cortex.services.presentation.words import Calendar

OFF: Final = (
    "Cortex writes its suggestions itself.",
    "With a key of yours it can ask Claude about an error or a hard problem.",
)
"""While it is switched off."""
ASKED_WHEN_WANTED: Final = (
    "Claude is asked when you want it.",
    "“Ask Claude” is on the card about an error or a hard problem.",
)
GOES_AHEAD: Final = (
    "Claude is asked beforehand.",
    "Cortex asks about an error or a hard problem, and waits eight seconds.",
)

_MISSING: Final[Mapping[str, tuple[str, str]]] = MappingProxyType(
    {
        CLAUDE_IS_OFF: (
            "Cortex can’t ask Claude at the moment.", "Claude is switched off and on again",
        ),
        KEYCHAIN_SILENT: ("Cortex can’t get at the key.", "it can"),
        NO_KEY: ("Claude needs a {opener}.", "there is one"),
        NO_PROJECT: ("Google asks which project pays.", "one is named"),
    }
)  # fmt: skip
"""Why nobody can be asked although Claude is switched on, and until when. If it is off all the same,
something has gone wrong while Cortex wanted to begin."""
_STAYS: Final[Mapping[str, tuple[str, str]]] = MappingProxyType(
    {
        "auth_error": ("{name} does not take the {opener}.", "there is another one"),
        "workspace_missing": (
            "The key is for a whole organization.", "there is one for a single workspace",
        ),
        "account_limit": ("The account at {name} is at its limit.", "there is room again"),
        "model_unavailable": ("The {opener} gives no access to {model}.", "it does"),
        "retention_too_short": (
            "The account at {name} does not allow {model}.", "it lets a request be kept for 30 days",
        ),
        "bad_request": ("{name} has turned the last request away.", "one is taken again"),
    }
)  # fmt: skip
"""What is so, and until when Cortex writes by itself."""
_PASSES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "no_connection": "The other side could not be reached",
        "no_answer": "The connection broke",
        "out_of_time": "It took longer than Cortex waits",
        "busy": "There was too much to do on the other side",
        "server_error": "Something went wrong on the other side",
        "refusal": "Claude did not want to answer",
        "max_tokens_truncated": "The answer broke off in the middle",
        "invalid_response": "Nobody could read what came back",
        "unusable": "What came back could not be used",
    }
)
"""Why nothing came of it the last time. The next time that may be different."""


@dataclass(frozen=True, slots=True)
class How:
    """Everything that is known about it."""

    way: Route
    state: str
    last: LastWord
    spent: Spent
    room: Verdict
    """Whether one more request can be paid now, and why not."""
    ahead: bool
    """It is asked without showing each request first."""


def tell_claude(how: How, now: int, calendar: Calendar) -> ClaudeView:
    title, text = _first_line(how, now, calendar)
    return ClaudeView(
        through=how.way.provider.id, state=how.state, came=how.last.came, title=title, text=text,
        limit=_limit(how),
    )  # fmt: skip


def _first_line(how: How, now: int, calendar: Calendar) -> tuple[str, str]:
    provider, last = how.way.provider, how.last
    called = {
        "name": provider.name, "model": MODELS[how.way.model].name,
        "opener": "key" if provider.takes_a_key else "sign-in",
    }  # fmt: skip
    day = calendar.which_day(last.since, now)
    since = "" if day == "today" else f" since {day.removeprefix('on ')}"
    if how.state != READY:
        title, until = _MISSING.get(how.state, _MISSING[NO_KEY])
        return title.format(**called), f"Cortex writes by itself until {until}."
    if last.came in _STAYS:
        title, until = _STAYS[last.came]
        by_itself = f"has written by itself{since}, and will" if since else "writes by itself"
        return title.format(**called), f"Cortex {by_itself} until {until}."
    if how.room.refuses:
        return _no_room(how.room)
    if last.is_trouble:
        why = _PASSES.get(last.came, "Something went wrong in Cortex itself")
        title = f"Nothing has come of any request{since}." if since else "Nothing came of the last request."
        return title, f"{why}, so Cortex wrote by itself."
    return GOES_AHEAD if how.ahead else ASKED_WHEN_WANTED


def _no_room(room: Verdict) -> tuple[str, str]:
    if room.why == "out of touch":
        return "Your other Macs can’t be reached.", (
            "The limit holds for all of them, so Cortex writes by itself until it can tell what is left."
        )
    return "Claude is at its limit.", "Cortex writes by itself until there is room again."


def _limit(how: How) -> str:
    """How much of it is gone."""

    limited = "In any 24 hours. " if how.spent.limit is not None else ""
    if how.spent.micros <= 0:
        spent = "Nothing was spent."
    elif how.spent.micros < MICROS / 100:
        spent = "Less than a cent was spent."
    else:
        spent = f"${how.spent.micros / MICROS:.2f} was spent."
    return f"{limited}{spent}" if limited else f"{spent[:-1]} in the last 24 hours."


__all__ = ["ASKED_WHEN_WANTED", "GOES_AHEAD", "OFF", "How", "tell_claude"]
