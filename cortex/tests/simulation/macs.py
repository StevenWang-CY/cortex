"""Several Macs under stress: real nodes, the real relay, a hostile world.

``Node`` and ``Relay`` run here unchanged. Around them, lids close, networks
drop, clocks are wrong and drift, processes die between a write and a send,
and a person moves from one Mac to another, pauses, resumes and gets on with
work. Now and then a Mac is let in, shut out while it is away, or says goodbye.
After every event the promises in ``check`` must hold; once the world heals,
the ones in ``finish``.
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
from cortex.link.node import Node
from cortex.link.outcome import Belonging, Changed, Instant, Left, LeftOff, Outcome, Trouble
from cortex.link.relay import Relay
from cortex.link.roster import Roster, found
from cortex.link.shared import DAY_MS, HOUR_MS, INTERRUPTIONS, MONEY, Pause, Shared, Written

RELAY = "relay"
SPACE = "5" * 32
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
    keys: Keyring
    """In the Keychain, which is written before the disk and restored with it."""
    node: Node | None = None
    line: str | None = None
    lines: int = 0
    last_input: int = -10_000_000
    backup: tuple[dict[str, Any], Keyring] | None = None


@dataclass
class Deeds:
    """What really happened, seen from outside. The Macs cannot look here."""

    spoke: list[tuple[int, str]] = field(default_factory=list)
    paid: list[tuple[int, int]] = field(default_factory=list)
    restored: list[tuple[int, dict[str, int]]] = field(default_factory=list)
    """When a Mac went back to a backup, and the shares it held at that time. It
    forgets what it used since then, so out of touch it may use them once more.
    The fault model names this exception; every other way over a limit is an error."""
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
        """The Macs that take part, or do not know yet that they no longer do."""
        self.macs = self._link_up()
        self.by_id = {mac.identity.mac: name for name, mac in self.macs.items()}
        self.waiting_at: dict[str, str] = {}
        """Macs at a meeting place, by name, and where the person said yes."""
        self.going: set[str] = set()
        """Macs somebody shut out, or that are saying goodbye."""
        self.parting: set[str] = set()
        self.gone: dict[str, Mac] = {}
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
            self._switch_on(name)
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
        roster = Roster.read([found(first)])
        for name in self.names[1:]:
            roster = roster.after(roster.letting_in(identities[name].card(), first))
        chain = list(roster.statements)
        self.relay_disk = {f"roster/{n:04d}": s for n, s in enumerate(chain, start=1)}
        return {
            name: Mac(name, identity, {"roster": chain}, _KEYS)
            for name, identity in identities.items()
        }

    def _switch_on(self, name: str) -> None:
        tape = self.world.tape
        offset, drift = tape.pick([0, 0, -90_000, 90_000]), tape.pick([0, 0, 200, -200])
        self.world.machine(name, offset_ms=offset, drift_ppm=drift, uptime_ms=UPTIME_MS)
        self._wake(name)

    def _instant(self, name: str) -> Instant:
        machine = self.world.machines[name]
        now = self.world.now
        return Instant(EPOCH + machine.wall(now), machine.steady(now))

    def _wake(self, name: str) -> None:
        """Start the process from what is on disk, and dial the relay."""

        mac = self.macs[name]
        mac.node = Node(
            space=SPACE, audience=AUDIENCE, identity=mac.identity, keyring=mac.keys,
            kept=copy.deepcopy(mac.disk), now=self._instant(name), limits=LIMITS,
            alone=self.alone[name], request_ceiling=REQUEST_CEILING,
        )
        if self.short_logs:
            mac.node.books.checkpoint_every, mac.node.books.snapshot_every = 5, 3
        mac.line = None
        if name in self.parting:
            # The service remembers that the person wanted to leave.
            self._at(name, lambda node, now: node.leave(now))

    def _wake_relay(self, *, unwatched: bool = True) -> Relay:
        relay = Relay(
            SPACE, copy.deepcopy(self.relay_disk), unwatched=unwatched,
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
        troubles = {
            "looks around": self._tick(name),
            "sleeps": self._close_lid(name, warned=True),
            "sleeps unwarned": self._close_lid(name, warned=False),
            "dies": self._die(name),
            "restarts": self._restart(name),
            "loses network": self._part(name),
        }
        if name in self.parting:
            return troubles
        company: dict[str, Callable[[], None]] = {}
        if len(self.names) + len(self.waiting_at) < 5 and len(self.by_id) < 7:
            company["lets one in"] = self._let_in(name)
        if len(set(self.names) - self.going) > 2:
            company["shuts one out"] = self._shut_out(name)
            company["says goodbye"] = self._say_goodbye(name)
        return troubles | company | {
            "person": self._sit_down(name),
            "speaks": self._speak(name),
            "pays": self._pay(name),
            "limit": self._change_limit(name),
            "pause": self._pause(name),
            "resume": self._resume(name),
            "goal": self._goal(name),
            "leaves off": self._leave_off(name),
            "back to a backup": self._restore(name),
        }

    def _pass_time(self) -> None:
        """Mostly small steps, sometimes right past the end of a grant or a window."""

        tape = self.world.tape
        relay = self.relay
        since = max(0, self._relay_wall() - relay._wall)
        until = relay._floor["until"] - relay._passed - since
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
            if outcome.keys is not None:
                mac.keys = outcome.keys
                self.world.may_crash(name, "keys kept, nothing else")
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
            if outcome.hang_up and name in self.macs:
                self._hang_up(name)
        except Crash:
            # A disk that refuses the write ends the same way: whoever drives a
            # node throws it away then, because its memory is ahead of the disk.
            self._hang_up(name)
            self._wake(name)
            return False
        return True

    def _hear(self, name: str, news: object) -> None:
        if isinstance(news, Belonging):
            self._welcome_guests(name, news.macs)
        shut_out = isinstance(news, Trouble) and news.what == "unlinked" and name in self.going
        if shut_out or (isinstance(news, Left) and name in self.parting):
            self._forget_the_link(name)
        elif isinstance(news, Trouble):
            clock = news.what == "clocks disagree" and self.world.machines[RELAY].offset_ms != 0
            if not clock:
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
                return node.share(Shared(goal=Written(title, node.stamp(now))), now)

            self._at(name, work)

        return act

    def _leave_off(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.count += 1
            offer = {"n": self.count} if self.world.tape.draw(5) != 4 else None
            self._at(name, lambda node, now: node.left_off(offer, now))

        return act

    # -- who belongs -------------------------------------------------------

    def _let_in(self, name: str) -> Callable[[], None]:
        """The person links a new Mac and says yes on this one."""

        def act() -> None:
            guest = f"mac{len(self.by_id) + 1}"
            card = _identity(guest).card()
            self.by_id[card.mac] = guest
            self.waiting_at[guest] = name
            self.world.note(name, f"lets {guest} in")
            self._at(name, lambda node, now: node.link(card))

        return act

    def _welcome_guests(self, host: str, macs: frozenset[str]) -> None:
        """Hand the keys and the roster to whoever still waits at the meeting place."""

        node = self.macs[host].node
        assert node is not None
        for guest in [guest for guest, at in self.waiting_at.items() if at == host]:
            identity = _identity(guest)
            if identity.mac in macs:
                del self.waiting_at[guest]
                disk = {"roster": node.roster}
                self.macs[guest] = Mac(guest, identity, disk, node.keyring)
                self.names.append(guest)
                self.alone[guest] = self.world.tape.pick(["quiet", "share"])
                self._switch_on(guest)

    def _shut_out(self, name: str) -> Callable[[], None]:
        def act() -> None:
            others = [other for other in self.names if other != name and other not in self.going]
            other = self.world.tape.pick(others)
            self.going.add(other)
            self.world.note(name, f"shuts {other} out")
            gone = self.macs[other].identity.mac
            self._at(name, lambda node, now: node.unlink(gone))

        return act

    def _say_goodbye(self, name: str) -> Callable[[], None]:
        def act() -> None:
            self.going.add(name)
            self.parting.add(name)
            self.world.note(name, "says goodbye")
            self._at(name, lambda node, now: node.leave(now))

        return act

    def _forget_the_link(self, name: str) -> None:
        """This Mac knows that it does not belong any more. The story goes on without it."""

        self.world.note(name, "is on its own")
        self._hang_up(name)
        self.gone[name] = self.macs.pop(name)
        self.names.remove(name)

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
                mac.backup = copy.deepcopy(mac.disk), mac.keys
                self.world.note(name, "backs up")
                return
            self.world.note(name, "goes back to its backup", "crash")
            self._hang_up(name)
            disk, keys = mac.backup
            mac.disk = copy.deepcopy(disk)
            if self.world.tape.draw(2) == 1:
                # Sometimes the Keychain comes back with it, sometimes not.
                mac.keys = keys
            purses = mac.disk.get("purses", {})
            held = {name: purses[name]["units"] for name in LIMITS if name in purses}
            self.deeds.restored.append((self.world.now, held))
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

    def _relay_dies(self, *offsets: int) -> None:
        """The relay's computer starts again. Its clock may be hours off now."""

        machine = self.world.machines[RELAY]
        machine.offset_ms = self.world.tape.pick(offsets or [0, 0, 0, 8 * HOUR_MS, -8 * HOUR_MS])
        self.world.note(RELAY, f"restarts, {machine.offset_ms // HOUR_MS} h off", "crash")
        for name in self.names:
            self._hang_up(name, tell_relay=False)
        self.relay = self._wake_relay()

    def _relay_wall(self) -> int:
        return EPOCH + self.world.machines[RELAY].wall(self.world.now)

    # -- the wire ----------------------------------------------------------

    def _awake_relay(self) -> Relay:
        if self.relay_naps:
            lines = {line: self.relay.describe(line) for line in list(self.relay._lines)}
            # A nap right after a new start does not make the start any older.
            self.relay = self._wake_relay(unwatched=self.relay._unwatched)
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
        self.waiting_at = {guest: at for guest, at in self.waiting_at.items() if at != name}
        self.world.reconnect(name)
        if mac.node is not None:
            mac.node.disconnected()
        if line is not None and tell_relay:
            self._relay_does(self._awake_relay().disconnect(line, self._relay_wall()))

    def _arrive(self, flight: Flight) -> Callable[[], None]:
        def act() -> None:
            line, message = self.world.receive(flight)
            if flight.target == RELAY:
                relay = self._awake_relay()
                self._relay_does(relay.receive(line, message, self._relay_wall()))
                return
            mac = self.macs.get(flight.target)
            if mac is None or mac.line != line:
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
        if spoke > self.deeds.most_allowed + self._held_again(INTERRUPTIONS, HOUR_MS):
            raise Broken("the limit holds", f"{spoke} interruptions in the hour before {now}")
        paid = sum(cost for at, cost in self.deeds.paid if at > now - DAY_MS)
        if paid > LIMITS[MONEY] + self._held_again(MONEY, DAY_MS):
            raise Broken("the limit holds", f"{paid} spent in the day before {now}")
        tokens = [token for token, _ in self.deeds.heads]
        if tokens != sorted(tokens):
            raise Broken("no old news", f"the head went backwards: {self.deeds.heads}")

    def _held_again(self, name: str, window_ms: int) -> int:
        since = self.world.now - window_ms
        return sum(held.get(name, 0) for at, held in self.deeds.restored if at > since)

    def finish(self) -> None:
        self.world.heal()
        if self.world.machines[RELAY].offset_ms:
            self._relay_dies(0)
        for name in self.names:
            self.world.machines[name].asleep = False
        for _ in range(8):
            self._settle_down()
            self._let_time_pass(20_000)
        self._nobody_lingers()
        # The closing scene: nothing is paused any more, and the person gets up
        # and sits down at another Mac.
        *others, last = self.names
        self._resume(last)()
        self._settle_down()
        self._sit_down(others[0])()
        self._settle_down()
        if self.world.tape.draw(3) == 2:
            # Its process dies, and the next one does not know what it was given.
            self._die(others[0])()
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
        for name in list(self.names):
            self._tick(name)()

    def _settle_down(self) -> None:
        """Deliver everything on its way, and everything said in answer to it."""

        for name in list(self.names):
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

    def _nobody_lingers(self) -> None:
        """Whoever was shut out or left is out for everybody, and has no key for what follows."""

        roster = self.relay._roster
        for name in self.names:
            node = self.macs[name].node
            assert node is not None
            if node.macs != roster.cards.keys() or node.unlinking:
                raise Broken("gone means gone", f"{name} still counts {node.macs}")
            if any(info.value.left and mac in node.macs for mac, info in node.state.macs.items()):
                raise Broken("gone means gone", f"{name} has not shown out who said goodbye")
            for mac, end in roster.ended.items():
                if node.replica.tip(mac) != end:
                    raise Broken("everyone agrees", f"{name} has not read {mac} to its end")
        for name, mac in self.gone.items():
            if mac.identity.mac not in roster.ended:
                raise Broken("gone means gone", f"{name} is still in the roster")
            if roster.epoch in mac.keys.epochs:
                raise Broken("gone means gone", f"{name} has the key of those who stayed")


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
    return Identity(seed.hex()[:32], seed, hashlib.sha256(seed).digest())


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
    "lets one in": [0, 0, 1],
    "shuts one out": [0, 0, 1],
    "says goodbye": [0, 0, 0, 1],
    "loses network": [0, 0, 3],
    "relay dies": [0, 0, 1],
}

__all__ = ["DAY_MS", "INTERRUPTIONS", "LinkStory"]
