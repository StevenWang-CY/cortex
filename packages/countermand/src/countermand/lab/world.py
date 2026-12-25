"""A small universe that can be run again exactly.

``World`` holds true time, machines with imperfect clocks, a network, and the
record of what happened. Nothing in here reads the real clock, opens a socket
or starts a thread, so the same tape always tells the same story.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from countermand.lab.tape import Tape

NoteKind = Literal["mark", "send", "arrive", "lost", "crash", "sleep", "wake"]


class Broken(AssertionError):
    """A promise did not hold. ``promise`` names it; the text says how."""

    def __init__(self, promise: str, detail: str) -> None:
        super().__init__(f"{promise}: {detail}")
        self.promise = promise
        self.detail = detail


class Crash(BaseException):
    """The simulated process died here.

    Derives from ``BaseException`` so code under test cannot swallow it with
    ``except Exception``: a real power cut is not catchable either.
    """


@dataclass(slots=True)
class Weather:
    """How unkind this world is. Every field at rest describes a perfect one."""

    ordered: bool = True
    """Messages between two ends arrive in order, and a replaced connection
    takes whatever was still in flight with it, as with one TCP connection."""
    duplicate: float = 0.0
    lose: float = 0.0
    crash: float = 0.0

    def some_of(self, tape: Tape) -> Weather:
        """Keep a random part of the misfortune for this run.

        When every fault is always possible, each run is a similar blur of all
        of them and some orders of events are never reached. Leaving out a few
        kinds per run is known as swarm testing and finds more.
        """

        return Weather(
            ordered=self.ordered,
            duplicate=self.duplicate if tape.chance(0.6) else 0.0,
            lose=self.lose if tape.chance(0.6) else 0.0,
            crash=self.crash if tape.chance(0.6) else 0.0,
        )


@dataclass(frozen=True, slots=True)
class Note:
    """One line of the record."""

    at: int
    who: str
    kind: NoteKind
    text: str
    flight: int | None = None


@dataclass(slots=True)
class Machine:
    """A computer with its own idea of time.

    ``wall`` can be wrong and can jump. ``steady`` counts every millisecond
    including sleep, at a rate that may drift. ``awake`` stops while the lid is
    closed, which is how ``time.monotonic()`` behaves on macOS. Both of these
    begin again when the machine restarts.
    """

    name: str
    offset_ms: int = 0
    drift_ppm: int = 0
    uptime_ms: int = 0
    """How long it had been running when the story began."""
    asleep: bool = False
    _slept_ms: int = 0
    _started_at: int = 0

    def wall(self, now: int) -> int:
        return now + self.offset_ms + now * self.drift_ppm // 1_000_000

    def steady(self, now: int) -> int:
        since = now - self._started_at
        return self.uptime_ms + since + since * self.drift_ppm // 1_000_000

    def awake(self, now: int) -> int:
        return self.steady(now) - self._slept_ms

    def restart(self, now: int) -> None:
        """Switch off and on again. Whatever counted from the start is lost."""

        self.uptime_ms = self._slept_ms = 0
        self._started_at = now
        self.asleep = False


@dataclass(slots=True)
class Flight:
    """One message on its way."""

    id: int
    source: str
    target: str
    body: Any
    sent_at: int
    label: str = ""


@dataclass(slots=True)
class World:
    """True time, machines, the network and the record, driven by one tape."""

    tape: Tape
    weather: Weather = field(default_factory=Weather)
    now: int = 0
    calm: bool = False
    machines: dict[str, Machine] = field(default_factory=dict)
    in_flight: list[Flight] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    _blocked: set[frozenset[str]] = field(default_factory=set)
    _next_flight: int = 0

    # -- the record --------------------------------------------------------

    def note(
        self, who: str, text: str, kind: NoteKind = "mark", flight: int | None = None
    ) -> None:
        self.notes.append(Note(self.now, who, kind, text, flight))

    # -- time --------------------------------------------------------------

    def machine(
        self, name: str, *, offset_ms: int = 0, drift_ppm: int = 0, uptime_ms: int = 0
    ) -> Machine:
        machine = Machine(name, offset_ms, drift_ppm, uptime_ms)
        self.machines[name] = machine
        return machine

    def pass_time(self, milliseconds: int) -> None:
        if milliseconds < 0:
            raise ValueError("true time only moves forward")
        before = self.now
        self.now += milliseconds
        for machine in self.machines.values():
            if machine.asleep:
                machine._slept_ms += machine.steady(self.now) - machine.steady(before)

    # -- faults ------------------------------------------------------------

    def may_crash(self, who: str, where: str) -> None:
        """Mark a point where the process could die; raise ``Crash`` if it does."""

        if not self.calm and self.tape.chance(self.weather.crash):
            self.note(who, where, "crash")
            raise Crash(where)

    def block(self, one: str, other: str) -> None:
        self._blocked.add(frozenset((one, other)))

    def unblock(self, one: str, other: str) -> None:
        self._blocked.discard(frozenset((one, other)))

    def reachable(self, one: str, other: str) -> bool:
        return frozenset((one, other)) not in self._blocked

    def heal(self) -> None:
        """Stop all misfortune. What is already in flight still arrives."""

        self.calm = True
        self._blocked.clear()

    # -- the network -------------------------------------------------------

    def send(self, source: str, target: str, body: Any, label: str = "") -> None:
        copies = 1
        if not self.calm:
            if self.tape.chance(self.weather.lose):
                self.note(source, label, "lost")
                return
            if self.tape.chance(self.weather.duplicate):
                copies = 2
        for _ in range(copies):
            self._next_flight += 1
            flight = Flight(self._next_flight, source, target, body, self.now, label)
            self.in_flight.append(flight)
            self.note(source, label, "send", flight.id)

    def arrivals(self) -> list[Flight]:
        """Everything that could arrive next, oldest first."""

        ready: list[Flight] = []
        seen: set[tuple[str, str]] = set()
        for flight in self.in_flight:
            pair = (flight.source, flight.target)
            if self.weather.ordered and pair in seen:
                continue
            seen.add(pair)
            machine = self.machines.get(flight.target)
            if machine is not None and machine.asleep:
                continue
            if self.reachable(*pair):
                ready.append(flight)
        return ready

    def receive(self, flight: Flight) -> Any:
        self.in_flight.remove(flight)
        self.note(flight.target, flight.label, "arrive", flight.id)
        return flight.body

    def reconnect(self, end: str) -> None:
        """Replace the connection to ``end``.

        On an ordered path the old connection takes its messages with it. On
        any other path they may still turn up later.
        """

        if self.weather.ordered:
            self.in_flight = [f for f in self.in_flight if end not in (f.source, f.target)]


def lanes(notes: Iterable[Note]) -> list[str]:
    """Every participant in the record, in order of first appearance."""

    return list(dict.fromkeys(note.who for note in notes))
