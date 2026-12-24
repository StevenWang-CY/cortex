"""The camera's package behind the port of :mod:`cortex.services.looking`, with a camera made up
for the tests."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections.abc import Coroutine
from typing import Any

import pytest

from cortex.application.clock import SYSTEM_CLOCK
from cortex.services.camera import Moment, Refused
from cortex.services.camera.session import Trouble
from cortex.services.this_camera import ThisCamera
from cortex.tests.unit.camera.double import FakeDevice, FakeFacts, FakeHardware, Scene, SkinFinder


def eyes(*scenes: Scene, facts: FakeFacts | None = None) -> tuple[ThisCamera, FakeHardware]:
    hardware = FakeHardware(*scenes, finder=SkinFinder)
    mine = ThisCamera(
        SYSTEM_CLOCK, lambda: False, lambda: False, facts=facts or FakeFacts(), hardware=hardware
    )
    return mine, hardware


class Light:
    """What was said of the one beside the camera."""

    def __init__(self) -> None:
        self.came_on = asyncio.Event()
        self.went_off = asyncio.Event()
        self.times: list[float] = []

    def on(self) -> None:
        self.came_on.set()

    def off(self, seconds: float) -> None:
        self.times.append(seconds)
        self.went_off.set()


def use(mine: ThisCamera, what: str, light: Light) -> Coroutine[Any, Any, object]:
    match what:
        case "look":
            return mine.look(light, ())
        case "breath":
            return mine.follow(light, lambda moment: None)
        case _:
            return mine.there(light)


@pytest.mark.to_the_moment
@pytest.mark.parametrize("what", ["look", "breath", "glance"])
@pytest.mark.parametrize("opens_in", [0.02, 0.4])
async def test_every_time_the_light_was_on_is_told_whoever_has_ended_it(
    what: str, opens_in: float
) -> None:
    """Also if somebody has had enough before the camera was open: it opens all the same."""

    mine, mac = eyes(Scene(speed=1.0, begins_after=opens_in))
    light = Light()
    using = asyncio.create_task(use(mine, what, light))
    while not mac.light:
        await asyncio.sleep(0.005)
    began = asyncio.get_running_loop().time()
    await asyncio.sleep(0.1)
    await mine.stop()
    await asyncio.gather(using, return_exceptions=True)
    await asyncio.wait_for(light.went_off.wait(), 5)
    assert not mac.light
    [seconds] = light.times
    assert abs(seconds - (asyncio.get_running_loop().time() - began)) < 0.25
    assert seconds >= opens_in


@pytest.mark.parametrize("what", ["look", "breath", "glance"])
async def test_a_camera_that_fails_after_it_has_opened_was_open(what: str) -> None:
    mine, mac = eyes(Scene(frames=0, then="error"))
    light = Light()
    await asyncio.gather(use(mine, what, light), return_exceptions=True)
    await asyncio.wait_for(light.went_off.wait(), 5)
    assert len(light.times) == 1 and not mac.light


@pytest.mark.parametrize("where", ["prepare", "start"])
async def test_one_that_macos_refuses_was_not(where: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuses(*_: object) -> None:
        raise Trouble("refused")

    monkeypatch.setattr(FakeDevice, where, refuses)
    mine, mac = eyes(Scene())
    light = Light()
    with pytest.raises(Refused):
        await mine.look(light, ())
    await asyncio.sleep(0.05)
    assert not light.came_on.is_set() and light.times == []


async def test_it_says_when_the_camera_is_open_and_stops_when_it_is_told_to() -> None:
    mine, mac = eyes(Scene(speed=1.0, begins_after=0.05))
    light = Light()
    looking = asyncio.create_task(mine.look(light, ()))
    await asyncio.wait_for(light.came_on.wait(), 5)
    assert mac.light
    before = asyncio.get_running_loop().time()
    assert await mine.stop() and not mac.light
    assert asyncio.get_running_loop().time() - before < 0.5
    with pytest.raises(Refused):
        await looking


async def test_a_breath_comes_as_it_happens_and_each_use_has_a_light_of_its_own() -> None:
    mine, mac = eyes(Scene(speed=1.0))
    first, second = Light(), Light()
    looking = asyncio.create_task(mine.look(first, ()))
    while not mac.light:
        await asyncio.sleep(0.01)
    await mine.stop()
    with pytest.raises(Refused):
        await looking
    told: list[Moment] = []
    following = asyncio.create_task(mine.follow(second, told.append))
    while not told:
        await asyncio.sleep(0.01)
    await mine.stop()
    await following
    now = SYSTEM_CLOCK.continuous_ns() / 1e9
    assert all(now - 5 < point.at <= now for point in told[0].points), "the clock of the window"
    await second.went_off.wait()
    assert (len(first.times), len(second.times)) == (1, 1) and not mac.light


async def test_a_glance_tells_whether_somebody_is_there_and_never_makes_macos_ask() -> None:
    mine, mac = eyes(Scene(speed=1.0))
    assert await mine.there(Light()) in ("there", "away")
    assert not mac.light
    mine, mac = eyes(Scene(speed=1.0), facts=FakeFacts(said="not asked"))
    assert await mine.permission() == "not asked"
    with pytest.raises(Refused, match="haven’t allowed"):
        await mine.there(Light())
    assert not mac.light


async def test_what_the_person_has_not_allowed_is_told_apart_from_everything_else() -> None:
    mine, mac = eyes(facts=FakeFacts(said="refused"))
    with pytest.raises(Refused) as refused:
        await mine.look(Light(), ())
    assert await mine.is_by_macos(refused.value.why)
    assert not await mine.is_by_macos("The lid is closed."), "though it is not allowed either"
    mine, mac = eyes(Scene(frames=30, then="stopped"))
    with pytest.raises(Refused) as refused:
        await mine.look(Light(), ())
    assert "macOS" in refused.value.why and not await mine.is_by_macos(refused.value.why)
    assert mac.ledger.opened == mac.ledger.released == 1


async def test_a_pause_and_a_call_are_asked_of_whoever_knows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Of all else that speaks against it, macOS is asked."""

    from cortex.services.camera.mac import FactsOfThisMac

    monkeypatch.setattr(FactsOfThisMac, "locked", lambda self: False)
    monkeypatch.setattr(FactsOfThisMac, "lid_closed", lambda self: False)
    hardware, holds = FakeHardware(), {"paused": True, "call": True}
    mine = ThisCamera(
        SYSTEM_CLOCK, lambda: holds["paused"], lambda: holds["call"], hardware=hardware
    )
    with pytest.raises(Refused, match="paused"):
        await mine.look(Light(), ())
    holds["paused"] = False
    with pytest.raises(Refused, match="call"):
        await mine.look(Light(), ())
    assert not hardware.devices


def test_it_costs_nothing_until_it_is_used() -> None:
    code = (
        "import sys; from cortex.application.clock import SYSTEM_CLOCK\n"
        "from cortex.services.this_camera import ThisCamera\n"
        "ThisCamera(SYSTEM_CLOCK, lambda: False, lambda: False)\n"
        "print(sorted({'numpy', 'AVFoundation', 'Vision', 'Quartz'} & set(sys.modules)))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert done.stdout.strip() == "[]", done.stderr
