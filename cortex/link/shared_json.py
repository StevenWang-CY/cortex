"""``Shared`` as JSON, read strictly.

What arrives here was sealed by another of the person's own Macs, but perhaps
by a newer or older Cortex. Parts this version does not know are reported, not
guessed at; parts it knows must be well formed. So a part never changes its
form: whatever a later version wants to add gets a part of its own.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from itertools import pairwise
from typing import Any, TypeVar

from cortex.link.shared import MacInfo, Pause, Shared, Week, Written
from cortex.link.stamps import Stamp

T = TypeVar("T")

_MAX_ITEMS = 50_000
_MAX_TEXT = 2_000

PARTS = frozenset(
    {
        "pauses", "lifted", "goal", "goals", "sessions", "forgotten", "stretches",
        "marks", "spent", "revoked", "limits", "macs", "left", "cleared", "week",
    }
)
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class Unreadable(ValueError):
    """The contents do not have the shape they claim."""


def unknown_parts(value: Mapping[str, Any]) -> set[str]:
    """Parts written by a newer Cortex, to be read after an update."""

    return set(value) - PARTS


def to_json(shared: Shared) -> dict[str, Any]:
    parts: dict[str, Any] = {
        "pauses": {name: [p.kind, p.since, p.until, p.by] for name, p in shared.pauses.items()},
        "lifted": dict(shared.lifted),
        "goals": _grouped(shared.goals),
        "sessions": {name: dict(session) for name, session in shared.sessions.items()},
        "forgotten": [[first, until, at] for (first, until), at in sorted(shared.forgotten.items())],
        "stretches": _grouped(shared.stretches),
        "marks": _grouped(shared.marks),
        "spent": _grouped(shared.spent),
        "revoked": [[scope, name, at] for (scope, name), at in sorted(shared.revoked.items())],
        "limits": {name: [w.value, w.at.to_json()] for name, w in shared.limits.items()},
        "macs": {
            mac: [w.value.name, w.value.model, w.value.app, w.at.to_json()]
            for mac, w in shared.macs.items()
        },
        "left": dict(shared.left),
        "cleared": dict(shared.cleared),
    }
    if shared.goal is not None:
        parts["goal"] = [shared.goal.value, shared.goal.at.to_json()]
    if shared.week is not None:
        week = {day: [list(span) for span in spans] for day, spans in shared.week.value.items()}
        parts["week"] = [week, shared.week.at.to_json()]
    return {name: part for name, part in parts.items() if part}


def from_json(everything: Mapping[str, Any]) -> Shared:
    value = {name: part for name, part in everything.items() if name in PARTS}
    try:
        return Shared(
            pauses=_map(
                value, "pauses", lambda v: Pause(_text(v[0]), _whole(v[1]), _maybe(v[2]), _text(v[3]))
            ),
            lifted=_map(value, "lifted", _whole),
            goal=_goal(value.get("goal")),
            goals=_ungrouped(value, "goals", _text),
            week=_week(value.get("week")),
            sessions=_map(value, "sessions", _object),
            forgotten=_stretches(value.get("forgotten", [])),
            stretches=_ungrouped(value, "stretches", _whole),
            marks=_ungrouped(value, "marks", _text),
            spent=_ungrouped(value, "spent", _whole),
            revoked={
                (_text(scope), _text(name)): _whole(at)
                for scope, name, at in _items(value.get("revoked", []))
            },
            limits=_map(value, "limits", lambda v: Written(_maybe(v[0]), Stamp.from_json(v[1]))),
            macs=_map(value, "macs", _mac_info),
            left=_map(value, "left", _whole),
            cleared=_map(value, "cleared", _whole),
        )
    except Unreadable:
        raise
    except (TypeError, ValueError, KeyError, IndexError) as error:
        raise Unreadable(str(error)) from error


def _goal(value: Any) -> Written[str | None] | None:
    if value is None:
        return None
    return Written(None if value[0] is None else _text(value[0]), Stamp.from_json(value[1]))


def _week(value: Any) -> Written[Week] | None:
    if value is None:
        return None
    week, at = value
    if not isinstance(week, Mapping) or not set(week) <= set(_DAYS):
        raise Unreadable("a week has seven days, and they have names")
    return Written({day: _spans(week[day]) for day in week}, Stamp.from_json(at))


def _spans(value: Any) -> tuple[tuple[int, int], ...]:
    """In order, apart from each other, and within one day."""

    spans = tuple((_whole(begin), _whole(end)) for begin, end in _items(value))
    hours = [-1, *(hour for span in spans for hour in span)]
    if any(later <= earlier for earlier, later in pairwise(hours)) or hours[-1] > 24:
        raise Unreadable("hours of a day come one after the other, from 0 to 24")
    return spans


def _mac_info(value: Any) -> Written[MacInfo]:
    name, model, app, at = value
    return Written(MacInfo(_text(name), _text(model), _text(app)), Stamp.from_json(at))


def _stretches(value: Any) -> dict[tuple[int, int], int]:
    stretches = {(_whole(first), _whole(until)): _whole(at) for first, until, at in _items(value)}
    if any(first >= until for first, until in stretches):
        raise Unreadable("a stretch of time begins before it ends")
    return stretches


def _grouped(values: Mapping[tuple[str, int], T]) -> dict[str, list[list[Any]]]:
    """In order of time, so that the name of a Mac or of a goal is written once."""

    grouped: dict[str, list[list[Any]]] = {}
    for (name, at), value in sorted(values.items()):
        grouped.setdefault(name, []).append([at, value])
    return grouped


def _ungrouped(value: Mapping[str, Any], part: str, read: Callable[[Any], T]) -> dict[tuple[str, int], T]:
    rows: dict[tuple[str, int], T] = {}
    for name, items in _map(value, part, _items).items():
        for at, item in items:
            rows[name, _whole(at)] = read(item)
    return rows


def _items(value: Any) -> list[Any]:
    if not isinstance(value, list) or len(value) > _MAX_ITEMS:
        raise Unreadable("expected a list of reasonable length")
    return value


def _map(value: Mapping[str, Any], part: str, read: Callable[[Any], T]) -> dict[str, T]:
    items = value.get(part, {})
    if not isinstance(items, Mapping) or len(items) > _MAX_ITEMS:
        raise Unreadable(f"{part} is not a reasonable object")
    return {_text(name): read(item) for name, item in items.items()}


def _text(value: Any) -> str:
    if not isinstance(value, str) or len(value) > _MAX_TEXT:
        raise Unreadable("expected a short text")
    return value


def _whole(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise Unreadable("expected a whole number")


def _maybe(value: Any) -> int | None:
    return None if value is None else _whole(value)


def _object(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise Unreadable("expected an object")
    return dict(value)
