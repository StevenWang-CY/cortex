"""The greeting, from the side of whoever wants to be let in, and a pretended Cortex that proves
over HTTP that it knows the key."""

from __future__ import annotations

import json
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler
from typing import Any
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.client import ClientConnection

from cortex.libs.auth import load_or_create_token
from cortex.libs.auth.greeting import OVER_HTTP, Greeting, address, new_nonce
from cortex.libs.schemas.protocol import CURRENT_PROTOCOL_VERSION


def asks(nonce: str) -> dict[str, Any]:
    """What a client says first."""

    return {"nonce": nonce, "supported_protocol_versions": [CURRENT_PROTOCOL_VERSION]}


def agreed(nonce: str, said: Mapping[str, Any], at: tuple[str, int]) -> Greeting:
    """What both know once Cortex has proven itself, to whoever has reached it there."""

    version, theirs = said["selected_protocol_version"], said["nonce"]
    return Greeting(version, nonce, theirs, address(*at[:2]), said["listening_ms"])


async def greets(line: ClientConnection, key: str | None = None) -> None:
    """Both prove that they know the key. Cortex has let them in when this returns."""

    key, nonce = key or load_or_create_token(), new_nonce()
    await line.send(json.dumps({"type": "AUTH", "payload": asks(nonce)}))
    said = json.loads(await line.recv())
    assert said["type"] == "AUTH_PROOF", said
    greeting = agreed(nonce, said["payload"], line.remote_address)
    assert greeting.is_proven(key, "cortex", said["payload"]["proof"]), "it is somebody else"
    ours = {"proof": greeting.proof(key, "client")}
    await line.send(json.dumps({"type": "AUTH_PROOF", "payload": ours}))
    assert json.loads(await line.recv())["type"] == "AUTH_OK"


class KnowsTheKey(BaseHTTPRequestHandler):
    """Answers ``/key/proof`` as Cortex does, and leaves the rest to the test."""

    protocol_version = "HTTP/1.1"
    key = ""
    """Which one it knows. That of this home, unless a test says otherwise."""
    listening_ms = 86_400_000

    def do_GET(self) -> None:
        [nonce] = parse_qs(urlsplit(self.path).query)["nonce"]
        at = address(*self.connection.getsockname()[:2])
        greeting = Greeting(OVER_HTTP, nonce, new_nonce(), at, self.listening_ms)
        proof = greeting.proof(self.key or load_or_create_token(), "cortex")
        said = {"nonce": greeting.cortex_nonce, "listening_ms": self.listening_ms, "proof": proof}
        self.says(200, json.dumps(said).encode())

    def says(self, code: int, what: bytes = b"") -> None:
        self.send_response(code)
        self.send_header("Content-Length", str(len(what)))
        self.end_headers()
        self.wfile.write(what)

    def log_message(self, *_: object) -> None: ...


__all__ = ["KnowsTheKey", "agreed", "asks", "greets"]
