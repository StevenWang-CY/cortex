"""The page for whoever writes a client. Its tables are compared by ``generated --check``."""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import get_args

import pytest

from cortex.libs.config.ports import WEBSOCKET_PORT
from cortex.libs.schemas.native_messaging import NativeMessage
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.scripts import sync_interfaces
from cortex.tests.support.daemon import running

PAGE = Path(__file__).resolve().parents[3] / "docs" / "interfaces.md"


async def test_the_smallest_client_prints_how_the_day_stands(tmp_path: Path) -> None:
    (program,) = re.findall(r"```python\n(.*?)```", PAGE.read_text(), re.DOTALL)
    assert str(WEBSOCKET_PORT) in program
    async with running(tmp_path) as daemon:
        here = program.replace(str(WEBSOCKET_PORT), str(daemon.config.api.ws_port))
        client = await asyncio.create_subprocess_exec(
            sys.executable, "-u", "-c", here, stdout=asyncio.subprocess.PIPE
        )
        assert client.stdout is not None
        try:
            async with asyncio.timeout(20):
                said = await client.stdout.readline()
        finally:
            client.kill()
            await client.wait()
    assert said.decode().strip() == "What are you working on? Your day will draw itself here."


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
