"""A Mac made up for the tests: a person, a camera that looks at them, and what can go wrong.

Nobody here opens a camera. The pictures are drawn, in the format of a Mac's camera, and
faces are found by the colour of their skin.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from cortex.application.clock import FakeClock
from cortex.services.camera.allowed import Permission
from cortex.services.camera.boxes import Box
from cortex.services.camera.frames import Frame
from cortex.services.camera.session import Lost, Session, Trouble

HIGH, WIDE, PACE = 480, 640, 15.0
"""Pixels, and pictures a second."""
IDENTIFIER = "0x47B4B64B70674B9C"
"""As macOS might write it into the text of an error."""
TALL = 1.375
"""How high a face is in relation to its width."""


def template() -> np.ndarray:
    """76 points of a face that looks into the camera, in a box from 0 to 1. The eyes, the
    nose and the mouth lie where ``skin.ANCHORS`` expects them."""

    points = np.zeros((76, 2))
    points[:] = 0.5, 0.5
    for eye, x in ((range(0, 7), 0.275), (range(7, 14), 0.725)):
        around = np.linspace(0, 2 * np.pi, 7)[:6]
        points[list(eye)[:6]] = np.stack([x + 0.06 * np.cos(around), 0.3545 + 0.02 * np.sin(around)], 1)
        points[list(eye)[6]] = x, 0.3545
    points[46:50, 1] = 0.33, 0.40, 0.47, 0.5432
    points[26], points[34] = (0.3156, 0.7182), (0.6844, 0.7182)
    along = np.linspace(0, np.pi, 17)
    points[59:76] = np.stack([0.5 - 0.42 * np.cos(along), 0.35 + 0.57 * np.sin(along)], 1)
    points[14:26, 0] = np.linspace(0.18, 0.82, 12)
    points[14:26, 1] = 0.18
    return points


@dataclass
class Person:
    """Somebody in front of the camera, and what their body does. Times are in seconds."""

    heart: Callable[[float], float] = lambda t: 0.0
    """How much blood is in the skin, from -1 to 1."""
    swing: float = 0.004
    """Of the green light, with each beat."""
    chest: Callable[[float], float] = lambda t: 0.0
    """How far the chest is up, in pixels."""
    where: Callable[[float], tuple[float, float]] = lambda t: (320.0, 190.0)
    """The middle of the face."""
    width: float = 170.0
    light: Callable[[float], float] = lambda t: 1.0
    skin: tuple[float, float, float] = (170.0, 120.0, 100.0)
    here: Callable[[float], bool] = lambda t: True
    noise: float = 1.0
    seed: int = 0


class Studio:
    """Draws a person, 640 x 480, as a Mac's camera would deliver it.

    Only what changes from one picture to the next is drawn anew.
    """

    def __init__(self, person: Person) -> None:
        self.person = person
        rng = np.random.default_rng(person.seed)
        self._wall = _larger(rng.uniform(60, 180, (60, 80)))
        self._cloth = _larger(rng.uniform(50, 200, (60, 80)))
        self._grain = person.noise * rng.normal(0, 1, (4, HIGH, WIDE)).astype(np.float32)
        self._rooms: dict[tuple[float, int], tuple[np.ndarray, np.ndarray]] = {}
        self._masks: dict[tuple[int, int], tuple[slice, slice, np.ndarray]] = {}

    def picture(self, t: float, k: int = 0) -> tuple[np.ndarray, np.ndarray]:
        p, light = self.person, self.person.light(t)
        luma, chroma = (plane.copy() for plane in self._room(light, k % 4))
        if not p.here(t):
            return luma, chroma
        grain = self._grain[k % 4]
        x0, y0 = p.where(t)
        top = int(y0 + 0.65 * p.width + 10)
        if top < HIGH - 2:
            rows = np.clip(np.arange(top, HIGH) + p.chest(t), 0, HIGH - 1.001)
            low = rows.astype(int)
            part = (rows - low)[:, None].astype(np.float32)
            cloth = self._cloth[low] * (1 - part) + self._cloth[low + 1] * part
            luma[top:] = _whole(cloth * light + grain[top:])
        down, across, face = self._mask(int(round(x0)), int(round(y0)))
        beat = p.heart(t) * p.swing
        r, g, b = (
            c * light * (1 - beat * share)
            for c, share in zip(p.skin, (0.43, 1.0, 0.69), strict=True)
        )
        here = grain[down, across]
        bright = 16 + 0.257 * r + 0.504 * g + 0.098 * b
        luma[down, across] = np.where(face, _whole(bright + here), luma[down, across])
        half = slice(down.start // 2, down.stop // 2), slice(across.start // 2, across.stop // 2)
        for first, colour in (
            (0, 128 - 0.148 * r - 0.291 * g + 0.439 * b), (1, 128 + 0.439 * r - 0.368 * g - 0.071 * b)
        ):
            plane = chroma[:, first::2][half]
            plane[...] = np.where(face[::2, ::2], _whole(colour + 0.7 * here[first::2, ::2]), plane)
        return luma, chroma

    def _room(self, light: float, k: int) -> tuple[np.ndarray, np.ndarray]:
        key = round(light, 4), k
        if key not in self._rooms:
            if len(self._rooms) > 64:
                self._rooms.clear()
            grey = 128 + 0.7 * self._grain[k][: HIGH // 2]
            self._rooms[key] = _whole(self._wall * light + self._grain[k]), _whole(grey)
        return self._rooms[key]

    def _mask(self, x0: int, y0: int) -> tuple[slice, slice, np.ndarray]:
        """Where the face is: a part of the picture that begins at even places."""

        key = x0 // 2 * 2, y0 // 2 * 2
        if key not in self._masks:
            wide, high = int(self.person.width / 2), int(TALL * self.person.width / 2)
            left, top = max(0, key[0] - wide) // 2 * 2, max(0, key[1] - high) // 2 * 2
            right, low = min(WIDE, key[0] + wide) // 2 * 2, min(HIGH, key[1] + high) // 2 * 2
            y, x = np.mgrid[top:low, left:right]
            face = ((x - key[0]) / wide) ** 6 + ((y - key[1]) / high) ** 6 <= 1
            self._masks[key] = slice(top, low), slice(left, right), face
        return self._masks[key]


def _whole(x: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(x), 0, 255).astype(np.uint8)


def _larger(coarse: np.ndarray) -> np.ndarray:
    """A soft texture of the size of a picture."""

    high, wide = HIGH, WIDE
    rows = np.linspace(0, coarse.shape[0] - 1.001, high)
    columns = np.linspace(0, coarse.shape[1] - 1.001, wide)
    r, c = rows.astype(int), columns.astype(int)
    a, b = (rows - r)[:, None], (columns - c)[None]
    top = coarse[r][:, c] * (1 - b) + coarse[r][:, c + 1] * b
    low = coarse[r + 1][:, c] * (1 - b) + coarse[r + 1][:, c + 1] * b
    return (top * (1 - a) + low * a).astype(np.float32)


class SkinFinder:
    """Finds a face where the picture has the colour of skin. In place of Vision."""

    def __init__(
        self, *, tremble: float = 0.0, seed: int = 0, turned: tuple[float, float] = (0.0, 0.0)
    ) -> None:
        self.asked = 0
        self.turned = turned
        """Where the tip of the nose lies from its place, in widths and heights of the face."""
        self._tremble = tremble
        self._rng = np.random.default_rng(seed)

    def find(self, luma: np.ndarray, chroma: np.ndarray) -> list[Box]:
        self.asked += 1
        box = self._box(chroma)
        return [] if box is None else [box]

    def points(self, luma: np.ndarray, chroma: np.ndarray, box: Box) -> np.ndarray | None:
        self.asked += 1
        here = self._box(chroma)
        if here is None:
            return None
        x, y = box.middle
        if abs(here.middle[0] - x) > here.width or abs(here.middle[1] - y) > here.height:
            return None
        shape = template()
        shape[49] += self.turned
        points = np.array([here.x, here.y]) + shape * [here.width, here.height]
        return points + self._rng.normal(0, self._tremble, points.shape)

    def _box(self, chroma: np.ndarray) -> Box | None:
        skin = chroma[:, 1::2] > 136
        rows, columns = np.flatnonzero(skin.sum(1) > 4), np.flatnonzero(skin.sum(0) > 4)
        if len(rows) < 10 or len(columns) < 10:
            return None
        x, y = 2.0 * columns[0], 2.0 * rows[0]
        return Box(x, y, 2.0 * columns[-1] + 2 - x, 2.0 * rows[-1] + 2 - y)


@dataclass
class Ledger:
    """What was opened and released, over all cameras of one test."""

    opened: int = 0
    released: int = 0
    most: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def open(self) -> None:
        with self.lock:
            self.opened += 1
            self.most = max(self.most, self.opened - self.released)

    def release(self) -> None:
        with self.lock:
            self.released += 1


@dataclass
class Scene:
    """What happens to a camera from the moment it is asked for."""

    refuses: Lost | None = None
    """macOS says no before the light comes on."""
    begins_after: float = 0.0
    """Seconds that the opening takes,"""
    ends_after: float = 0.0
    """and the release."""
    frames: int = 1_000_000
    """So many come."""
    then: Lost | Literal["silence", "error"] = "silence"
    """And this happens."""
    pace: float = PACE
    """Pictures a second, on the camera's own clock."""
    speed: float = 0.0
    """How much faster than life they come. 0: as fast as they are worked on."""
    late: int = 0
    """So many come after the release, from another thread."""
    stamp: Callable[[int], float] | None = None
    """The camera's clock, if it is not a good one."""


