"""Letters between a Mac and the relay: one JSON object per frame, one way to write it.

Two programs in two languages read these frames. Wherever JSON leaves room for
interpretation they would sooner or later disagree, so there is no room: a
frame counts only if writing it again gives exactly the same characters. That
settles the order of keys, spaces, ``1.0`` against ``1``, numbers too large for
JavaScript, repeated keys and half a surrogate pair, all with one comparison.
"""

from __future__ import annotations

import json
import re
from typing import Any

MAX_FRAME_CHARS = 1024 * 1024
MAX_WHOLE = (1 << 53) - 1
"""The largest whole number JavaScript holds exactly. There are no fractions."""

MAX_TOKEN = 1 << 52
"""Half of what a letter can hold, so that there is always a next one."""

MAX_DEPTH = 16
"""No letter nests deeper than half of this. How deep a parser can go differs
between languages and even between versions of one, so it is not left to them."""

_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)
_BRACKETS = re.compile(r'"(?:[^"\\]|\\.)*+"?|[\[{]|[\]}]', re.DOTALL)
"""Strings and brackets. The closing quote is optional so that a string without
one is read once, to the end, instead of again from each quote inside it."""


class Malformed(ValueError):
    """Not a letter anyone here would have written."""


class Refused(Exception):
    """A letter that breaks a rule. Its sender is told ``why``, and what ``more`` helps."""

    def __init__(self, why: str, **more: Any) -> None:
        super().__init__(why)
        self.why = why
        self.more = more


def pack(message: dict[str, Any]) -> str:
    return json.dumps(message, sort_keys=True, separators=(",", ":"), allow_nan=False)


def unpack(text: str) -> dict[str, Any]:
    if len(text) > MAX_FRAME_CHARS or not text.isascii():
        raise Malformed("too long, or not plain")
    if _depth(text) > MAX_DEPTH:
        raise Malformed("too deeply nested")
    try:
        message = json.loads(
            text, parse_int=_whole, parse_float=_refuse, parse_constant=_refuse
        )
    except Malformed:
        raise
    except ValueError as error:
        raise Malformed("not JSON") from error
    if not isinstance(message, dict) or pack(message) != text:
        raise Malformed("not in the one agreed form")
    return message


def _depth(text: str) -> int:
    """How deeply brackets nest, not counting any inside strings."""

    depth = deepest = 0
    for found in _BRACKETS.finditer(text):
        bracket = found.group()
        if bracket in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif bracket in "]}":
            depth -= 1
    return deepest


def _whole(digits: str) -> int:
    value = int(digits) if len(digits) < 18 else MAX_WHOLE + 1
    if abs(value) > MAX_WHOLE:
        raise Malformed("a number too large to agree on")
    return value


def _refuse(digits: str) -> Any:
    raise Malformed("only whole numbers")


def is_id(value: object) -> bool:
    """Names of links, Macs and mailboxes: 128 random bits as 32 hex digits."""

    return isinstance(value, str) and _ID.fullmatch(value) is not None


def is_digest(value: object) -> bool:
    """A SHA-256 fingerprint as 64 hex digits."""

    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None
