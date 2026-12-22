"""One Mac's end of the link, without any input or output.

A :class:`Node` is told what happened (a message came, time passed, the person
paused) and answers with an :class:`Outcome`: what to keep, what to send, and
what the rest of Cortex should know. Whoever drives it must keep first and send
second, and must throw the node away and build it again if keeping fails: the
node's memory is already ahead by then. Nothing here opens a socket or reads a
clock, so the simulator runs this very class through crashes, sleep and lost
connections.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from cortex.link import shared_json
from cortex.link.chain import NO_ENTRY, Entry, Forked, OutOfTurn, Replica, Tip
from cortex.link.envelope import (
    Card,
    Identity,
    Keyring,
    SealBroken,
    canonical,
    decode,
    encode,
    seal,
    unseal,
)
from cortex.link.floor import Floor
from cortex.link.purse import two_purses
from cortex.link.relay import (
    ACTIVE_MS,
    FLOOR_MS,
    HEAD_MS,
    LEAD_MS,
    PROTOCOL,
    fingerprint,
    follow_roster,
    greeting,
)
from cortex.link.shared import DAY_MS, HOUR_MS, INTERRUPTIONS, MONEY, Pause, Shared, Written
from cortex.link.stamps import ClockTooFarAhead, Stamp

AT_HAND_MS = 60_000
"""A Mac touched this recently is worth asking the floor for. Out of touch with
the others it may speak only then: nobody types on two keyboards at once."""

READING_MS = 30 * 60_000
"""A Mac keeps the floor this long without a touch. The person may be reading.
Should they turn up at another Mac, that one asks and this one steps back."""

SNAPSHOT_EVERY = 64
CHECKPOINT_EVERY = 400
KEEP_SENT = 256
"""How many of its own entries a Mac keeps after the relay has them, in case
the relay loses its last few writes to a power cut."""

SHARE_AGAIN_MS = 60_000
FALLING_ASLEEP_MS = 60_000
"""After saying goodbye a Mac asks for nothing. If it then does not sleep after
all, and nobody says so, it takes part again after this long."""

Alone = Literal["quiet", "share"]
"""What a linked Mac does when it cannot reach the others: stay quiet, or use
the small share of the hourly limit it already holds."""


@dataclass(frozen=True, slots=True)
class Instant:
    """Now, on both clocks: what the wall says, and time that counts sleep."""

    wall_ms: int
    steady_ms: int


@dataclass(frozen=True, slots=True)
class Changed:
    """Another Mac changed something that is shared."""

    by: str
    change: Shared


@dataclass(frozen=True, slots=True)
class LeftOff:
    """Where the person left off on another Mac. ``None``: nothing to offer."""

    mac: str
    at_ms: int
    workspace: Mapping[str, Any] | None


@dataclass(frozen=True, slots=True)
class FloorMoved:
    """Another Mac speaks now, or this one does, or nobody."""

    holder: str | None


@dataclass(frozen=True, slots=True)
class Presence:
    """Which Macs are connected, and when the others last were."""

    here: frozenset[str]
    seen_ms: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class Trouble:
    """Something only a person can put right."""

    what: Literal["clock is wrong", "unlinked", "needs update", "broken entry", "relay differs"]
    mac: str
    detail: str = ""


News = Changed | LeftOff | FloorMoved | Presence | Trouble


@dataclass(slots=True)
class Outcome:
    """Keep ``keep``, all of it or none. Then send ``send``. Then tell ``news``."""

    keys: Keyring | None = None
    """New shared keys. They go to the Keychain, before anything else is kept."""
    keep: dict[str, Any] = field(default_factory=dict)
    send: list[dict[str, Any]] = field(default_factory=list)
    news: list[News] = field(default_factory=list)

    def then(self, other: Outcome) -> Outcome:
        self.keys = other.keys or self.keys
        self.keep.update(other.keep)
        self.send.extend(other.send)
        self.news.extend(other.news)
        return self


@dataclass(frozen=True, slots=True)
class Verdict:
    """Whether Cortex may interrupt now, and in words why not."""

    may: bool
    why: Literal["", "paused", "elsewhere", "not here", "enough", "out of touch"] = ""


class Node:
    """One linked Mac."""

    def __init__(
        self,
        *,
        space: str,
        audience: str,
        identity: Identity,
        keyring: Keyring,
        kept: Mapping[str, Any],
        now: Instant,
        limits: Mapping[str, int | None],
        alone: Alone = "quiet",
        request_ceiling: int = 250_000,
    ) -> None:
        self.space = space
        self.audience = audience
        self.alone: Alone = alone
        self._own_limits = dict(limits)
        self._roster: list[dict[str, Any]] = list(kept.get("roster", []))
        cards = follow_roster(self._roster) if self._roster else {identity.mac: identity.card()}
        self.replica = _remember(space, identity, keyring, cards, kept)
        self._log = {
            (entry.mac, entry.seq): entry
            for entry in (Entry.from_json(raw) for key, raw in kept.items() if _is_entry(key))
        }
        self._since_snapshot = 0
        self._covered = max((_covers(entry) for entry in self._log.values()), default=0)
        self.confirmed = 0
        """The last entry of its own that this Mac knows the relay to have."""
        self.floor = Floor(identity.mac)
        self.purses = two_purses(request_ceiling=request_ceiling)
        if "purses" in kept:
            for name, purse in self.purses.items():
                purse.remember(kept["purses"][name], _elapsed(kept["purses"], now), now.steady_ms)
        self._asked_for: dict[str, tuple[int, int]] = {}
        self._asked_at: dict[str, int] = {}
        self.connection: Literal["down", "proving", "up"] = "down"
        self.here: frozenset[str] = frozenset()
        self.seen: dict[str, int] = {}
        self.head: LeftOff | None = None
        self._head_token = 0
        self._idle_since = now.steady_ms - AT_HAND_MS
        self._leaving: int | None = None
        self._catching_up_to = 0
        self._waiting = [shared_json.from_json(raw) for raw in kept.get("waiting") or []]
        for change in self._waiting:
            self.replica.state = self.replica.state.merge(change)
        self._restarting: tuple[str, int] | None = None
        self._refused_entry = False
        self.checkpoint_every = CHECKPOINT_EVERY
        self.snapshot_every = SNAPSHOT_EVERY

    # -- reading -----------------------------------------------------------

    @property
    def mac(self) -> str:
        return self.replica.mac

    @property
    def state(self) -> Shared:
        return self.replica.state

    @property
    def macs(self) -> set[str]:
        return set(self.replica.cards)

    @property
    def unsent(self) -> int:
        """How many of this Mac's own changes the relay does not have yet."""

        return self.replica.tip(self.mac).seq - self.confirmed

    def limit(self, name: str) -> int | None:
        shared = self.state.limits.get(name)
        return self._own_limits.get(name) if shared is None else shared.value

    def offered(self, now: Instant) -> LeftOff | None:
        """Where the person left off elsewhere, while that is still today's news."""

        head = self.head
        if head is None or head.workspace is None or head.mac == self.mac:
            return None
        return head if now.wall_ms - head.at_ms < HEAD_MS else None

    def may_speak(self, now: Instant) -> Verdict:
        """Whether this Mac may interrupt the person at this moment."""

        if self.state.quiet(now.wall_ms) is not None:
            return Verdict(False, "paused")
        if len(self.macs) > 1 and not self.floor.held(now.steady_ms):
            if self.connection == "up":
                return Verdict(False, "elsewhere")
            if self.alone == "quiet":
                return Verdict(False, "out of touch")
            if now.steady_ms - self._idle_since > AT_HAND_MS:
                return Verdict(False, "not here")
        if self._left(INTERRUPTIONS, now) < 1:
            return Verdict(False, "enough")
        return Verdict(True)

    def _left(self, name: str, now: Instant) -> int:
        """What this Mac may still use. All of the limit is its own if it is the only one."""

        whole = self.limit(name)
        if whole is None:
            return 1 << 53
        return self.purses[name].left(now.steady_ms, whole if len(self.macs) <= 1 else None)

    # -- things the person or Cortex does ----------------------------------

    def speak(self, kind: str, now: Instant) -> tuple[Verdict, Outcome]:
        """Take one interruption from the share. Keep the outcome, then speak."""

        verdict = self.may_speak(now)
        out = Outcome()
        if verdict.may:
            whole = self.limit(INTERRUPTIONS)
            if whole is not None:
                own = whole if len(self.macs) <= 1 else None
                self.purses[INTERRUPTIONS].spend(1, now.steady_ms, own)
            self._keep_purses(now, out)
            self._look_after_shares(now, out)
            out.then(self.share(Shared(marks={(self.mac, now.wall_ms): kind}), now))
        return verdict, out

    def reserve(self, micros: int, now: Instant) -> tuple[bool, Outcome]:
        """Set money aside before a paid request."""

        out = Outcome()
        whole = self.limit(MONEY)
        if whole is None:
            return True, out
        own = whole if len(self.macs) <= 1 else None
        granted = self.purses[MONEY].spend(max(1, micros), now.steady_ms, own)
        if granted:
            self._keep_purses(now, out)
        return granted, out

    def settle(self, reserved: int, cost: int, now: Instant) -> Outcome:
        """Replace what was set aside with what it really cost."""

        out = Outcome()
        if self.limit(MONEY) is not None:
            self.purses[MONEY].correct(max(1, reserved), cost, now.steady_ms)
            self._keep_purses(now, out)
            self._look_after_shares(now, out)
        if cost:
            hour = now.wall_ms // HOUR_MS
            so_far = self.state.spent.get((self.mac, hour), 0)
            out.then(self.share(Shared(spent={(self.mac, hour): so_far + cost}), now))
        return out

    def share(self, change: Shared, now: Instant) -> Outcome:
        """Write a change into this Mac's log and pass it on."""

        out = Outcome()
        if not change:
            return out
        if self._catching_up_to:
            # Writing now would claim a place in the log that is already taken.
            self._waiting.append(change)
            self.replica.state = self.replica.state.merge(change)
            out.keep["waiting"] = [shared_json.to_json(change) for change in self._waiting]
            return out
        self._write(self.replica.compose(change, now.wall_ms), out)
        return out

    def pause(self, name: str, pause: Pause, now: Instant) -> Outcome:
        """Pause everywhere. Replaces whatever pause this Mac knows of."""

        lifted = dict.fromkeys(self.state.pauses_in_force(now.wall_ms), now.wall_ms)
        out = self.share(Shared(pauses={name: pause}, lifted=lifted), now)
        self._step_back(now, out)
        return out

    def resume(self, now: Instant) -> Outcome:
        """Lift the pauses this Mac knows of. One made elsewhere just now stands."""

        lifted = dict.fromkeys(self.state.pauses_in_force(now.wall_ms), now.wall_ms)
        self.floor.person_is_back()
        return self.share(Shared(lifted=lifted), now)

    def set_limits(self, limits: Mapping[str, int | None], now: Instant) -> Outcome:
        """Change limits for every Mac. Each one is written separately."""

        stamp = self.replica.clock.stamp(now.wall_ms)
        out = self.share(
            Shared(limits={name: Written(units, stamp) for name, units in limits.items()}), now
        )
        self._look_after_shares(now, out)
        return out

    def left_off(self, workspace: Mapping[str, Any] | None, now: Instant) -> Outcome:
        """Offer this Mac's workspace to the others, or take the offer back.

        Only the Mac with the floor may offer. Any Mac may withdraw its own.
        """

        out = Outcome()
        if self.connection != "up" or len(self.macs) <= 1:
            return out
        keys = self.replica.keyring
        head = {"mac": self.mac, "token": self.floor.token, "epoch": keys.epoch}
        if workspace is None:
            out.send.append({"op": "head", **head, "box": None})
        elif self.floor.held(now.steady_ms):
            box = seal(
                keys.for_head(keys.epoch),
                {"at": now.wall_ms, "workspace": dict(workspace)},
                canonical({**head, "space": self.space}),
            )
            out.send.append({"op": "head", **head, "box": encode(box)})
        return out

    # -- coming and going --------------------------------------------------

    def going_to_sleep(self, now: Instant) -> Outcome:
        """The lid is closing. Give back the floor and the shares at once.

        From here on nothing is asked for, although it may take macOS half a
        minute to really fall asleep.
        """

        out = Outcome()
        self._step_back(now, out)
        self._leaving = now.steady_ms
        for name in self.purses:
            self._ask_for_share(name, working=self.alone == "share", now=now, out=out)
        return out

    def woke(self) -> None:
        """The Mac is awake, or never slept after all."""

        self._leaving = None

    def disconnected(self) -> None:
        self.connection = "down"
        self.here = frozenset()
        self.floor.lost_touch()
        self._restarting = None
        self._refused_entry = False
        self._asked_for.clear()
        self._asked_at.clear()

    def touched(self, now: Instant, idle_ms: int = 0) -> None:
        """The person used this Mac, ``idle_ms`` ago."""

        since = now.steady_ms - max(0, idle_ms)
        if since - self._idle_since > LEAD_MS:
            self.floor.person_is_back()
        self._idle_since = max(self._idle_since, since)

    def tick(self, now: Instant) -> Outcome:
        """Look after the floor, the shares and the log. Call every few seconds."""

        out = Outcome()
        if self._leaving is not None and now.steady_ms - self._leaving < FALLING_ASLEEP_MS:
            return out
        self._leaving = None
        if self.connection != "up" or len(self.macs) <= 1:
            return out
        if self.state.quiet(now.wall_ms) is not None:
            self._step_back(now, out)
        else:
            idle = now.steady_ms - self._idle_since
            here = idle < (READING_MS if self.floor.held(now.steady_ms) else AT_HAND_MS)
            if self.floor.wants_to_ask(here, now.steady_ms):
                out.send.append(self.floor.ask(idle, now.steady_ms))
        self._look_after_shares(now, out)
        if self._refused_entry:
            self._refused_entry = False
            out.send.append({"op": "fetch", "after": self._places()})
        self._look_after_log(now, out)
        return out

    def _step_back(self, now: Instant, out: Outcome) -> None:
        given = self.floor.give_up(now.steady_ms)
        if given is not None:
            out.news.append(FloorMoved(None))
            if self.connection == "up":
                out.send.append(given)

    # -- messages ----------------------------------------------------------

    def receive(self, message: Mapping[str, Any], now: Instant) -> Outcome:
        """Take in one message from the relay."""

        out = Outcome()
        handler = _HANDLERS.get(str(message.get("op")))
        if handler is not None:
            getattr(self, handler)(message, now, out)
        return out

    def _on_prove(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        if message["v"] != PROTOCOL:
            out.news.append(Trouble("needs update", self.mac, f"relay speaks {message['v']}"))
            return
        if message["audience"] != self.audience:
            out.news.append(Trouble("relay differs", self.mac, str(message["audience"])[:200]))
            return
        self.connection = "proving"
        proof = self.replica.identity.sign(
            "hello", greeting(self.space, str(message["nonce"]), self.audience)
        )
        hello: dict[str, Any] = {"op": "hello", "mac": self.mac}
        if len(self._roster) == 1:
            hello = {"op": "found", "statement": self._roster[0]}
        out.send.append({**hello, "proof": encode(proof), "token": self.floor.token})

    def _on_welcome(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self.connection = "up"
        if not self._follow(list(message["roster"]), out):
            return
        self._on_presence(message, now, out)
        self.floor.hear({**message["floor"], "n": None}, now.steady_ms)
        self._meet_own_tip(message["tips"].get(self.mac, [0, NO_ENTRY]), now, out)
        if not self._catching_up_to:
            self._write_waiting(now, out)
        out.send.append({"op": "fetch", "after": self._places()})
        if message["head"] is not None:
            self._on_head(message["head"], now, out)
        out.then(self.tick(now))

    def _meet_own_tip(self, theirs: Iterable[Any], now: Instant, out: Outcome) -> None:
        """Compare what the relay has of this Mac's log with this Mac's own copy."""

        seq, digest = theirs
        own = self.replica.tip(self.mac)
        self.confirmed = min(seq, own.seq)
        if seq > own.seq:
            self._catch_up(seq, now, out)
            return
        known = own.digest if seq == own.seq else self._digest_at(seq)
        if known is not None and known != digest:
            self._read_own_log_again(seq, now, out)
            return
        for missing in range(seq + 1, own.seq + 1):
            entry = self._log.get((self.mac, missing))
            if entry is not None:
                out.send.append({"op": "append", "entry": entry.to_json()})

    def _catch_up(self, seq: int, now: Instant, out: Outcome) -> None:
        """This Mac remembers less than it did: it was restored from a backup.

        It reads the missing part back before writing anything, and assumes
        that its shares were used up.
        """

        self._catching_up_to = seq
        for name, purse in self.purses.items():
            purse.forget_everything(self.limit(name) or 0, now.steady_ms)
        self._keep_purses(now, out)

    def _read_own_log_again(self, seq: int, now: Instant, out: Outcome) -> None:
        """This Mac was restored from a backup and then wrote something offline.

        Its log now says two things in one place. The relay's version stands.
        What was written here is not lost: it is written again after that one,
        and since changes merge, writing something twice does no harm.
        """

        mine = [entry for (mac, _), entry in self._log.items() if mac == self.mac]
        again = Shared()
        for entry in mine:
            again = again.merge(self.replica.read_kept(entry).change)
            del self._log[self.mac, entry.seq]
            out.keep[_entry_key(self.mac, entry.seq)] = None
        if again:
            self._waiting.append(again)
            out.keep["waiting"] = [shared_json.to_json(change) for change in self._waiting]
        self.replica.tips[self.mac] = Tip()
        self.confirmed = 0
        out.keep["snapshot"] = self._snapshot()
        self._catch_up(seq, now, out)

    def _digest_at(self, seq: int) -> str | None:
        if seq == 0:
            return NO_ENTRY
        entry = self._log.get((self.mac, seq))
        if entry is not None:
            return entry.digest
        following = self._log.get((self.mac, seq + 1))
        return following.previous if following is not None else None

    def _on_kept(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self.confirmed = max(self.confirmed, int(message["seq"]))

    def _on_refused(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        if message.get("to") == "append" and message["why"] == "out of turn":
            self._meet_own_tip(message["tip"], now, out)
            if self._catching_up_to:
                out.send.append({"op": "fetch", "after": self._places()})
        elif message.get("to") == "share" and message["why"] == "old":
            for name, purse in self.purses.items():
                if self._label(name) == message["purse"]:
                    purse.catch_up(int(message["n"]))
                    self._asked_for.pop(name, None)
            self._look_after_shares(now, out)
        elif message.get("to") == "hello" and message["why"] == "not linked":
            # The relay may say so, but only the signed roster can prove it.
            self._follow(list(message["roster"]), out)

    # -- the logs ----------------------------------------------------------

    def _on_entries(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        starting_over = self._restarting is not None
        was_quiet = self.state.quiet(now.wall_ms) is not None
        for raw in message["entries"]:
            try:
                entry = Entry.from_json(raw)
                news = (
                    self._restart(entry, now, out)
                    if self._restarting is not None
                    else self.replica.read(entry, now.wall_ms)
                )
            except OutOfTurn:
                self._refused_entry = True
                continue
            except ClockTooFarAhead as error:
                mac = str(raw.get("mac"))
                out.news.append(Trouble("clock is wrong", mac, str(error.ahead_ms)))
                continue
            except Forked as error:
                if error.mac == self.mac:
                    self._read_own_log_again(int(raw["seq"]), now, out)
                    out.send.append({"op": "fetch", "after": self._places()})
                    return
                out.news.append(Trouble("relay differs", error.mac, "history"))
                continue
            except (SealBroken, shared_json.Unreadable, ValueError) as error:
                out.news.append(Trouble("broken entry", str(raw.get("mac")), str(error)[:200]))
                continue
            if news is None:
                continue
            self._take_in(entry, out)
            self.replica.add(news)
            self._keep_progress(now, out)
            if news.newer:
                out.news.append(Trouble("needs update", self.mac, ", ".join(sorted(news.newer))))
            if entry.covers is not None:
                # The relay may drop what this one contains once all have it.
                out.send.append({"op": "read", "upto": self._places()})
            if entry.mac == self.mac:
                # It came from the relay, so the relay has it.
                self.confirmed = max(self.confirmed, entry.seq)
            else:
                out.news.append(Changed(entry.mac, news.change))
                if news.change.limits:
                    self._look_after_shares(now, out)
        quiet = self.state.quiet(now.wall_ms) is not None
        if quiet and not was_quiet:
            self._step_back(now, out)
        elif was_quiet and not quiet:
            self.floor.person_is_back()
        if starting_over and self._restarting is None:
            # The summary is in. What came after it is still to be read.
            out.send.append({"op": "fetch", "after": self._places()})
        elif message["more"]:
            out.send.append({"op": "fetch", "after": self._places()})
        if self._catching_up_to and self.replica.tip(self.mac).seq >= self._catching_up_to:
            self._catching_up_to = 0
            self._write_waiting(now, out)

    def _write_waiting(self, now: Instant, out: Outcome) -> None:
        """Write down what was changed while this Mac was still catching up."""

        waiting, self._waiting = self._waiting, []
        if waiting:
            out.keep["waiting"] = None
        for change in waiting:
            self._write(self.replica.compose(change, now.wall_ms), out)

    def _on_start_over(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        """Too much was tidied away to follow entry by entry. A summary comes next."""

        self._restarting = (str(message["by"]), int(message["seq"]))

    def _restart(self, entry: Entry, now: Instant, out: Outcome) -> Any:
        if (entry.mac, entry.seq) != self._restarting:
            return None
        news = self.replica.restart_from(entry, now.wall_ms)
        own, read_of_mine = self.replica.tip(self.mac), news.seen.get(self.mac, Tip())
        unread = [
            self.replica.read_kept(mine).change
            for (mac, seq), mine in sorted(self._log.items())
            if mac == self.mac and seq > read_of_mine.seq
        ]
        self._restarting = None
        self.confirmed = max(self.confirmed, read_of_mine.seq)
        self.replica.tips = {**news.seen, self.mac: own if own.seq > read_of_mine.seq else read_of_mine}
        self.replica.state = Shared()
        for change in [*unread, *self._waiting]:
            self.replica.state = self.replica.state.merge(change)
        self._since_snapshot = self.snapshot_every
        return news

    def _write(self, entry: Entry, out: Outcome) -> None:
        news = self.replica.read_kept(entry)
        self._take_in(entry, out)
        self.replica.add(news)
        out.keep["clock"] = self.replica.clock.last.to_json()
        if self.connection == "up":
            out.send.append({"op": "append", "entry": entry.to_json()})

    def _take_in(self, entry: Entry, out: Outcome) -> None:
        self._log[entry.mac, entry.seq] = entry
        out.keep[_entry_key(entry.mac, entry.seq)] = entry.to_json()
        self._since_snapshot += 1
        self._covered = max(self._covered, _covers(entry))

    def _keep_progress(self, now: Instant, out: Outcome) -> None:
        """Write down how far the logs were read, and now and then the sum of it."""

        out.keep["clock"] = self.replica.clock.last.to_json()
        if self._since_snapshot < self.snapshot_every:
            return
        self._since_snapshot = 0
        self.replica.state = self.replica.state.prune(now.wall_ms)
        out.keep["snapshot"] = self._snapshot()
        for mac, seq in list(self._log):
            needed = mac == self.mac and seq > self.confirmed - KEEP_SENT
            if not needed and seq <= self.replica.tip(mac).seq:
                del self._log[mac, seq]
                out.keep[_entry_key(mac, seq)] = None

    def _snapshot(self) -> dict[str, Any]:
        return {
            "tips": {mac: [tip.seq, tip.digest] for mac, tip in self.replica.tips.items()},
            "state": shared_json.to_json(self.replica.state),
        }

    def _look_after_log(self, now: Instant, out: Outcome) -> None:
        """Every few hundred entries, sum them up so that the old ones may go.

        One of the connected Macs does it for all. Should two think it is their
        turn, there are two sums, which is wasteful but not wrong.
        """

        total = sum(self._places().values())
        if (
            self._catching_up_to
            or min(self.here, default="") != self.mac
            or total - self._covered < self.checkpoint_every
        ):
            return
        self.replica.state = self.replica.state.prune(now.wall_ms)
        try:
            entry = self.replica.checkpoint(now.wall_ms)
        except ValueError:
            # More than fits into one entry. The logs simply stay long.
            self._covered = total
            return
        self._write(entry, out)
        self._since_snapshot = self.snapshot_every
        self._keep_progress(now, out)

    def _places(self) -> dict[str, int]:
        return self.replica.have()

    # -- floor, presence, head ---------------------------------------------

    def _on_floor(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        before = self.floor.holder
        self.floor.hear(dict(message), now.steady_ms)
        if self.floor.holder != before:
            out.news.append(FloorMoved(self.floor.holder))
            self._look_after_shares(now, out)
        # React to the announcement, never to this Mac's own idea of the floor:
        # one announcement then causes at most one request from each Mac.
        announced_free = message["holder"] is None and message.get("n") is None
        idle = now.steady_ms - self._idle_since
        if (
            announced_free
            and idle < ACTIVE_MS
            and self._leaving is None
            and self.state.quiet(now.wall_ms) is None
            and self.floor.may_take_free_floor(now.steady_ms)
        ):
            out.send.append(self.floor.ask(idle, now.steady_ms))

    def _on_please_yield(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        if message["token"] == self.floor.token and now.steady_ms - self._idle_since >= LEAD_MS:
            self._step_back(now, out)

    def _on_presence(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self.here = frozenset(str(mac) for mac in message["here"])
        self.seen = {str(mac): int(at) for mac, at in message["seen"].items()}
        out.news.append(Presence(self.here, dict(self.seen)))

    def _on_head(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        mac, token, epoch = str(message["mac"]), int(message["token"]), int(message["epoch"])
        if mac not in self.replica.cards:
            return
        if message["box"] is None:
            if self.head is not None and self.head.mac == mac:
                self.head = LeftOff(mac, self.head.at_ms, None)
                out.news.append(self.head)
            return
        if token < self._head_token:
            return
        bound = canonical({"mac": mac, "token": token, "epoch": epoch, "space": self.space})
        try:
            opened = unseal(
                self.replica.keyring.for_head(epoch), decode(message["box"]), bound
            )
        except SealBroken as error:
            out.news.append(Trouble("broken entry", mac, str(error)[:200]))
            return
        self._head_token = token
        self.head = LeftOff(mac, int(opened["at"]), dict(opened["workspace"]))
        if self.offered(now) is not None:
            out.news.append(self.head)

    # -- shares ------------------------------------------------------------

    def _look_after_shares(self, now: Instant, out: Outcome) -> None:
        """Hold what was used and, while the person works here, one step more."""

        if self.connection != "up" or len(self.macs) <= 1 or self._leaving is not None:
            return
        working = self.floor.holder == self.mac or self.alone == "share"
        for name, purse in self.purses.items():
            whole = self.limit(name)
            if whole is None:
                continue
            want = purse.wanted(working, whole, now.steady_ms)
            changed = self._asked_for.get(name) != (want, whole)
            running_out = purse.good_until - now.steady_ms < self._hold_ms(name) // 2
            short = purse.units < want or (want > 0 and running_out)
            due = now.steady_ms - self._asked_at.get(name, -SHARE_AGAIN_MS) >= SHARE_AGAIN_MS
            if changed or (short and due):
                self._ask_for_share(name, working=working, now=now, out=out)

    def _ask_for_share(self, name: str, *, working: bool, now: Instant, out: Outcome) -> None:
        """Ask the relay. A lowered share must be kept before the relay hears of it."""

        whole, purse = self.limit(name), self.purses[name]
        if whole is None:
            return
        want = purse.wanted(working, whole, now.steady_ms)
        request = purse.ask(want, whole, self._hold_ms(name), now.steady_ms)
        self._keep_purses(now, out)
        self._asked_for[name] = (want, whole)
        self._asked_at[name] = now.steady_ms
        if self.connection == "up" and len(self.macs) > 1:
            shared = self.state.limits.get(name)
            since = [0, 0, "-"] if shared is None else shared.at.to_json()
            out.send.append({**request, "purse": self._label(name), "since": since})

    def _hold_ms(self, name: str) -> int:
        """How long a share stays good without the relay.

        Money must last through a day out of touch. A Mac that stays quiet out
        of touch needs its interruptions no longer than it has the floor.
        """

        return 2 * FLOOR_MS if name == INTERRUPTIONS and self.alone == "quiet" else DAY_MS

    def _on_share(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        for name, purse in self.purses.items():
            if self._label(name) == message["purse"] and purse.hear(message):
                self._keep_purses(now, out)

    def _label(self, name: str) -> str:
        return self.replica.keyring.label(f"purse/{name}")

    def _keep_purses(self, now: Instant, out: Outcome) -> None:
        out.keep["purses"] = {
            "wall": now.wall_ms,
            "steady": now.steady_ms,
            **{name: purse.to_json(now.steady_ms) for name, purse in self.purses.items()},
        }

    # -- who belongs -------------------------------------------------------

    def _on_roster(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self._follow([*self._roster, dict(message["statement"])], out)
        self._look_after_shares(now, out)

    def _follow(self, roster: list[dict[str, Any]], out: Outcome) -> bool:
        """Adopt a longer roster if it continues the one already trusted."""

        if len(roster) < len(self._roster) or roster[: len(self._roster)] != self._roster:
            out.news.append(Trouble("relay differs", self.mac, "roster"))
            return False
        try:
            cards = follow_roster(roster)
        except SealBroken as error:
            out.news.append(Trouble("relay differs", self.mac, str(error)[:200]))
            return False
        if self.mac not in cards:
            out.news.append(Trouble("unlinked", self.mac))
            return False
        for statement in roster[len(self._roster) :]:
            handed = statement.get("keys")
            if isinstance(handed, Mapping) and self.mac in handed:
                epoch = int(statement["epoch"])
                key = self.replica.identity.open_from(decode(handed[self.mac]), f"epoch/{epoch}")
                self.replica.keyring = self.replica.keyring.with_epoch(epoch, key)
                out.keys = self.replica.keyring
        if len(roster) > len(self._roster):
            self._roster = roster
            self.replica.cards = cards
            out.keep["roster"] = roster
        return True

    def link(self, card: Card) -> dict[str, Any]:
        """A signed statement that another Mac belongs here now."""

        return self._statement({"adds": card.to_json()})

    def unlink(self, mac: str) -> dict[str, Any]:
        """A signed statement that a Mac no longer belongs, with a new key.

        The key goes to each remaining Mac, sealed for it alone. What the
        departing Mac already read cannot be taken back; it learns nothing new.
        """

        ring = self.replica.keyring.next()
        secret = ring.epochs[ring.epoch]
        staying = {name: card for name, card in self.replica.cards.items() if name != mac}
        return self._statement(
            {
                "removes": mac,
                "epoch": ring.epoch,
                "keys": {
                    name: encode(card.hand_over(secret, f"epoch/{ring.epoch}"))
                    for name, card in staying.items()
                },
            }
        )

    def _statement(self, content: dict[str, Any]) -> dict[str, Any]:
        body = {
            "n": len(self._roster) + 1,
            "prev": fingerprint(self._roster[-1]) if self._roster else NO_ENTRY,
            "by": self.mac,
            **content,
        }
        signature = self.replica.identity.sign("roster", canonical(body))
        return {**body, "sig": encode(signature)}


_HANDLERS = {
    "prove": "_on_prove",
    "welcome": "_on_welcome",
    "refused": "_on_refused",
    "kept": "_on_kept",
    "entries": "_on_entries",
    "start over": "_on_start_over",
    "floor": "_on_floor",
    "please yield": "_on_please_yield",
    "presence": "_on_presence",
    "head": "_on_head",
    "share": "_on_share",
    "roster": "_on_roster",
}


def _entry_key(mac: str, seq: int) -> str:
    return f"entry/{mac}/{seq:010d}"


def _is_entry(key: str) -> bool:
    return key.startswith("entry/")


def _covers(entry: Entry) -> int:
    """How many entries this one makes unnecessary. Zero unless a checkpoint."""

    return 0 if entry.covers is None else sum(entry.covers.values())


def found(identity: Identity) -> dict[str, Any]:
    """The first statement of a new link: this Mac, vouching for itself."""

    body = {"n": 1, "prev": NO_ENTRY, "by": identity.mac, "adds": identity.card().to_json()}
    return {**body, "sig": encode(identity.sign("roster", canonical(body)))}


def _remember(
    space: str,
    identity: Identity,
    keyring: Keyring,
    cards: Mapping[str, Card],
    kept: Mapping[str, Any],
) -> Replica:
    """Rebuild the replica from what was kept: a snapshot and what followed it."""

    snapshot = kept.get("snapshot") or {"tips": {}, "state": {}}
    clock = kept.get("clock")
    replica = Replica(
        space, identity, keyring, cards,
        state=shared_json.from_json(snapshot["state"]),
        tips={mac: Tip(int(seq), str(digest)) for mac, (seq, digest) in snapshot["tips"].items()},
        last=None if clock is None else Stamp.from_json(clock),
    )
    for key in sorted(key for key in kept if _is_entry(key)):
        entry = Entry.from_json(kept[key])
        if entry.seq > replica.tip(entry.mac).seq:
            replica.add(replica.read_kept(entry))
    return replica


def _elapsed(purses: Mapping[str, Any], now: Instant) -> int | None:
    """How long ago the purses were kept, or ``None`` if nobody can tell.

    The clock that counts sleep begins again when a Mac restarts. Then only the
    wall clock can say how long it was off, unless it was set back meanwhile.
    """

    by_steady = now.steady_ms - int(purses["steady"])
    by_wall = now.wall_ms - int(purses["wall"])
    if by_steady >= 0 and abs(by_steady - by_wall) < 5_000:
        return by_steady
    return by_wall if by_wall >= 0 else None


__all__ = [
    "AT_HAND_MS", "Alone", "Changed", "FloorMoved", "Instant", "LeftOff", "News", "Node",
    "Outcome", "Presence", "Trouble", "Verdict", "found",
]
