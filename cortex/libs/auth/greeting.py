"""How two programs of this Mac show each other that both know its key, and neither says it.

A port belongs to the Mac and not to an account. While Cortex does not run, a program of another
account can listen in its place, and whoever showed the key there would have given it away. So
nobody does. Each side makes up a number that nobody could know before, and proves with an HMAC
that it has the key. Cortex goes first: to somebody who cannot prove it nothing more is said.

Everything that a proof is good for stands in the text it is made over, so it is good for nothing
else:

*   **Which side has made it.** Nobody can send a proof back to where it came from.
*   **Both numbers.** It counts for one greeting, and never again.
*   **The version** of the protocol. Nobody can talk the two into an older one.
*   **Where Cortex listens, and for how long already.** Somebody in its place could hand every word
    on to the real Cortex, and bring back every proof. But only one program can listen at an
    address. So if Cortex has been at the very one that was called since before it was called, the
    call has reached Cortex and nobody else.

``cortex/apps/shared/src/wire/greeting.ts`` is the other end of it, and ``contracts/greeting.json``
has examples that both work out alike.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Final, Literal

Side = Literal["cortex", "client"]

NONCE: Final = r"^[0-9a-f]{64}$"
"""What a number looks like: 32 bytes. A proof has the same form."""
OVER_HTTP: Final = "http"
"""Stands where the version does if somebody only wants to know whom they have reached. Over HTTP
a client shows the key itself after that, and proves nothing."""


def new_nonce() -> str:
    return secrets.token_hex(32)


def address(host: str, port: int) -> str:
    """As it stands in the text, and in the address of a page."""

    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


@dataclass(frozen=True, slots=True)
class Greeting:
    """What both sides know once Cortex has answered."""

    version: str
    client_nonce: str
    cortex_nonce: str
    at: str
    """Where Cortex listens: ``127.0.0.1:9473``."""
    listening_ms: int
    """For how long it had listened there when it answered."""

    def text(self, side: Side) -> str:
        """What a proof is made over. Each part is a line of its own, and nobody proves a text with
        more lines or fewer, so no part can be taken for another one."""

        return "\n".join(
            ("cortex greeting", side, self.version, self.client_nonce, self.cortex_nonce,
             self.at, str(self.listening_ms))
        )  # fmt: skip

    def proof(self, key: str, side: Side) -> str:
        return hmac.new(key.encode(), self.text(side).encode(), hashlib.sha256).hexdigest()

    def is_proven(self, key: str, side: Side, proof: str) -> bool:
        """How long this takes tells nobody how much of the proof was right."""

        return hmac.compare_digest(self.proof(key, side).encode(), proof.encode())


class Call:
    """Somebody is about to call, and wants to know whether it is Cortex that picks up."""

    def __init__(self) -> None:
        self.nonce = new_nonce()
        self._began = time.monotonic_ns()

    def has_reached_cortex(self, key: str, greeting: Greeting, proof: str) -> bool:
        waited = time.monotonic_ns() - self._began
        return greeting.listening_ms * 1_000_000 >= waited and greeting.is_proven(key, "cortex", proof)


__all__ = ["NONCE", "OVER_HTTP", "Call", "Greeting", "Side", "address", "new_nonce"]
