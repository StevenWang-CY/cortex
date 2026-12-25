"""The page for whoever writes a client. Its tables are compared by ``generated --check``."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path
from typing import get_args

import pytest
import websockets

from cortex.libs.auth import load_or_create_token
from cortex.libs.auth.greeting import Greeting, address, new_nonce
from cortex.libs.config.ports import WEBSOCKET_PORT
from cortex.libs.schemas.native_messaging import NativeMessage
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.scripts import sync_interfaces
from cortex.tests.support.daemon import running

PAGE = Path(__file__).resolve().parents[3] / "docs" / "interfaces.md"


async def _smallest_client(port: int) -> asyncio.subprocess.Process:
    """The program on the page, letter for letter. Only that it calls this port."""

    (program,) = re.findall(r"```python\n(.*?)```", PAGE.read_text(), re.DOTALL)
    assert str(WEBSOCKET_PORT) in program
    return await asyncio.create_subprocess_exec(
        sys.executable, "-u", "-c", program.replace(str(WEBSOCKET_PORT), str(port)),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip


async def test_the_smallest_client_prints_how_the_day_stands(tmp_path: Path) -> None:
    async with running(tmp_path) as daemon:
        client = await _smallest_client(daemon.config.api.ws_port)
        assert client.stdout is not None
        try:
            async with asyncio.timeout(20):
                said = await client.stdout.readline()
        finally:
            client.kill()
            await client.communicate()
    assert said.decode().strip() == "What are you working on? Your day will draw itself here."


async def test_the_smallest_client_tells_nothing_to_somebody_else() -> None:
    """Whoever copies it from the page does the right thing."""

    key, heard = load_or_create_token(), []

    async def pretends(line: websockets.ServerConnection) -> None:
        async for said in line:
            heard.append(said)
            nonce = json.loads(said)["payload"].get("nonce", "")
            greeting = Greeting("3.0", nonce, new_nonce(), address(*line.local_address[:2]), 86_400_000)
            await line.send(json.dumps({"type": "AUTH_PROOF", "payload": {
                "nonce": greeting.cortex_nonce, "listening_ms": greeting.listening_ms,
                "proof": greeting.proof("0" * 64, "cortex"),
            }}))  # fmt: skip

    async with websockets.serve(pretends, "127.0.0.1", 0) as server:
        client = await _smallest_client(next(iter(server.sockets)).getsockname()[1])
        async with asyncio.timeout(20):
            _, trouble = await client.communicate()
    assert (client.returncode, trouble.decode().strip()) == (1, "That is not Cortex.")
    [said] = heard
    assert json.loads(said)["type"] == "AUTH" and key not in str(said)


def test_the_page_names_every_command_of_the_native_host() -> None:
    models = get_args(get_args(NativeMessage)[0])
    commands = {get_args(model.model_fields["command"].annotation)[0] for model in models}
    assert len(commands) == len(models)
    assert commands <= set(re.findall(r"^\| `(\w+)` \|", PAGE.read_text(), re.MULTILINE))


def test_a_message_that_nobody_says_is_noticed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever adds one says who hears it, or the table cannot be written."""

    heard = sync_interfaces.heard()
    monkeypatch.setattr(
        sync_interfaces, "heard", lambda: {**heard, MessageType.LOOK_VIEW: frozenset()}
    )
    with pytest.raises(ValueError, match="LOOK_VIEW"):
        sync_interfaces.directions()


def test_an_answer_that_nobody_else_hears_goes_to_whoever_asked() -> None:
    """It has a name of its own, and stands in no list of what a program hears by itself."""

    assert not sync_interfaces.heard()[MessageType.WENT_VIEW]
    assert sync_interfaces.directions()[MessageType.WENT_VIEW].split() == ["Cortex", "→", "desktop"]
