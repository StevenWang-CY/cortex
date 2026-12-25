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
from cortex.services.llm_engine.client import CLAUDE_IS_OFF, PlannerError
from cortex.services.llm_engine.standing import Ahead
from cortex.tests.support.claude import AGREED, FACTS, Paper
from cortex.tests.support.limits import Limits
from cortex.tests.support.planner import PlayedPlanner
from cortex.tests.support.shelf import Shelf


class World:
    def __init__(self) -> None:
        self.config = LLMConfig()
        self.may_go_on = threading.Event()
        self.may_go_on.set()
        self.built: list[PlayedPlanner] = []
        self.fails = False
        self.changes = 0
        self.tasks: list[asyncio.Task[object]] = []
        clock = FakeClock()
        self.claude = Claude(
            lambda: self.config.model_copy(deep=True), clock, Limits(clock), self.spawn,
            store=Shelf(), book=Paper(), code=lambda: False, ahead=Ahead(lambda: None, lambda: ""),
            changed=lambda: self.hear(), build=self.build,
        )  # fmt: skip

    def hear(self) -> None:
        self.changes += 1

    def spawn(self, work: Coroutine[Any, Any, object], name: str) -> asyncio.Task[object]:
        self.tasks.append(asyncio.create_task(work, name=name))
        return self.tasks[-1]

    def build(self, config: LLMConfig, **how: Any) -> PlayedPlanner:
        """It asks the Keychain, and takes as long as the test wants."""

        self.may_go_on.wait(5)
        if self.fails:
            raise OSError("the keychain is locked")
        self.built.append(PlayedPlanner(state=f"through {config.provider}")(heard=how["heard"]))
        return self.built[-1]

    def switch_on(self, through: str = "bedrock") -> None:
        self.config = LLMConfig(provider=through, privacy=AGREED)  # type: ignore[arg-type]
        self.claude.choose()

    def switch_off(self) -> None:
        self.config = LLMConfig(privacy=LLMPrivacyConfig())
        self.claude.choose()

    async def state(self) -> str:
        await self.claude.ready()
        return self.claude.state


async def test_until_somebody_wants_it_nothing_is_built() -> None:
    world = World()
    world.claude.choose()
    assert (world.claude.state, world.tasks) == (CLAUDE_IS_OFF, [])
    nothing = world.claude.prepare(FACTS, None)
    for ask in (world.claude.send, world.claude.send_unread):
        with pytest.raises(PlannerError) as error:
            await ask(nothing)
        assert (error.value.reason, error.value.went) == (CLAUDE_IS_OFF, False)


async def test_nobody_waits_for_it_but_whoever_wants_to_ask() -> None:
    world = World()
    world.may_go_on.clear()
    world.switch_on()
    assert world.claude.state == CLAUDE_IS_OFF, "that came back at once"
    asking = asyncio.create_task(world.state())
    await asyncio.sleep(0.02)
    assert not asking.done() and world.changes == 0
    world.may_go_on.set()
    assert await asking == "through bedrock"
    assert world.changes == 1, "whoever shows how it stands hears that it is there"


async def test_what_was_chosen_last_counts_however_long_the_first_takes() -> None:
    world = World()
    world.may_go_on.clear()
    world.switch_on("bedrock")
    await asyncio.sleep(0.01)
    world.switch_on("vertex")
    world.may_go_on.set()
    assert await world.state() == "through vertex"
    await asyncio.gather(*world.tasks)
    assert world.claude.state == "through vertex"


async def test_whoever_switches_it_off_meanwhile_has_switched_it_off() -> None:
    world = World()
    world.may_go_on.clear()
    world.switch_on()
    await asyncio.sleep(0.01)
    world.switch_off()
    world.may_go_on.set()
    await asyncio.gather(*world.tasks)
    assert world.claude.state == CLAUDE_IS_OFF


async def test_whoever_is_replaced_ends_and_so_does_the_last_one() -> None:
    """What is on its way is broken off then, and paid for."""

    world = World()
    world.switch_on()
    await world.claude.ready()
    world.switch_on("direct")
    await world.claude.ready()
    await asyncio.gather(*world.tasks)
    assert [one.closed for one in world.built] == [1, 0]
    await world.claude.close()
    assert [one.closed for one in world.built] == [1, 1]


async def test_what_nobody_has_read_can_be_broken_off() -> None:
    world = World()
    world.claude.break_off()
    world.switch_on()
    await world.claude.ready()
    world.claude.break_off()
    assert [one.broken_off for one in world.built] == [1]


async def test_a_new_key_is_used_and_asked_about_by_the_one_that_is_there() -> None:
    world = World()
    await world.claude.use_new_key()
    world.may_go_on.clear()
    world.switch_on()
    using = asyncio.create_task(world.claude.use_new_key())
    await asyncio.sleep(0.01)
    world.may_go_on.set()
    await using
    [planner] = world.built
    assert world.claude.last.came == "", "it says nothing about that"
    planner.says_about_the_key = "auth_error"
    await world.claude.use_new_key()
    assert world.claude.last.came == "auth_error"
    # Somebody pastes another one. Until there is an answer, nothing is said of the first any more.
    told: list[str] = []
    world.hear = lambda: told.append(world.claude.last.came)  # type: ignore[method-assign]
    planner.says_about_the_key = "works"
    await world.claude.use_new_key()
    assert told == ["", "works"]


async def test_whoever_switches_it_off_and_on_again_hears_nothing_of_before() -> None:
    world = World()
    world.switch_on()
    await world.claude.ready()
    world.built[0].heard("auth_error")
    world.switch_off()
    assert world.claude.last.came == ""
    world.switch_on()
    await world.claude.ready()
    assert world.claude.last.came == ""


async def test_what_the_one_before_heard_is_not_said_about_this_one() -> None:
    world = World()
    world.switch_on("bedrock")
    await world.claude.ready()
    before = world.built[0]
    before.heard("works")
    assert world.claude.last.came == "works"
    world.switch_on("direct")
    before.heard("auth_error")
    assert world.claude.last.came == ""


async def test_if_it_cannot_be_built_cortex_goes_on_without(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = World()
    world.fails = True
    world.switch_on()
    assert await world.state() == CLAUDE_IS_OFF
    assert "OSError" in caplog.text and "keychain is locked" not in caplog.text
    world.fails = False
    world.switch_on()
    assert await world.state() == "through bedrock"


def test_the_library_of_claude_is_not_loaded_as_long_as_it_is_off() -> None:
    import subprocess
    import sys

    code = "import sys; import cortex.services.claude; print('anthropic' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "False", done.stderr
