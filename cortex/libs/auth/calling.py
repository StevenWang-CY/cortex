"""Asking Cortex something over HTTP, and nobody else.

The key of this Mac is in the question. So before that goes out, whoever has picked up proves
that they know it already, on the very connection that the question then takes. What that rests
on is in :mod:`~cortex.libs.auth.greeting`. No proxy is asked, whatever is set for this Mac: it
would see the key, and knows no way to these ports.

This needs nothing but Python itself, because a browser starts the native host anew for every
question.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus
from http.client import HTTPConnection, HTTPException
from typing import Final

from cortex.libs.auth.greeting import OVER_HTTP, Call, Greeting, address

_MOST: Final = 4096
"""Bytes. A proof has less than three hundred."""


class NotCortex(ConnectionError):
    """Somebody else has picked up, or a Cortex that has another key: the one of another account.
    They have learned nothing."""


def ask(
    host: str, port: int, method: str, path: str, *,
    key: str = "", body: bytes | None = None, within: float,
) -> tuple[int, bytes]:  # fmt: skip
    """The code of its answer, and what it says. Raises ``OSError`` if nothing comes for so many
    seconds. Whether it is Cortex is only looked at if there is a ``key`` to show."""

    shown = {"X-Cortex-Auth-Token": key} if key else {}
    with _reached(host, port, key, within) as line:
        line.request(method, path, body, {"Content-Type": "application/json", **shown})
        answer = line.getresponse()
        return answer.status, answer.read()


def is_cortex(host: str, port: int, key: str, *, within: float) -> bool:
    """Whether Cortex listens there, and has this key. Whoever listens there learns nothing."""

    try:
        with _reached(host, port, key, within):
            return bool(key)
    except OSError:
        return False


def is_older(host: str, port: int, *, within: float) -> bool:
    """Whether whoever listens there knows nothing of proofs, as every Cortex up to 0.6: that did not
    find what it was asked, or wanted the key first. Any other program may answer like that too."""

    line = HTTPConnection(host, port, timeout=within)
    try:
        line.request("GET", _question(Call()))
        return line.getresponse().status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.NOT_FOUND)
    except (OSError, HTTPException):
        return False
    finally:
        line.close()


def _question(call: Call) -> str:
    return f"/key/proof?nonce={call.nonce}"


@contextmanager
def _reached(host: str, port: int, key: str, within: float) -> Iterator[HTTPConnection]:
    line, call = HTTPConnection(host, port, timeout=within), Call()
    try:
        line.connect()
        # If it breaks after the proof it stays broken. Next time somebody else could pick up.
        line.auto_open = 0
        if key and not _has_proven(line, call, key):
            raise NotCortex("whoever has picked up does not know the key")
        yield line
    except HTTPException as error:
        raise ConnectionError(f"nobody can read that: {type(error).__name__}") from error
    finally:
        line.close()


def _has_proven(line: HTTPConnection, call: Call, key: str) -> bool:
    # A name may lead to several places. This is the one it has led to.
    at = address(*line.sock.getpeername()[:2])
    line.request("GET", _question(call))
    try:
        said = json.loads(line.getresponse().read(_MOST))
    except (ValueError, RecursionError):
        return False
    match said:
        case {"nonce": str(nonce), "listening_ms": int(listening_ms), "proof": str(proof)}:
            greeting = Greeting(OVER_HTTP, call.nonce, nonce, at, listening_ms)
            return call.has_reached_cortex(key, greeting, proof)
        case _:
            return False


__all__ = ["NotCortex", "ask", "is_cortex", "is_older"]
