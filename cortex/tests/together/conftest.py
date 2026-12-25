"""Who is needed for these tests, and that nobody is left behind."""

from __future__ import annotations

import asyncio
import os
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from cortex.tests.support.claude import Server
from cortex.tests.together.beside import missing
from cortex.tests.together.whole import Whole
from cortex.tests.unit.desktop.conftest import (
    qt,  # noqa: F401 - what goes wrong in a window of the app
)

Begin = Callable[..., Whole]


@pytest.fixture(scope="session", autouse=True)
def everything_is_built() -> None:
    """Whoever works on the daemon alone has built no extension, or has built one long ago. So these run
    only where ``make together`` has built everything a moment before."""

    if not os.environ.get("CORTEX_TOGETHER"):
        pytest.skip("`make together` builds what these need, and runs them")
    assert (absent := missing()) == [], f"`make together` has not built {', '.join(absent)}"


@pytest.fixture
def begin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Begin]:
    there: list[Whole] = []

    def begin(*about: object, **more: object) -> Whole:
        there.append(Whole(tmp_path, monkeypatch, *about, **more))  # type: ignore[arg-type]
        return there[-1]

    yield begin
    for whole in there:
        whole.ends()


@pytest.fixture
def claude() -> Iterator[Server]:
    """In place of Anthropic, in a thread of its own."""

    loop, server = asyncio.SelectorEventLoop(), Server()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    asyncio.run_coroutine_threadsafe(server.__aenter__(), loop).result(5)
    yield server
    asyncio.run_coroutine_threadsafe(server.__aexit__(), loop).result(5)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()
