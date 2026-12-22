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

_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)


class Malformed(ValueError):
    """Not a letter anyone here would have written."""


def pack(message: dict[str, Any]) -> str:
    return json.dumps(message, sort_keys=True, separators=(",", ":"), allow_nan=False)


def unpack(text: str) -> dict[str, Any]:
    if len(text) > MAX_FRAME_CHARS or not text.isascii():
        raise Malformed("too long, or not plain")
    try:
        message = json.loads(
            text, parse_int=_whole, parse_float=_refuse, parse_constant=_refuse
        )
    except Malformed:
        raise
    except (ValueError, RecursionError) as error:
        raise Malformed("not JSON") from error
    if not isinstance(message, dict) or pack(message) != text:
        raise Malformed("not in the one agreed form")
    return message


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
