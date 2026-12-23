"""The camera's package behind the port of :mod:`cortex.services.looking`, with a camera made up
for the tests."""

from __future__ import annotations

import asyncio
import subprocess
import sys

import pytest

from cortex.application.clock import SYSTEM_CLOCK
from cortex.services.camera import Moment, Refused
from cortex.services.this_camera import ThisCamera
from cortex.tests.unit.camera.double import FakeFacts, FakeHardware, Scene, SkinFinder


def eyes(*scenes: Scene, facts: FakeFacts | None = None) -> tuple[ThisCamera, FakeHardware]:
    hardware = FakeHardware(*scenes, finder=SkinFinder)
    mine = ThisCamera(
        SYSTEM_CLOCK, lambda: False, lambda: False, facts=facts or FakeFacts(), hardware=hardware
    )
    return mine, hardware


async def test_it_says_when_the_camera_is_open_and_stops_when_it_is_told_to() -> None:
    mine, mac = eyes(Scene(speed=1.0, begins_after=0.05))
    opened = asyncio.Event()
    looking = asyncio.create_task(mine.look(opened.set, ()))
    await asyncio.wait_for(opened.wait(), 5)
    assert mac.light
    before = asyncio.get_running_loop().time()
    assert await mine.stop() and not mac.light
    assert asyncio.get_running_loop().time() - before < 0.5
    with pytest.raises(Refused):
        await looking


async def test_a_breath_comes_as_it_happens_and_nobody_is_told_twice_that_it_is_open() -> None:
    mine, mac = eyes(Scene(speed=1.0))
    opened: list[str] = []
    looking = asyncio.create_task(mine.look(lambda: opened.append("look"), ()))
    while not mac.light:
        await asyncio.sleep(0.01)
    await mine.stop()
    with pytest.raises(Refused):
        await looking
    told: list[Moment] = []
    following = asyncio.create_task(mine.follow(told.append))
    while not told:
        await asyncio.sleep(0.01)
    await mine.stop()
    await following
    now = SYSTEM_CLOCK.continuous_ns() / 1e9
    assert all(now - 5 < point.at <= now for point in told[0].points), "the clock of the window"
    assert opened == ["look"] and not mac.light


async def test_what_the_person_has_not_allowed_is_told_apart_from_everything_else() -> None:
    mine, mac = eyes(facts=FakeFacts(said="refused"))
    with pytest.raises(Refused) as refused:
        await mine.look(lambda: None, ())
    assert await mine.is_by_macos(refused.value.why)
    assert not await mine.is_by_macos("The lid is closed."), "though it is not allowed either"
    mine, mac = eyes(Scene(frames=30, then="stopped"))
    with pytest.raises(Refused) as refused:
        await mine.look(lambda: None, ())
    assert "macOS" in refused.value.why and not await mine.is_by_macos(refused.value.why)
    assert mac.ledger.opened == mac.ledger.released == 1


async def test_a_pause_and_a_call_are_asked_of_whoever_knows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Of all else that speaks against it, macOS is asked."""

    from cortex.services.camera.mac import ThisMac

    monkeypatch.setattr(ThisMac, "locked", lambda self: False)
    monkeypatch.setattr(ThisMac, "lid_closed", lambda self: False)
    hardware, holds = FakeHardware(), {"paused": True, "call": True}
    mine = ThisCamera(
        SYSTEM_CLOCK, lambda: holds["paused"], lambda: holds["call"], hardware=hardware
    )
    with pytest.raises(Refused, match="paused"):
        await mine.look(lambda: None, ())
    holds["paused"] = False
    with pytest.raises(Refused, match="call"):
        await mine.look(lambda: None, ())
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
