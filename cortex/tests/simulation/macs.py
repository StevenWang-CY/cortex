"""Several Macs under stress: real nodes, the real relay, a hostile world.

``Node`` and ``Relay`` run here unchanged. Around them, lids close, networks
drop, clocks are wrong and drift, processes die between a write and a send,
and a person moves from one Mac to another, pauses, resumes and gets on with
work. After every event the promises in ``check`` must hold; once the world
heals, the ones in ``finish``.
"""

from __future__ import annotations

import copy
import functools
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from countermand.lab import Broken, Crash, Flight, Move, Tape, Weather, World

from cortex.link.envelope import Card, Identity, Keyring
from cortex.link.node import Changed, Instant, LeftOff, Node, Outcome, Trouble, found
from cortex.link.relay import Relay, follow_roster
from cortex.link.shared import DAY_MS, HOUR_MS, INTERRUPTIONS, MONEY, Pause, Shared, Written

RELAY = "relay"
HANG_UP = "(hangs up)"
AUDIENCE = "relay.example"
EPOCH = 1_900_000_000_000
UPTIME_MS = 7_000_000
LIMITS = {INTERRUPTIONS: 3, MONEY: 1_000_000}
REQUEST_CEILING = 300_000


@dataclass
class Mac:
    """One computer: what survives a crash, and what does not."""

    name: str
    identity: Identity
    disk: dict[str, Any]
    node: Node | None = None
    line: str | None = None
    lines: int = 0
    last_input: int = -10_000_000
    backup: dict[str, Any] | None = None


@dataclass
class Deeds:
    """What really happened, seen from outside. The Macs cannot look here."""

    spoke: list[tuple[int, str]] = field(default_factory=list)
    paid: list[tuple[int, int]] = field(default_factory=list)
    restored: list[int] = field(default_factory=list)
    """When a Mac went back to a backup. It forgets what it used since then, so
    out of touch it may use one step of its share a second time. The fault model
    names this exception; every other way over a limit is an error."""
    most_allowed: int = LIMITS[INTERRUPTIONS]
    heads: list[tuple[int, str]] = field(default_factory=list)
    pauses: dict[str, tuple[str, int]] = field(default_factory=dict)
    lifted: set[str] = field(default_factory=set)


