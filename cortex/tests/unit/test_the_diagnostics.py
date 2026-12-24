"""Diagnostics hears how Cortex is doing while somebody looks at it, and nobody else does."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from cortex.libs.schemas.realtime import StateUpdatePayload, StoreHealth
from cortex.services.diagnostics import EVERY, MOST, Diagnostics
from cortex.tests.support.clients import FakeClient, FakeClients, browser, desktop, editor
from cortex.tests.support.played_time import PlayedTime, in_played_time


class World:
    def __init__(self, time: PlayedTime) -> None:
        self.time = time
        self.window = desktop()
        self.clients = FakeClients(self.window)
        self.store = StoreHealth()
        self.diagnostics = Diagnostics(time.clock, self.clients, lambda: self.store)

    def heard(self, window: FakeClient | None = None) -> list[StateUpdatePayload]:
        return [
            StateUpdatePayload.model_validate(said)
            for said in (window or self.window).told("STATE_UPDATE")
        ]

    @property
    def happened(self) -> list[str]:
        return [one.text for one in self.diagnostics.now().happened]


def played(story: Callable[[World], Awaitable[None]]) -> Callable[[], None]:
    """Runs it in time that a test lets pass, with the loop of Diagnostics going on beside it."""

    def test() -> None:
        async def life(time: PlayedTime) -> None:
            world = World(time)
            running = asyncio.create_task(world.diagnostics.run())
            await asyncio.sleep(0)
            try:
                await story(world)
            finally:
                running.cancel()

        in_played_time(life, within=20)

    test.__name__, test.__doc__ = story.__name__, story.__doc__
    return test


@played
async def test_nobody_hears_anything_who_has_not_asked(world: World) -> None:
    world.diagnostics.note("Chrome connected.")
    assert await world.time.passes(600) == [], "the Mac can sleep"
    assert world.window.heard == []


@played
async def test_whoever_asks_hears_at_once_and_then_every_five_seconds(world: World) -> None:
    world.diagnostics.watch(world.window, on=True)
    await world.time.passes(0.01)
    assert len(world.heard()) == 1
    await world.time.passes(4 * EVERY)
    assert len(world.heard()) in (4, 5)


@played
async def test_a_change_is_told_at_once(world: World) -> None:
    world.diagnostics.watch(world.window, on=True)
    await world.time.passes(0.01)
    world.clients.comes(browser())
    world.diagnostics.note("Chrome connected.")
    await world.time.passes(0.01)
    last = world.heard()[-1]
    assert len(world.heard()) == 2
    assert last.connected_clients == ["chrome", "desktop"]
    assert last.happened[0].text == "Chrome connected."


@played
async def test_nothing_is_told_any_more_when_nobody_looks(world: World) -> None:
    world.diagnostics.watch(world.window, on=True)
    await world.time.passes(1)
    world.diagnostics.watch(world.window, on=False)
    before = len(world.heard())
    world.diagnostics.note("Chrome connected.")
    await world.time.passes(EVERY)
    assert await world.time.passes(600) == []
    assert len(world.heard()) == before


@played
async def test_a_window_that_is_gone_does_not_look(world: World) -> None:
    other = world.clients.comes(FakeClient("other", "desktop"))
    world.diagnostics.watch(world.window, on=True)
    world.diagnostics.watch(other, on=True)
    world.clients.goes(world.window)
    world.diagnostics.gone(world.window)
    await world.time.passes(1)
    assert (world.heard(), len(world.heard(other))) == ([], 1)
    world.diagnostics.watch(world.window, on=True)
    await world.time.passes(1)
    assert world.heard() == [], "it had asked before it left, and is heard only now"


@played
async def test_what_has_happened_comes_with_its_time_the_latest_first(world: World) -> None:
    for text in ("one", "two"):
        world.diagnostics.note(text)
        world.time.clock.advance(wall_ms=1_000)
    first, second = world.diagnostics.now().happened
    assert (first.text, second.text, first.at - second.at) == ("two", "one", 1_000)


@played
async def test_only_the_last_hundred_are_remembered(world: World) -> None:
    for number in range(MOST + 20):
        world.diagnostics.note(str(number))
    assert world.happened == [str(number) for number in range(MOST + 19, 19, -1)]


@played
async def test_what_happened_on_a_day_that_was_erased_is_not_told(world: World) -> None:
    began = world.time.clock.unix_ms()
    for number in range(3):
        world.diagnostics.note(str(number))
        world.time.clock.advance(wall_ms=1_000)
    world.diagnostics.watch(world.window, on=True)
    world.diagnostics.forget_between(began + 1_000, began + 2_000)
    await world.time.passes(0.01)
    assert [one.text for one in world.heard()[-1].happened] == ["2", "0"]
    for number in range(MOST):
        world.diagnostics.note(str(number))
    assert len(world.happened) == MOST


@played
async def test_a_disk_that_takes_nothing_is_an_event_when_it_begins_and_when_it_ends(
    world: World,
) -> None:
    assert world.happened == []
    world.store = StoreHealth(degraded=True, set_aside=2)
    now = world.diagnostics.now()
    assert (now.store.degraded, now.store.set_aside) == (True, 2)
    assert world.happened == ["What you do can’t be saved."]
    world.store = StoreHealth()
    assert world.happened == [
        "What you do can be saved again.", "What you do can’t be saved.",
    ]


@played
async def test_two_editors_are_one_kind_of_program(world: World) -> None:
    for client in (editor("one"), editor("two"), browser("edge", "edge")):
        world.clients.comes(client)
    assert world.diagnostics.now().connected_clients == ["desktop", "edge", "vscode"]
