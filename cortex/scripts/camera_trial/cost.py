"""What each use of the camera costs on this Mac, with pictures from a file and no camera."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from cortex.application.clock import SYSTEM_CLOCK
from cortex.scripts.camera_trial.energy import Meter
from cortex.scripts.camera_trial.videos import pictures, recordings
from cortex.services.camera import Camera
from cortex.services.camera.camera import OfThisMac
from cortex.services.camera.frames import Frame


class _FromAFile:
    """A camera that shows pictures of a file at their own pace, forwards and backwards."""

    def __init__(self, shown: Sequence[Frame], now: Callable[[], float]) -> None:
        self._shown, self._now = shown, now
        self._enough = threading.Event()

    def prepare(self, enough: threading.Event) -> None:
        pass

    def start(self, deliver: Callable[[Frame], None]) -> None:
        threading.Thread(target=self._run, args=(deliver,), daemon=True).start()

    def trouble(self) -> None:
        return None

    def stop(self) -> None:
        self._enough.set()

    def _run(self, deliver: Callable[[Frame], None]) -> None:
        from cortex.services.camera.capture import PACE

        there, back = list(range(len(self._shown))), list(range(len(self._shown) - 2, 0, -1))
        order, begun, k = there + back, self._now(), 0
        while not self._enough.wait(max(0.0, begun + k / PACE - self._now())):
            shown = self._shown[order[k % len(order)]]
            deliver(Frame(begun + k / PACE, shown.luma, shown.chroma))
            k += 1


async def cost(video: Path, seconds: float) -> None:
    of_a_set = [each for each in recordings(video.parent.parent) if each.video.samefile(video)]
    if not of_a_set:
        raise SystemExit(f"{video} is none of the recordings that --files names")
    shown = []
    for frame in pictures(of_a_set[0]):
        shown.append(Frame(frame.at, frame.luma.copy(), frame.chroma.copy()))
        if len(shown) == 150:
            break

    class Mac(OfThisMac):
        def device(self, chosen: str | None, now: Callable[[], float]) -> Any:
            return _FromAFile(shown, now)

    camera, meter = Camera(_Willing(), SYSTEM_CLOCK, hardware=Mac()), Meter()

    def tell(what: str, times: int = 1) -> None:
        each = meter.joules / times
        print(
            f"{what:26s} {meter.seconds / times:5.1f} s  {each:7.3f} J  "
            f"{meter.joules / meter.seconds * 1000:5.0f} mW "
            f"({meter.engine / meter.seconds * 1000:.0f} of it the Neural Engine)  "
            f"{meter.share * 100:4.1f} % of a core  {meter.wakes:4.0f} wake-ups a second  "
            f"load {meter.load:.0f}",
            flush=True,
        )

    with meter:
        await camera.there()
    tell("there, the first time")
    with meter:
        for _ in range(10):
            await camera.there()
    tell("there, after that", 10)
    with meter:
        await camera.look(max(seconds, 40.0))
    tell("look")
    with meter:
        await camera.follow(lambda _: None, seconds)
    tell("follow")
    # It ends after hours and not after a minute, so it is stopped.
    for what, is_shown in (("while they work", False), ("and the page is open", True)):
        asyncio.get_running_loop().call_later(max(seconds, 60.0), lambda: asyncio.ensure_future(camera.stop()))
        with meter:
            await camera.watch(lambda _: None, shown=lambda on=is_shown: on)  # type: ignore[misc]
        tell(what)


class _Willing:
    """There is no camera, so there is nothing against it."""

    def paused(self) -> bool:
        return False

    locked = lid_closed = on_a_call = in_use = saving_power = too_warm = paused

    def battery(self) -> None:
        return None

    def permission(self) -> Any:
        return "granted"
