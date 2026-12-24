"""What only the camera of this Mac can tell. Both trials open it. They say so, and ask before."""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from cortex.application.clock import SYSTEM_CLOCK
from cortex.scripts.camera_trial.energy import Drawn, drawn_so_far
from cortex.services.camera import Camera, Reading, Refused, Value
from cortex.services.camera.boxes import FindsFaces
from cortex.services.camera.camera import Hardware
from cortex.services.camera.frames import Frame
from cortex.services.camera.session import Device, Lost, Session

Ask = Callable[[str], str]

NEAR = 5.0
"""Beats a minute from what another instrument shows."""
LAMPS = 100, 120
"""Hertz: how often the light of a lamp trembles where the mains have 50 and 60."""
A_BREATH = 0.03, 0.6
"""Hertz. So often anything may be taken for one."""


def agreed(what: str, ask: Ask) -> bool:
    """Say that the camera is about to be opened, and wait for the word ``yes``."""

    print(what)
    if ask("Open the camera of this Mac now? Type yes: ").strip().lower() == "yes":
        return True
    print("The camera was not opened.")
    return False


def now() -> float:
    return SYSTEM_CLOCK.continuous_ns() / 1e9


# -- ten looks beside another instrument ------------------------------------------


@dataclass(frozen=True, slots=True)
class Beside:
    """A look, and what another instrument showed meanwhile."""

    said: Reading
    shown: float | None


async def live(times: int, ask: Ask, camera: Callable[[Hardware], Camera], mac: Hardware) -> int:
    """Looks of a minute beside a pulse oximeter or a watch."""

    if not agreed(
        f"This opens the camera {times} times for a minute each, and the green light is on "
        "meanwhile.\nPut a pulse oximeter on a finger, or a watch on, that shows the pulse. "
        "Sit as you always do.\nLook at the number in the middle of each minute, and type it "
        "in afterwards. Nothing is kept: copy the table if you need it.",
        ask,
    ):
        return 1
    watched = Watched(mac)
    owner, beside = camera(watched), list[Beside]()
    for number in range(1, times + 1):
        print(f"\nLook {number} of {times}. It takes a minute.", flush=True)
        earlier = [each.said.rate.value for each in beside if isinstance(each.said.rate, Value)]
        try:
            said = await owner.look(earlier=earlier[-10:])
        except Refused as refused:
            print(refused.why)
            continue
        finally:
            print(watched.last_use())
        told = ask("What did the other one show? (a number, or nothing) ").strip()
        beside.append(Beside(said, float(told) if told.replace(".", "", 1).isdigit() else None))
    print("\n" + as_a_list(beside))
    return 0


def as_a_list(beside: Sequence[Beside]) -> str:
    """The looks one by one, and what they say together."""

    def words(said: Any, more: str = "") -> str:
        if isinstance(said, Value):
            return f"{said.value:5.1f} ({said.sure:.2f}{more})"
        return str(said.why)

    lines = [f"{'pulse (how sure)':26s} {'the other':>10s} {'apart':>7s}   breathing (how sure)"]
    rates: list[float | None] = []
    apart: list[float] = []
    for each in beside:
        rate = each.said.rate.value if isinstance(each.said.rate, Value) else None
        rates.append(rate)
        far = ""
        if rate is not None and each.shown is not None:
            apart.append(rate - each.shown)
            far = f"{apart[-1]:+.1f}"
        shown = "" if each.shown is None else f"{each.shown:.0f}"
        pulse = words(each.said.rate, "" if each.said.witnessed else ", first")
        lines.append(f"{pulse:26s} {shown:>10s} {far:>7s}   {words(each.said.breathing)}")
    lines.append(f"\n{sum(rate is not None for rate in rates)} of {len(beside)} looks gave a rate.")
    if apart:
        near = sum(abs(each) < NEAR for each in apart)
        lines.append(
            f"{near} of {len(apart)} were within {NEAR:.0f} of the other instrument, and "
            f"{statistics.mean(apart):+.1f} away on average."
        )
    for three in zip(rates, rates[1:], rates[2:], strict=False):
        some = [rate for rate in three if rate is not None]
        if len(some) == 3 and max(some) - min(some) <= 0.3:
            lines.append(
                "Three looks in a row gave the same rate to a third of a beat. No heart does "
                "that: this camera has a rhythm of its own, and that has to be looked into."
            )
            break
    return "\n".join(lines)


# -- what the camera is like --------------------------------------------------------


class Watched:
    """The hardware of this Mac. With each use it notes how its camera behaves."""

    def __init__(self, mac: Hardware) -> None:
        self._mac = mac
        self._last: _Watched | None = None

    def faces(self) -> FindsFaces:
        return self._mac.faces()

    def device(self, chosen: str | None, clock: Callable[[], float]) -> Device:
        self._last = _Watched(self._mac.device(chosen, clock), clock)
        return self._last

    def last_use(self) -> str:
        return "" if self._last is None else self._last.told()