class LinkStory:
    """A few hours in the life of somebody's Macs."""

    def __init__(self, tape: Tape, weather: Weather, *, macs: int = 2) -> None:
        remember_signatures()
        self.world = World(tape, weather.some_of(tape))
        self.deeds = Deeds()
        self.relay_disk: dict[str, Any] = {}
        self.names = [f"mac{index + 1}" for index in range(macs)]
        self.macs = self._link_up()
        self.by_id = {mac.identity.mac: name for name, mac in self.macs.items()}
        self.alone = {name: tape.pick(["quiet", "share"]) for name in self.names}
        # Logs are summed up after hundreds of entries in life. Here sometimes
        # after a handful, or no run would ever get that far.
        self.short_logs = tape.pick([False, True])
        # Some hosts forget the relay between any two messages and build it
        # again from its records. Nobody may be able to tell.
        self.relay_naps = tape.pick([False, True])
        self.nonces = iter(range(1, 1_000_000))
        self.relay = self._wake_relay()
        self.waiting: dict[str, list[tuple[str, dict[str, int]]]] = defaultdict(list)
        for name in self.names:
            offset = tape.pick([0, 0, -90_000, 90_000])
            drift = tape.pick([0, 0, 200, -200])
            self.world.machine(name, offset_ms=offset, drift_ppm=drift, uptime_ms=UPTIME_MS)
            self._wake(name)
        self.world.machine(RELAY)
        self.often = {kind: tape.pick(weights) for kind, weights in _TEMPERAMENT.items()}
        self.count = 0
        self._ordinary_morning()

    # -- setting up --------------------------------------------------------

    def _ordinary_morning(self) -> None:
        """Everything connects and settles before anything goes wrong.

        Trouble in the first second of a link is rare in life and hides the
        trouble worth finding, which needs grants and shares already in use.
        """

        calm, self.world.calm = self.world.calm, True
        for name in self.names:
            self._dial(name)()
        self._sit_down(self.names[0])()
        for _ in range(3):
            while arrivals := self.world.arrivals():
                self._arrive(arrivals[0])()
            self.world.pass_time(11_000)
            for name in self.names:
                self._tick(name)()
        self.world.calm = calm

    def _link_up(self) -> dict[str, Mac]:
        identities = {name: _identity(name) for name in self.names}
        first = identities[self.names[0]]
        keys = _KEYS
        roster = [found(first)]
        founder = Node(
            space="space", audience=AUDIENCE, identity=first, keyring=keys,
            kept={"roster": roster}, now=Instant(EPOCH, 0), limits=LIMITS,
        )
        for name in self.names[1:]:
            founder._roster.append(founder.link(identities[name].card()))
        roster = founder._roster
        follow_roster(roster)
        self.relay_disk = {f"roster/{n:04d}": s for n, s in enumerate(roster, start=1)}
        self.keys = keys
        return {
            name: Mac(name, identity, {"roster": roster}) for name, identity in identities.items()
        }

    def _instant(self, name: str) -> Instant:
        machine = self.world.machines[name]
        now = self.world.now
        return Instant(EPOCH + machine.wall(now), machine.steady(now))

    def _wake(self, name: str) -> None:
        """Start the process from what is on disk, and dial the relay."""

        mac = self.macs[name]
        mac.node = Node(
            space="space", audience=AUDIENCE, identity=mac.identity, keyring=self.keys,
            kept=copy.deepcopy(mac.disk), now=self._instant(name), limits=LIMITS,
            alone=self.alone[name], request_ceiling=REQUEST_CEILING,
        )
        if self.short_logs:
            mac.node.checkpoint_every, mac.node.snapshot_every = 5, 3
        mac.line = None

    def _wake_relay(self, *, unwatched: bool = True) -> Relay:
        relay = Relay(
            "space", copy.deepcopy(self.relay_disk), unwatched=unwatched,
            nonce=lambda: f"nonce{next(self.nonces)}",
        )
        if self.short_logs:
            relay.absent_ms = HOUR_MS // 4
        return relay

    # -- what can happen ---------------------------------------------------

    def moves(self) -> Sequence[Move]:
        often = self.often
        moves = [Move(f.label, self._arrive(f), 8) for f in self.world.arrivals()]
        moves.append(Move("time passes", self._pass_time, 5))
        for name, mac in self.macs.items():
            if self.world.machines[name].asleep:
                moves.append(Move(f"{name} wakes", self._open_lid(name), 4))
                continue
            if not self.world.reachable(name, RELAY):
                moves.append(Move(f"{name} finds the network", self._rejoin(name), 4))
            elif mac.line is None:
                moves.append(Move(f"{name} dials", self._dial(name), 12))
            for kind, act in self._deeds(name).items():
                if often[kind]:
                    moves.append(Move(f"{name}: {kind}", act, often[kind]))
        if often["relay dies"]:
            moves.append(Move("the relay restarts", self._relay_dies, often["relay dies"]))
        return moves

    def _deeds(self, name: str) -> dict[str, Callable[[], None]]:
        return {
            "looks around": self._tick(name),
            "person": self._sit_down(name),
            "speaks": self._speak(name),
            "pays": self._pay(name),
            "limit": self._change_limit(name),
            "pause": self._pause(name),
            "resume": self._resume(name),
            "goal": self._goal(name),
            "leaves off": self._leave_off(name),
            "sleeps": self._close_lid(name, warned=True),
            "sleeps unwarned": self._close_lid(name, warned=False),
            "dies": self._die(name),
            "restarts": self._restart(name),
            "back to a backup": self._restore(name),
            "loses network": self._part(name),
        }

    def _pass_time(self) -> None:
        """Mostly small steps, sometimes right past the end of a grant or a window."""

        tape = self.world.tape
        until = self.relay._floor["until"] - EPOCH - self.world.now
        edges = [max(1, until - 1_500), max(1, until + 1_500)] if until > 0 else [200, 2_000]
        self.world.pass_time(
            tape.pick([200, 2_000, 11_000, *edges, 47_000, 100_000, 600_000, 1_900_000])
        )

    # -- a Mac acts --------------------------------------------------------

    def _at(self, name: str, work: Callable[[Node, Instant], Outcome]) -> bool:
        """Do something on a Mac: keep first, then send, and maybe die between.

        True if the Mac lived through it, so that it may act on the outcome.
        """

        mac = self.macs[name]
        assert mac.node is not None
        try:
            outcome = work(mac.node, self._instant(name))
            self.world.may_crash(name, "before keeping")
            for key, value in outcome.keep.items():
                if value is None:
                    mac.disk.pop(key, None)
                else:
                    mac.disk[key] = copy.deepcopy(value)
            self.world.may_crash(name, "kept, not sent")
            for message in outcome.send:
                if mac.line is not None:
                    self.world.send(name, RELAY, (mac.line, copy.deepcopy(message)), message["op"])
            for news in outcome.news:
                self._hear(name, news)
        except Crash:
            # A disk that refuses the write ends the same way: whoever drives a
            # node throws it away then, because its memory is ahead of the disk.
            self._hang_up(name)
            self._wake(name)
            return False
        return True

    def _hear(self, name: str, news: object) -> None:
        if isinstance(news, Trouble) and news.what not in {"clock is wrong"}:
            raise Broken("no false alarms", f"{name}: {news.what} {news.detail}")
        if isinstance(news, LeftOff):
            offer = "nothing" if news.workspace is None else news.workspace["n"]
            self.world.note(name, f"sees head {offer}")
        if isinstance(news, Changed):
            self.world.note(name, f"hears from {self.by_id[news.by]}")

    def _tick(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self._at(name, lambda node, now: node.tick(now))

        return act

    def _sit_down(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.macs[name].last_input = self.world.now
            self.world.note(name, "person here")

            def work(node: Node, now: Instant) -> Outcome:
                node.touched(now)
                return node.tick(now)

            self._at(name, work)

        return act

    def _speak(self, name: str) -> Callable[[], None]:
        def act() -> None:
            allowed = False
            person_here = self.world.tape.draw(4) != 3

            def work(node: Node, now: Instant) -> Outcome:
                nonlocal allowed
                if person_here:
                    node.touched(now)
                verdict, outcome = node.speak("suggestion", now)
                allowed = verdict.may
                return outcome

            if self._at(name, work) and allowed:
                self.deeds.spoke.append((self.world.now, name))
                self.world.note(name, "speaks")

        return act

    def _pay(self, name: str) -> Callable[[], None]:
        """A request to a model: set the most aside, ask, then settle the bill."""

        def act() -> None:
            granted = False

            def work(node: Node, now: Instant) -> Outcome:
                nonlocal granted
                granted, outcome = node.reserve(REQUEST_CEILING, now)
                return outcome

            if not self._at(name, work) or not granted:
                return
            cost = self.world.tape.pick([10_000, REQUEST_CEILING])
            self.deeds.paid.append((self.world.now, cost))
            self.world.note(name, f"pays {cost}")
            self._at(name, lambda node, now: node.settle(REQUEST_CEILING, cost, now))

        return act

    def _change_limit(self, name: str) -> Callable[[], None]:
        def act() -> None:
            units = self.world.tape.pick([2, 1, 4])
            self.deeds.most_allowed = max(self.deeds.most_allowed, units)
            self.world.note(name, f"limit {units}")
            self._at(name, lambda node, now: node.set_limits({INTERRUPTIONS: units}, now))

        return act

    def _pause(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.count += 1
            pause_id = f"p{self.count}"
            minutes = self.world.tape.pick([None, 30])

            def work(node: Node, now: Instant) -> Outcome:
                until = None if minutes is None else now.wall_ms + minutes * 60_000
                before = set(node.state.pauses_in_force(now.wall_ms))
                out = node.pause(pause_id, Pause("pause", now.wall_ms, until), now)
                self.deeds.pauses[pause_id] = (name, self.world.now)
                self.deeds.lifted |= before
                return out

            self.world.note(name, f"pause {pause_id}")
            self._at(name, work)

        return act

    def _resume(self, name: str) -> Callable[[], None]:
        def act() -> None:
            def work(node: Node, now: Instant) -> Outcome:
                self.deeds.lifted |= set(node.state.pauses_in_force(now.wall_ms))
                return node.resume(now)

            self.world.note(name, "resume")
            self._at(name, work)

        return act

    def _goal(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.count += 1
            title = f"goal {self.count}"

            def work(node: Node, now: Instant) -> Outcome:
                at = node.replica.clock.stamp(now.wall_ms)
                return node.share(Shared(goal=Written(title, at)), now)

            self._at(name, work)

        return act

    def _leave_off(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.count += 1
            offer = {"n": self.count} if self.world.tape.draw(5) != 4 else None
            self._at(name, lambda node, now: node.left_off(offer, now))

        return act

    # -- misfortune --------------------------------------------------------

    def _close_lid(self, name: str, *, warned: bool) -> Callable[[], None]:
        def act() -> None:
            self.world.note(name, "sleeps", "sleep")
            if warned:
                self._at(name, lambda node, now: node.going_to_sleep(now))
            self.world.machines[name].asleep = True

        return act

    def _open_lid(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.world.machines[name].asleep = False
            self.world.note(name, "wakes", "wake")
            node = self.macs[name].node
            if node is not None and self.world.tape.draw(3) != 2:
                node.woke()

        return act

    def _die(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.world.note(name, "process dies", "crash")
            self._hang_up(name)
            self._wake(name)

        return act

    def _restart(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.world.note(name, "restarts", "crash")
            self._hang_up(name)
            self.world.pass_time(self.world.tape.pick([30_000, 400_000]))
            self.world.machines[name].restart(self.world.now)
            self._wake(name)

        return act

    def _restore(self, name: str) -> Callable[[], None]:
        """Time Machine: keep a copy of the disk now, or go back to the last one."""

        def act() -> None:
            mac = self.macs[name]
            if mac.backup is None:
                mac.backup = copy.deepcopy(mac.disk)
                self.world.note(name, "backs up")
                return
            self.world.note(name, "goes back to its backup", "crash")
            self._hang_up(name)
            mac.disk = copy.deepcopy(mac.backup)
            self.deeds.restored.append(self.world.now)
            self._wake(name)

        return act

    def _part(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.world.note(name, "network lost", "lost")
            self.world.block(name, RELAY)
            self._hang_up(name)

        return act

    def _rejoin(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.world.unblock(name, RELAY)

        return act

    def _relay_dies(self) -> None:
        self.world.note(RELAY, "restarts", "crash")
        for name in self.names:
            self._hang_up(name, tell_relay=False)
        self.relay = self._wake_relay()

    # -- the wire ----------------------------------------------------------

    def _awake_relay(self) -> Relay:
        if self.relay_naps:
            lines = {line: self.relay.describe(line) for line in list(self.relay._lines)}
            self.relay = self._wake_relay(unwatched=False)
            for line, known in lines.items():
                assert known is not None
                self.relay.resume(line, *known)
        return self.relay

    def _dial(self, name: str) -> Callable[[], None]:
        def act() -> None:
            mac = self.macs[name]
            assert mac.node is not None
            mac.lines += 1
            mac.line = f"{name}#{mac.lines}"
            self._relay_does(self._awake_relay().connect(mac.line, AUDIENCE))

        return act

    def _hang_up(self, name: str, *, tell_relay: bool = True) -> None:
        mac = self.macs[name]
        line, mac.line = mac.line, None
        self.world.reconnect(name)
        if mac.node is not None:
            mac.node.disconnected()
        if line is not None and tell_relay:
            self._relay_does(self._awake_relay().disconnect(line, EPOCH + self.world.now))

    def _arrive(self, flight: Flight) -> Callable[[], None]:
        def act() -> None:
            line, message = self.world.receive(flight)
            if flight.target == RELAY:
                relay = self._awake_relay()
                self._relay_does(relay.receive(line, message, EPOCH + self.world.now))
                return
            mac = self.macs[flight.target]
            if mac.line != line:
                return
            if message["op"] == HANG_UP:
                self._hang_up(flight.target, tell_relay=False)
                return
            self._at(flight.target, lambda node, now: node.receive(message, now))

        return act

    def _relay_does(self, outcome: Any) -> None:
        for key, value in outcome.keep.items():
            if value is None:
                self.relay_disk.pop(key, None)
            else:
                self.relay_disk[key] = copy.deepcopy(value)
            if key == "head" and value is not None:
                self.deeds.heads.append((value["token"], self.by_id[value["mac"]]))
        for line, message in outcome.send:
            self._to_mac(line, message)
        for page in outcome.pages:
            entries = [
                raw
                for key, raw in sorted(self.relay_disk.items())
                if key.startswith("entry/")
                and raw["seq"] > page.after.get(raw["mac"], 0)
                and page.only in (None, raw["mac"])
            ]
            most = 2 if self.short_logs else 1_000
            if entries:
                letter = {"op": "entries", "entries": entries[:most], "more": len(entries) > most}
                self._to_mac(page.line, letter)
        for line in outcome.close:
            # What was said before hanging up still arrives first.
            self._to_mac(line, {"op": HANG_UP})

    def _to_mac(self, line: str, message: dict[str, Any]) -> None:
        self.world.send(RELAY, line.split("#")[0], (line, copy.deepcopy(message)), message["op"])

    # -- the promises ------------------------------------------------------

    def check(self) -> None:
        now = self.world.now
        holding = [
            name
            for name, mac in self.macs.items()
            if mac.node is not None and mac.node.floor.held(self._instant(name).steady_ms)
        ]
        if len(holding) > 1:
            raise Broken("one voice at a time", f"{holding} all hold the floor at {now}")
        spoke = sum(at > now - HOUR_MS for at, _ in self.deeds.spoke)
        forgot = sum(at > now - HOUR_MS for at in self.deeds.restored)
        if spoke > self.deeds.most_allowed + forgot:
            raise Broken("the limit holds", f"{spoke} interruptions in the hour before {now}")
        paid = sum(cost for at, cost in self.deeds.paid if at > now - DAY_MS)
        forgot = sum(at > now - DAY_MS for at in self.deeds.restored)
        if paid > LIMITS[MONEY] + forgot * REQUEST_CEILING:
            raise Broken("the limit holds", f"{paid} spent in the day before {now}")
        tokens = [token for token, _ in self.deeds.heads]
        if tokens != sorted(tokens):
            raise Broken("no old news", f"the head went backwards: {self.deeds.heads}")

    def finish(self) -> None:
        self.world.heal()
        for name in self.names:
            self.world.machines[name].asleep = False
        for _ in range(6):
            self._settle_down()
            self._let_time_pass(20_000)
        # The closing scene: nothing is paused any more, and the person gets up
        # and sits down at another Mac.
        *others, last = self.names
        self._resume(last)()
        self._settle_down()
        self._sit_down(others[0])()
        self._settle_down()
        self._let_time_pass(12_000)
        self._sit_down(last)()
        self._settle_down()
        node = self.macs[last].node
        if node is None or not node.floor.held(self._instant(last).steady_ms):
            raise Broken("the floor follows the person", f"{last} is in use and may not speak")
        unsent = {name: mac.node.unsent for name, mac in self.macs.items() if mac.node}
        if any(unsent.values()):
            raise Broken("everything arrives", f"still unsent: {unsent}")
        self._everyone_agrees()

    def _let_time_pass(self, milliseconds: int) -> None:
        self.world.pass_time(milliseconds)
        for name in self.names:
            self._tick(name)()

    def _settle_down(self) -> None:
        """Deliver everything on its way, and everything said in answer to it."""

        for name in self.names:
            if self.macs[name].line is None:
                self._dial(name)()
        delivered = 0
        while arrivals := self.world.arrivals():
            self._arrive(self.world.tape.pick(arrivals))()
            self.check()
            delivered += 1
            if delivered > 60 * len(self.names) + 4 * len(self.relay_disk):
                raise Broken("the talking stops", f"{delivered} messages without a pause")

    def _everyone_agrees(self) -> None:
        states = {
            name: mac.node.state for name, mac in self.macs.items() if mac.node is not None
        }
        first = next(iter(states.values()))
        for name, state in states.items():
            if state != first:
                raise Broken("everyone agrees", f"{name} differs from {self.names[0]}")
        now = max(self._instant(name).wall_ms for name in self.names)
        for pause_id in self.deeds.pauses:
            kept = first.pauses.get(pause_id)
            if kept is None or pause_id in self.deeds.lifted or not kept.covers(now):
                continue
            if pause_id in first.lifted:
                raise Broken("a pause nobody lifted stands", f"{pause_id} was lifted unseen")


def remember_signatures() -> None:
    """Check and make each distinct signature once.

    Ed25519 is deterministic and has its own tests. Repeating the same check in
    every replay of a run was a third of all the time spent here.
    """

    if getattr(Card.verify, "remembered", False):
        return
    real_verify, real_sign, real_card = Card.verify, Identity.sign, Identity.card
    verified: set[tuple[bytes, str, bytes, bytes]] = set()

    def verify(self: Card, purpose: str, content: bytes, signature: bytes) -> None:
        key = (self.signing, purpose, content, signature)
        if key not in verified:
            real_verify(self, purpose, content, signature)
            verified.add(key)

    verify.remembered = True  # type: ignore[attr-defined]
    Card.verify = verify  # type: ignore[method-assign]
    Identity.sign = functools.lru_cache(maxsize=200_000)(real_sign)  # type: ignore[method-assign,assignment]
    Identity.card = functools.lru_cache(maxsize=64)(real_card)  # type: ignore[method-assign,assignment]


def _identity(name: str) -> Identity:
    """The same keys every run, so that a tape replays to the same bytes."""

    import hashlib

    seed = hashlib.sha256(name.encode()).digest()
    return Identity(name + "-" + seed.hex()[:8], seed, hashlib.sha256(seed).digest())


_KEYS = Keyring({1: bytes(range(32))})

_TEMPERAMENT: dict[str, list[int]] = {
    # How often each thing happens is itself a matter of luck, so that one run
    # is all lids and trains and another is somebody hopping between two desks.
    # The first choice is the calm one.
    "looks around": [2, 6],
    "person": [2, 8, 20],
    "speaks": [0, 6, 20],
    "pays": [0, 0, 6],
    "limit": [0, 0, 1],
    "pause": [0, 0, 2],
    "resume": [0, 2],
    "goal": [0, 1, 3],
    "leaves off": [0, 0, 8],
    "sleeps": [0, 0, 3],
    "sleeps unwarned": [0, 0, 4],
    "dies": [0, 0, 4],
    "restarts": [0, 0, 2],
    "back to a backup": [0, 0, 0, 1],
    "loses network": [0, 0, 3],
    "relay dies": [0, 0, 1],
}

__all__ = ["DAY_MS", "INTERRUPTIONS", "LinkStory"]
