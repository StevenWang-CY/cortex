"""What there is to choose, and what this window notes of it between two starts of the app. No Qt."""

from __future__ import annotations

import json
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field, fields
from typing import Any, Final

from pydantic import ValidationError

from cortex.libs.config.settings import US_EAST
from cortex.libs.schemas import settings as daemons
from cortex.libs.schemas.privacy import ContextSourceSelection

Kept = MutableMapping[str, Any]
_NOTE: Final = "settings"
"""Where this window keeps what the daemon said last, and what waits for it."""


@dataclass(frozen=True, slots=True)
class Chosen:
    """Everything there is to choose in a window, under the names the daemon has for it."""

    suggestions: bool = True
    suggestions_an_hour: int | None = 2
    reasons_off: tuple[str, ...] = ()
    """What Cortex is not to speak about, by the names its rules have."""
    quiet_hours: Mapping[str, tuple[tuple[int, int], ...]] = field(default_factory=dict)
    """For each day from which hour to which: ``week.py``."""
    offer_breaks: str = "now and then"
    """Or "every", after so many minutes of work, or "never"."""
    break_after_minutes: int = 50
    keyboard_and_mouse: bool = True
    """Focus and strain may be estimated: it takes no more than what these two and the front tell."""
    look_if_there: bool = False
    camera: str = ""
    """By the name macOS has for it. Nothing is the one of this Mac."""
    claude: bool = False
    claude_terms: str = ""
    claude_through: str = "direct"
    bedrock_region: str = US_EAST
    claude_kinds: Mapping[str, bool] = field(default_factory=ContextSourceSelection().model_dump)
    """What goes along with a request, unless somebody changes it there."""
    claude_ahead: Mapping[str, Any] | None = None
    """Set if Claude is asked without showing each request first. Nobody can set it here, because it
    is said to an example. With ``None`` it is taken back."""
    dollars_a_day: float | None = 1.5
    new_tab_page: bool | None = None
    verbose: bool = False


NAMES: Final = frozenset(one.name for one in fields(Chosen))


def note(kept: Kept, holds: Mapping[str, Any], waiting: Mapping[str, Any]) -> None:
    kept[_NOTE] = json.dumps({"holds": holds, "waiting": waiting})


def recall(kept: Kept) -> tuple[dict[str, Any], dict[str, Any]]:
    """What held, and what waited. Whatever makes no sense was not written by this window, and the
    daemon knows better anyway."""

    try:
        noted = json.loads(kept.get(_NOTE, "{}"))
        holds, waiting = dict(noted.get("holds", {})), dict(noted.get("waiting", {}))
    except (AttributeError, TypeError, ValueError):
        return {}, {}
    return _sensible(holds), _sensible(waiting)


def same(one: Any, other: Any) -> bool:
    """Whether two values mean the same: JSON knows no tuples, and names have no order."""

    return _plain(one) == _plain(other)


def _plain(value: Any) -> str:
    if isinstance(value, list | tuple) and all(isinstance(name, str) for name in value):
        value = sorted(value)
    return json.dumps(value, sort_keys=True)


def _sensible(noted: Mapping[str, Any]) -> dict[str, Any]:
    """What can be a setting at all, by the rules of the daemon, and in the form that it has there:
    a page must not find half a minute where it counts in whole ones."""

    found = {}
    for name in NAMES & noted.keys():
        try:
            taken = daemons.Chosen.model_validate({name: noted[name]})
        except ValidationError:
            continue
        value = taken.model_dump(mode="json")[name]
        # It takes some words and figures for a yes. Whoever has written those was not this window.
        if value == noted[name] and isinstance(value, bool) is isinstance(noted[name], bool):
            found[name] = value
    return found


__all__ = ["NAMES", "Chosen", "Kept", "note", "recall", "same"]
