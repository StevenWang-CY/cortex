"""The camera of this Mac, as :class:`cortex.services.looking.Looking` wants it.

:mod:`cortex.services.camera` does the work. It loads neither numpy nor anything of macOS
before the camera is opened for the first time, so it costs nothing to have it here from the
beginning. What it does not say by itself is when the light comes on and when it is off again. So
the device is asked for that on its way through here.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from typing import TYPE_CHECKING

from cortex.services.camera import (
    Camera,
    Facts,
    Followed,
    Moment,
    Outline,
    Reading,
    Seen,
    There,
)
from cortex.services.camera.allowed import Permission
from cortex.services.camera.camera import Hardware, OfThisMac
from cortex.services.camera.cameras import Found, cameras
from cortex.services.camera.mac import FactsOfThisMac

if TYPE_CHECKING:
    from cortex.application.clock import Clock
    from cortex.services.camera.boxes import FindsFaces
    from cortex.services.camera.frames import Frame
    from cortex.services.camera.session import Device, Lost
    from cortex.services.looking import Light


class ThisCamera:
    """``paused`` and ``on_a_call`` are asked every second as long as it is open, from another
    thread than the one of the event loop. ``chosen`` names a camera as macOS does, or is empty."""

    def __init__(
        self,
        clock: Clock,
        paused: Callable[[], bool],
        on_a_call: Callable[[], bool],
        chosen: Callable[[], str] = str,
        *,
        facts: Facts | None = None,
        hardware: Hardware | None = None,
    ) -> None:
        self._facts = facts or FactsOfThisMac(paused, on_a_call)
        self._hardware = _Hardware(hardware or OfThisMac())
        self._camera = Camera(
            self._facts, clock, chosen=lambda: chosen() or None, hardware=self._hardware
        )

    async def look(self, light: Light, earlier: Sequence[float]) -> Reading:
        self._hardware.light = _InTheLoop(light)
        return await self._camera.look(earlier=earlier)

    async def follow(self, light: Light, tell: Callable[[Moment], None]) -> Followed:
        self._hardware.light = _InTheLoop(light)
        return await self._camera.follow(tell)

    async def there(self, light: Light) -> There:
        self._hardware.light = _InTheLoop(light)
        return await self._camera.there()

    async def watch(
        self, light: Light, tell: Callable[[Seen], None], show: Callable[[Outline], None],
        shown: Callable[[], bool], open_eye: float | None,
    ) -> str:
        self._hardware.light = _InTheLoop(light)
        return await self._camera.watch(tell, show=show, shown=shown, open_eye=open_eye)

    async def on_battery(self) -> bool:
        try:
            return await asyncio.to_thread(self._facts.battery) is not None
        except Exception:
            return True  # Nobody can tell, so it is spared.

    async def permission(self) -> Permission:
        return await asyncio.to_thread(self._facts.permission)

    async def cameras(self) -> Sequence[Found]:
        return await asyncio.to_thread(cameras)

    async def stop(self) -> bool:
        return await self._camera.stop()

    async def is_by_macos(self, why: str) -> bool:
        if not why.startswith("macOS"):
            return False
        return await self.permission() == "refused"


class _InTheLoop:
    """Whoever wants to know how the light is lives in the event loop, and the camera does not."""

    def __init__(self, light: Light) -> None:
        self._light, self._loop = light, asyncio.get_running_loop()

    def on(self) -> None:
        with suppress(RuntimeError):  # Cortex has ended meanwhile.
            self._loop.call_soon_threadsafe(self._light.on)

    def off(self, seconds: float) -> None:
        with suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self._light.off, seconds)


class _Hardware:
    def __init__(self, hardware: Hardware) -> None:
        self._hardware = hardware
        self.light: Light | None = None
        """That of the use which is about to begin."""

    def device(self, chosen: str | None, now: Callable[[], float]) -> Device:
        device = self._hardware.device(chosen, now)
        return device if self.light is None else _Device(device, self.light)

    def faces(self) -> FindsFaces:
        return self._hardware.faces()


class _Device:
    """A camera that says how its light is. In everything else it is the one it stands for."""

    def __init__(self, device: Device, light: Light) -> None:
        self._device = device
        self._light = light
        self._since: float | None = None

    def prepare(self, enough: threading.Event) -> None:
        self._device.prepare(enough)

    def start(self, deliver: Callable[[Frame], None]) -> None:
        """The light comes on somewhere in here. Whatever goes wrong after that, it was on, except
        if macOS refuses: then the camera has never run."""

        self._since = time.monotonic()
        try:
            self._device.start(deliver)
        except Exception as error:
            if getattr(error, "what", "") == "refused":
                self._since = None
            raise
        self._light.on()

    def trouble(self) -> Lost | None:
        return self._device.trouble()

    def stop(self) -> None:
        try:
            self._device.stop()
        finally:
            since, self._since = self._since, None
            if since is not None:
                self._light.off(time.monotonic() - since)


__all__ = ["ThisCamera"]
