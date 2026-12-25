"""One name for everything that follows from one request.

Whoever asks something may give it a name, or it is given one. Every line that is written
to the log until it is answered carries that name, and so does the answer.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_NOW: ContextVar[str | None] = ContextVar("cortex_correlation_id", default=None)


def new_correlation_id() -> str:
    """For example ``cid_3f9a1b2c8d0e``."""

    return "cid_" + secrets.token_hex(6)


def get_correlation_id() -> str | None:
    """The name of the request that is being answered now, if there is one."""

    return _NOW.get()


@contextmanager
def correlation_scope(name: str | None = None) -> Iterator[str]:
    """Whatever happens inside belongs to the request of this name, or of a new one."""

    name = name or new_correlation_id()
    before = _NOW.set(name)
    try:
        yield name
    finally:
        _NOW.reset(before)


__all__ = ["correlation_scope", "get_correlation_id", "new_correlation_id"]
