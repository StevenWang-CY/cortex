"""The name of a request, as somebody else has chosen it.

Whoever asks over HTTP or over the socket may name what they ask. The name comes back in the
answer and stands in every line of the log. So it has to look like one: anything else, such
as a line break or a megabyte, is not taken, and a new name takes its place.
"""

from __future__ import annotations

import re

MAX_CORRELATION_ID_LENGTH = 128
_LOOKS_LIKE_ONE = re.compile(rf"[A-Za-z0-9_.:-]{{1,{MAX_CORRELATION_ID_LENGTH}}}")


def sanitize_correlation_id(value: object) -> str | None:
    """The name, if it is one."""

    return value if isinstance(value, str) and _LOOKS_LIKE_ONE.fullmatch(value) else None


__all__ = ["MAX_CORRELATION_ID_LENGTH", "sanitize_correlation_id"]
