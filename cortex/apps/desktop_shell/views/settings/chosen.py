"""What there is to choose, and what this window notes of it between two starts of the app. No Qt."""

from __future__ import annotations

import json
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field, fields
from typing import Any, Final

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
    breaks: bool = False
    break_after_minutes: int = 50
    keyboard_and_mouse: bool = True
    claude: bool = False
    claude_terms: str = ""
    claude_through: str = "direct"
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
    return (
        {name: value for name, value in holds.items() if _fits(name, value)},
        {name: value for name, value in waiting.items() if _fits(name, value)},
    )


def same(one: Any, other: Any) -> bool:
    """Whether two values mean the same: JSON knows no tuples, and names have no order."""

    return _plain(one) == _plain(other)


def _plain(value: Any) -> str:
    if isinstance(value, list | tuple) and all(isinstance(name, str) for name in value):
        value = sorted(value)
    return json.dumps(value, sort_keys=True)


def _fits(name: str, value: Any) -> bool:
    """Whether something that was noted can be this setting at all."""

    if name not in NAMES:
        return False
    usual = getattr(Chosen(), name)
    if value is None:
        return name in ("suggestions_an_hour", "dollars_a_day", "new_tab_page")
    if usual is None or isinstance(usual, bool) or isinstance(value, bool):
        return isinstance(value, bool) and (usual is None or isinstance(usual, bool))
    if isinstance(usual, int | float):
        return isinstance(value, int | float)
    return isinstance(value, list if isinstance(usual, tuple) else dict if isinstance(usual, Mapping) else str)


__all__ = ["NAMES", "Chosen", "Kept", "note", "recall", "same"]
