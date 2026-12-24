"""Claude is asked in the way that was chosen last, and nobody waits for it who does not ask."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig
from cortex.services.claude import Claude
from cortex.services.llm_engine import NoPlanner
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner


class Built(PrivacyAwarePlanner):
    def __init__(self, config: LLMConfig) -> None:
        super().__init__(config, None)
        self.reloads = 0
        self.forgotten = 0
        self.broken_off = 0
        self.ended = False

    def reload_credentials(self) -> bool:
        self.reloads += 1
        return True

    def clear_previews(self) -> None:
        self.forgotten += 1

    def break_off(self) -> None:
        self.broken_off += 1

    async def close(self) -> None:
        self.ended = True

    @property
    def transport_state(self) -> str:
        return f"ready through {self.config.provider}"


class World:
    def __init__(self) -> None:
        self.config = LLMConfig()
        self.may_go_on = threading.Event()
        self.may_go_on.set()
        self.built: list[Built] = []
        self.fails = False
        self.tasks: list[asyncio.Task[object]] = []
        self.claude = Claude(
            lambda: self.config.model_copy(deep=True), FakeClock(), None, self.spawn,
            book=None, ahead=None, build=self.build,
        )  # type: ignore[arg-type]  # fmt: skip

    def spawn(self, work: Coroutine[Any, Any, object], name: str) -> asyncio.Task[object]:
        self.tasks.append(asyncio.create_task(work, name=name))
        return self.tasks[-1]

    def build(self, config: LLMConfig, **_: Any) -> Built:
        """It asks the keychain, and takes as long as the test wants."""

        self.may_go_on.wait(5)
        if self.fails:
            raise OSError("the keychain is locked")
        self.built.append(Built(config))
        return self.built[-1]

    def switch_on(self, through: str = "bedrock") -> None:
        self.config.provider = through  # type: ignore[assignment]
        self.config.privacy = LLMPrivacyConfig(
            planner_mode="external_redacted", external_context_enabled=True,
            consent_revision="context-disclosure-v1",
        )  # fmt: skip
        self.claude.choose()

    def switch_off(self) -> None:
        self.config.privacy = LLMPrivacyConfig()
        self.claude.choose()


async def test_until_somebody_wants_it_nothing_is_built() -> None:
    world = World()
    world.claude.choose()
    assert isinstance(world.claude.client, NoPlanner) and not world.tasks
    assert await world.claude.state() == "claude_is_off"


async def test_nobody_waits_for_it_but_whoever_wants_to_ask() -> None:
    world = World()
    world.may_go_on.clear()
    world.switch_on()
    assert isinstance(world.claude.client, NoPlanner), "that came back at once"
    asking = asyncio.create_task(world.claude.state())
    await asyncio.sleep(0.02)
    assert not asking.done()
    world.may_go_on.set()
    assert await asking == "ready through bedrock"


async def test_what_was_chosen_last_counts_however_long_the_first_takes() -> None:
    world = World()
    world.may_go_on.clear()
    world.switch_on("bedrock")
    await asyncio.sleep(0.01)
    world.switch_on("vertex")
    world.may_go_on.set()
    assert await world.claude.state() == "ready through vertex"
    await asyncio.gather(*world.tasks)
    assert world.claude.client.transport_state == "ready through vertex"


async def test_whoever_switches_it_off_meanwhile_has_switched_it_off() -> None:
    world = World()
    world.may_go_on.clear()
    world.switch_on()
    await asyncio.sleep(0.01)
    world.switch_off()
    world.may_go_on.set()
    await asyncio.gather(*world.tasks)
    assert isinstance(world.claude.client, NoPlanner)


async def test_what_was_only_prepared_is_forgotten_with_every_change() -> None:
    world = World()
    world.switch_on()
    first = await world.claude.ready()
    assert isinstance(first, Built)
    world.switch_on("direct")
    assert first.forgotten == 1 and await world.claude.ready() is not first


async def test_whoever_is_replaced_ends_and_so_does_the_last_one() -> None:
    """What is on its way is broken off then, and paid for."""

    world = World()
    world.switch_on()
    await world.claude.ready()
    world.switch_on("direct")
    await world.claude.ready()
    await asyncio.gather(*world.tasks)
    assert [one.ended for one in world.built] == [True, False]
    await world.claude.close()
    assert [one.ended for one in world.built] == [True, True]


async def test_what_nobody_has_read_can_be_broken_off() -> None:
    world = World()
    world.claude.break_off()
    world.switch_on()
    await world.claude.ready()
    world.claude.break_off()
    assert [one.broken_off for one in world.built] == [1]


async def test_a_new_key_is_used_by_the_one_that_is_there() -> None:
    world = World()
    await world.claude.use_new_key()
    world.may_go_on.clear()
    world.switch_on()
    using = asyncio.create_task(world.claude.use_new_key())
    await asyncio.sleep(0.01)
    world.may_go_on.set()
    await using
    assert [one.reloads for one in world.built] == [1]


async def test_if_it_cannot_be_built_cortex_goes_on_without(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = World()
    world.fails = True
    world.switch_on()
    assert await world.claude.state() == "claude_is_off"
    assert "OSError" in caplog.text and "keychain is locked" not in caplog.text
    world.fails = False
    world.switch_on()
    assert await world.claude.state() == "ready through bedrock"


def test_the_library_of_claude_is_not_loaded_as_long_as_it_is_off() -> None:
    import subprocess
    import sys

    code = "import sys; import cortex.services.claude; print('anthropic' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "False", done.stderr