class Life(FakeClock):
    """A clock that goes on by itself, on a Mac that has slept for twelve days since it was
    started. Whoever mixes it up with ``time.monotonic`` is twelve days off."""

    def __init__(self) -> None:
        super().__init__(slept_ns=12 * 86_400 * 1_000_000_000)

    def monotonic_ns(self) -> int:
        return time.monotonic_ns() + self.mono_ns

    def continuous_ns(self) -> int:
        return self.monotonic_ns() + self.slept_ns


class Played(FakeClock):
    """A clock that goes on with every picture, so a minute of them is over in a moment."""

    def pictures(
        self, show: Callable[[float, int], tuple[np.ndarray, np.ndarray]]
    ) -> Callable[[float, int], tuple[np.ndarray, np.ndarray]]:
        def shown(t: float, k: int) -> tuple[np.ndarray, np.ndarray]:
            self.advance(monotonic_ns=round(1e9 / PACE))
            return show(t, k)

        return shown


class FakeDevice:
    """A camera as ``session.Device`` wants it. It is honest about when the light is on."""

    def __init__(
        self,
        scene: Scene,
        picture: Callable[[float, int], tuple[np.ndarray, np.ndarray]],
        ledger: Ledger,
        now: Callable[[], float] = time.monotonic,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self.scene = scene
        self._now = now
        self._loop = loop
        self._looked = threading.Event()
        """Somebody has looked what has become of it."""
        self.light = False
        self.came = self.went = 0.0
        """When the light came on and went out, on the clock that it was given."""
        self._picture = picture
        self._ledger = ledger
        self._stop = threading.Event()
        self._lost: Lost | None = None
        self._deliver: Callable[[Frame], None] | None = None
        self._thread: threading.Thread | None = None

    def prepare(self, enough: threading.Event) -> None:
        if self.scene.refuses is not None:
            raise Trouble(self.scene.refuses)

    def start(self, deliver: Callable[[Frame], None]) -> None:
        self.light, self.came = True, self._now()
        self._ledger.open()
        time.sleep(self.scene.begins_after)
        if self.scene.then == "error" and not self.scene.frames:
            raise RuntimeError(f"no format for the camera {IDENTIFIER}")
        self._deliver = deliver
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def trouble(self) -> Lost | None:
        self._looked.set()
        if self._lost == "broken":
            raise RuntimeError("the camera's text")
        return self._lost

    def stop(self) -> None:
        time.sleep(self.scene.ends_after)
        self._stop.set()
        if self.light:
            self.light, self.went = False, self._now()
            self._ledger.release()
        if self.scene.late and self._deliver is not None:
            threading.Thread(target=self._too_late, args=(self._deliver,), daemon=True).start()

    def _run(self) -> None:
        assert self._deliver is not None
        scene, began, first = self.scene, time.monotonic(), self._now()
        for k in range(scene.frames):
            t = k / scene.pace
            at = scene.stamp(k) if scene.stamp is not None else first + t
            self._deliver(Frame(at, *self._picture(t, k)))
            if scene.speed and self._stop.wait(max(0.0, began + t / scene.speed - time.monotonic())):
                return
            while not scene.speed and not _wanted(self._deliver):
                if self._stop.wait(0.001):
                    return
            if not scene.speed and k % int(PACE) == 0:
                self._let_everybody_have_a_turn()
            if self._stop.is_set():
                return
        if scene.then == "error":
            self._lost = "broken"
        elif scene.then != "silence":
            self._lost = scene.then

    def _let_everybody_have_a_turn(self) -> None:
        """With a real camera a second lasts one. Here it is over in some milliseconds, and on a Mac that
        has much to do a minute could go by before the loop hears of its first five seconds, or before
        whoever looks after the camera looks at it."""

        turns, session = [], _session(self._deliver)
        if session is not None and session._patience.look < 0.1:
            self._looked.clear()
            turns.append(self._looked)
        if self._loop is not None and not self._loop.is_closed():
            turns.append(threading.Event())
            self._loop.call_soon_threadsafe(turns[-1].set)
        for turn in turns:
            while not turn.wait(0.002) and not self._stop.is_set():
                pass

    def _too_late(self, deliver: Callable[[Frame], None]) -> None:
        for k in range(self.scene.late):
            deliver(Frame(self._now(), *self._picture(0.0, k)))


def _session(deliver: Callable[[Frame], None] | None) -> Session | None:
    session = getattr(deliver, "__self__", None)
    return session if isinstance(session, Session) else None


def _wanted(deliver: Callable[[Frame], None]) -> bool:
    """Whether to go on, for a camera that sends its pictures as fast as they are worked on:
    not while more of them wait in the ring than are asked for, and not once it is about to be
    closed."""

    if (session := _session(deliver)) is None:
        return True
    ring = getattr(getattr(session._sink, "__self__", None), "ring", None)
    return not session._enough.is_set() and (ring is None or ring._long <= ring._wanted + 0.2)


class FakeHardware:
    """Cameras that follow a list of scenes, the last one for all that come after it."""

    def __init__(
        self,
        *scenes: Scene,
        picture: Callable[[float, int], tuple[np.ndarray, np.ndarray]] | None = None,
        finder: Callable[[], SkinFinder] = SkinFinder,
    ) -> None:
        self.scenes = list(scenes) or [Scene()]
        self.ledger = Ledger()
        self.devices: list[FakeDevice] = []
        self.chosen: list[str | None] = []
        self.finder = finder
        self.made = 0
        self._picture = picture or somebody()
        try:
            self._loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:  # A test without one.
            self._loop = None

    def faces(self) -> SkinFinder:
        self.made += 1
        return self.finder()

    def device(self, chosen: str | None, now: Callable[[], float]) -> FakeDevice:
        self.chosen.append(chosen)
        scene = self.scenes.pop(0) if len(self.scenes) > 1 else self.scenes[0]
        device = FakeDevice(scene, self._picture, self.ledger, now, self._loop)
        self.devices.append(device)
        return device

    @property
    def light(self) -> bool:
        return any(device.light for device in self.devices)


def somebody(person: Person | None = None, seconds: float = 2.0) -> Callable[
    [float, int], tuple[np.ndarray, np.ndarray]
]:
    """A few pictures of somebody, drawn once and shown again and again."""

    key = None if person is not None else seconds
    if key is not None and key in _DRAWN:
        return _DRAWN[key]
    studio = Studio(person or Person())
    drawn = [studio.picture(k / PACE, k) for k in range(int(seconds * PACE))]

    def show(_: float, k: int) -> tuple[np.ndarray, np.ndarray]:
        return drawn[k % len(drawn)]

    if key is not None:
        _DRAWN[key] = show
    return show


_DRAWN: dict[float, Callable[[float, int], tuple[np.ndarray, np.ndarray]]] = {}


@dataclass
class FakeFacts:
    """Everything speaks for the camera, until a test says otherwise."""

    is_paused: bool = False
    is_locked: bool = False
    is_closed: bool = False
    calling: bool = False
    used: bool = False
    saving: bool = False
    warm: bool = False
    left: float | None = None
    said: Permission = "granted"

    def paused(self) -> bool:
        return self.is_paused

    def locked(self) -> bool:
        return self.is_locked

    def lid_closed(self) -> bool:
        return self.is_closed

    def on_a_call(self) -> bool:
        return self.calling

    def in_use(self) -> bool:
        return self.used

    def saving_power(self) -> bool:
        return self.saving

    def too_warm(self) -> bool:
        return self.warm

    def battery(self) -> float | None:
        return self.left

    def permission(self) -> Permission:
        return self.said
