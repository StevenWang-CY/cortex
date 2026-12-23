"""The camera of this Mac, as :class:`cortex.services.looking.Looking` wants it.

:mod:`cortex.services.camera` does the work. It loads neither numpy nor anything of macOS
before the camera is opened for the first time, so it costs nothing to have it here from the
beginning. What it does not say by itself is that the camera has opened. So the device is
asked for that on its way through here.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from cortex.services.camera import Camera, Facts, Followed, Moment, Reading
from cortex.services.camera.camera import Hardware, OfThisMac
from cortex.services.camera.mac import ThisMac

if TYPE_CHECKING:
    from cortex.application.clock import Clock
    from cortex.services.camera.boxes import FindsFaces
    from cortex.services.camera.frames import Frame
    from cortex.services.camera.session import Device, Lost


class ThisCamera:
    """``paused`` and ``on_a_call`` are asked every second as long as it is open, from another
    thread than the one of the event loop."""

    def __init__(
        self,
        clock: Clock,
        paused: Callable[[], bool],
        on_a_call: Callable[[], bool],
        *,
        facts: Facts | None = None,
        hardware: Hardware | None = None,
    ) -> None:
        self._facts = facts or ThisMac(paused, on_a_call)
        self._hardware = _Hardware(hardware or OfThisMac())
        self._camera = Camera(self._facts, clock, hardware=self._hardware)

    async def look(self, opened: Callable[[], None], earlier: Sequence[float]) -> Reading:
        loop = asyncio.get_running_loop()
        self._hardware.opened = lambda: loop.call_soon_threadsafe(opened)
        return await self._camera.look(earlier=earlier)

    async def follow(self, tell: Callable[[Moment], None]) -> Followed:
        self._hardware.opened = _nobody
        return await self._camera.follow(tell)

    async def stop(self) -> bool:
        return await self._camera.stop()

    async def is_by_macos(self, why: str) -> bool:
        if not why.startswith("macOS"):
            return False
        return await asyncio.to_thread(self._facts.permission) == "refused"


def _nobody() -> object:
    """Nobody wants to know when it opens: the first breath says so."""

    return None


class _Hardware:
    def __init__(self, hardware: Hardware) -> None:
        self._hardware = hardware
        self.opened: Callable[[], object] = _nobody

    def device(self, chosen: str | None, now: Callable[[], float]) -> Device:
        return _Device(self._hardware.device(chosen, now), self.opened)

    def faces(self) -> FindsFaces:
        return self._hardware.faces()


class _Device:
    """A camera that says when it runs. In everything else it is the one it stands for."""

    def __init__(self, device: Device, opened: Callable[[], object]) -> None:
        self._device = device
        self._opened = opened

    def prepare(self, enough: threading.Event) -> None:
        self._device.prepare(enough)

    def start(self, deliver: Callable[[Frame], None]) -> None:
        self._device.start(deliver)
        self._opened()

    def trouble(self) -> Lost | None:
        return self._device.trouble()

    def stop(self) -> None:
        self._device.stop()


__all__ = ["ThisCamera"]