class _Watched:
    """A camera as macOS offers it, whose frames are noted on their way: when they were taken,
    and for the first seconds how bright they are."""

    WAKES_UP = 5.0

    def __init__(self, device: Device, clock: Callable[[], float]) -> None:
        self._device, self._clock = device, clock
        self._opened = 0.0
        self._first: float | None = None
        self._last = 0.0
        self._many = 0
        self._light: list[tuple[float, float]] = []
        self._took: float | None = None

    def prepare(self, enough: Any) -> None:
        self._device.prepare(enough)

    def start(self, deliver: Callable[[Frame], None]) -> None:
        def noted(frame: Frame) -> None:
            if self._first is None:
                self._first = frame.at
            self._last, self._many = frame.at, self._many + 1
            if frame.at - self._first < self.WAKES_UP:
                self._light.append((frame.at, float(frame.luma[::16, ::16].mean())))
            deliver(frame)

        self._opened = self._clock()
        self._device.start(noted)

    def trouble(self) -> Lost | None:
        return self._device.trouble()

    def stop(self) -> None:
        begun = self._clock()
        self._device.stop()
        self._took = self._clock() - begun

    def told(self) -> str:
        if self._first is None or self._many < 2:
            return "The camera sent no picture."
        final = self._light[-1][1]
        unlike = [at for at, light in self._light if abs(light - final) > 0.05 * final]
        settled = 0.0 if not unlike else unlike[-1] - self._first
        pace = (self._many - 1) / (self._last - self._first)
        return (
            f"The first picture came after {self._first - self._opened:.1f} s, and its light was "
            f"right {settled:.1f} s later. {pace:.4f} pictures a second. macOS took "
            f"{self._took or 0.0:.1f} s to release the camera." + lamps(pace)
        )


def lamps(pace: float) -> str:
    """If a lamp that trembles would look like a breath at this pace, say so."""

    said = ""
    for often in LAMPS:
        seems = abs(often - round(often / pace) * pace)
        if A_BREATH[0] <= seems <= A_BREATH[1]:
            said += (
                f" At this pace a lamp that trembles {often} times a second seems to do so "
                f"{60 * seems:.0f} times a minute, and that may be taken for a breath."
            )
    return said


# -- what it draws --------------------------------------------------------------------


def camera_power(
    rounds: int,
    minutes: int,
    ask: Ask,
    device: Callable[[int], Device],
    *,
    drawn: Callable[[], Drawn | None] = drawn_so_far,
    wait: Callable[[float], None] = time.sleep,
) -> int:
    """The camera off and on by turns, at two paces, and what the whole Mac draws."""

    paces = (None, 30, None, 15)
    each = minutes + 1
    if not agreed(
        f"This opens the camera {2 * rounds} times for up to {each} minutes each, and the green "
        "light is on meanwhile.\nPull the plug, set the brightness of the display to a fixed "
        "value, close what you can, and leave the Mac alone until it is through "
        f"(at most {len(paces) * rounds * each} minutes).",
        ask,
    ):
        return 1
    if drawn() is None:
        print("This Mac has no battery that could measure it.")
        return 1
    watts: dict[int | None, list[float]] = {}
    for _ in range(rounds):
        for pace in paces:
            session = None
            if pace is not None:
                limit = 60.0 * (each + 1)
                session = Session(device(pace), lambda _: True, longest=limit, clock=now)
                session.open()
            try:
                found = _mean(minutes, drawn, wait)
            finally:
                released = session is None or session.close(2.0)
            if not released:
                print("The camera was not released.")
                return 1
            if session is not None and session.lost != "closed":
                print(f"The camera was lost: {session.lost}")
                return 1
            watts.setdefault(pace, []).append(found)
            print(f"{'off' if pace is None else f'{pace} a second':12s} {found:6.2f} W", flush=True)
    idle = statistics.mean(watts[None])
    for pace in (30, 15):
        more = [each - idle for each in watts[pace]]
        print(
            f"{pace} pictures a second cost {statistics.mean(more):.2f} W more, by round "
            + ", ".join(f"{each:.2f}" for each in more)
        )
    return 0


def _mean(
    minutes: int, drawn: Callable[[], Drawn | None], wait: Callable[[float], None]
) -> float:
    """What the Mac draws. The battery tells its sum once a minute. The first time that is
    partly about what was before, so it is only where the counting begins."""

    def next_sum() -> Drawn:
        was = drawn()
        for _ in range(150):
            wait(1.0)
            told = drawn()
            if told is not None and told != was:
                return told
        raise SystemExit("The battery does not tell any more what it has given.")

    begin = end = next_sum()
    for _ in range(minutes):
        end = next_sum()
    return end.since(begin)
