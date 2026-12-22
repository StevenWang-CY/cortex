"""The relay: one small, forgetful clerk between a person's Macs.

It keeps sealed letters it cannot read, says whose turn it is to speak, and
makes sure the shares it hands out never add up to more than the whole. All of
that has to come from one place that decides in one order; nothing else does.

:class:`Relay` is a pure state machine for one link. It is given a message and
the time, and answers with what must be stored and what must then be sent. The
host stores first and sends second. Three hosts run this logic: the self-hosted
server, the simulator, and a Durable Object, which runs a translation of it
that is held to the same answers by ``contracts/link``.

The relay may be thrown away and built again from its records between any two
calls, and nobody can tell: a host that sleeps between messages does that all
day. So nothing here may matter that is not also stored.

What the relay can see: how many Macs there are, when they are connected, when
one speaks for Cortex, the size (padded) and time of each entry, and how many
interruptions or how much money is reserved, as bare numbers. It cannot see
names, goals, sites, files, or anything else a person would recognise.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from cortex.link.chain import NO_ENTRY, Entry
from cortex.link.envelope import Card, SealBroken, canonical, decode, encode
from cortex.link.stamps import MAX_AHEAD_MS, Stamp
from cortex.link.wire import is_id

PROTOCOL = 1

FLOOR_MS = 90_000
"""How long one grant of the floor lasts. A Mac that vanishes without a word
keeps the others silent for at most this long; one that goes to sleep in the
ordinary way gives the floor back first."""

ACTIVE_MS = 15_000
"""A person touched this Mac this recently, so they are at it."""

LEAD_MS = 10_000
"""How much more recent the newcomer's activity must be to ask for the floor."""

HEAD_MS = 24 * 3_600_000
"""Where the person left off is news for a day, and then nobody's business."""

UNKNOWN = "?"
"""The holder when there may be one that these records do not know."""

MAX_MACS = 8
MAX_HOLD_MS = 24 * 3_600_000
MAX_WINDOW_MS = 24 * 3_600_000
MAX_ENTRY_BYTES = 512 * 1024
MAX_TOKEN = 1 << 52
"""Half of what a letter can hold, so that there is always a next one."""
MAX_HEAD_CHARS = 64 * 1024
MAX_USED = 64
PAGE_CHARS = 256 * 1024
"""How much of the logs goes into one letter. A single longer entry still goes."""
ABSENT_MS = 30 * 86_400_000
"""A Mac away for longer starts over from a checkpoint."""

Message = dict[str, Any]
Everyone = "*"


@dataclass(frozen=True, slots=True)
class Page:
    """Stored entries somebody waits for: those after the given places.

    Each log is sent in order, one after another. With ``only`` it is that one
    log alone. A page ends at :data:`PAGE_CHARS`, and says whether there is more.
    """

    line: str
    after: Mapping[str, int]
    only: str | None = None


@dataclass(slots=True)
class Outcome:
    """Store ``keep``, all of it or none. Then ``send``, then ``pages``, then ``close``."""

    keep: dict[str, Any] = field(default_factory=dict)
    """Records to write, by key. ``None`` removes one."""
    send: list[tuple[str, Message]] = field(default_factory=list)
    pages: list[Page] = field(default_factory=list)
    close: list[str] = field(default_factory=list)


class Refused(Exception):
    """The request breaks a rule. The sender is told why."""

    def __init__(self, why: str, **more: Any) -> None:
        super().__init__(why)
        self.why = why
        self.more = more


@dataclass(slots=True)
class _Line:
    """One open connection."""

    nonce: str
    audience: str
    mac: str | None = None


class Relay:
    """The clerk for one link."""

    def __init__(
        self,
        space: str,
        stored: Mapping[str, Any],
        *,
        unwatched: bool = False,
        nonce: Callable[[], str] = lambda: secrets.token_hex(16),
    ) -> None:
        """Take up the records. ``unwatched``: this is a new start of the host,

        and until now nobody was counting time, or the clock may have been set.
        """

        self.space = space
        self._nonce = nonce
        self._lines: dict[str, _Line] = {}
        self._latest = int(stored.get("latest", 0))
        self._roster: list[Message] = [
            stored[key] for key in sorted(k for k in stored if k.startswith("roster/"))
        ]
        self._cards: dict[str, Card] = {}
        for statement in self._roster:
            _follow(statement, self._cards)
        self._tips: dict[str, list[Any]] = {
            key[4:]: list(value) for key, value in stored.items() if key.startswith("tip/")
        }
        self._base: dict[str, int] = dict(stored.get("base", {}))
        self._covers: dict[str, Any] | None = stored.get("covers")
        self._have: dict[str, dict[str, int]] = {
            key[5:]: dict(value) for key, value in stored.items() if key.startswith("have/")
        }
        self._seen: dict[str, int] = {
            key[5:]: int(value) for key, value in stored.items() if key.startswith("seen/")
        }
        self._floor: dict[str, Any] = dict(
            stored.get("floor", {"holder": None, "token": 0, "until": 0, "touched": 0})
        )
        self._unwatched = unwatched
        self._head: dict[str, Any] | None = stored.get("head")
        self._shares: dict[str, dict[str, Any]] = {
            key[6:]: dict(value) for key, value in stored.items() if key.startswith("share/")
        }
        self._limits: dict[str, list[Any]] = {
            key[6:]: list(value) for key, value in stored.items() if key.startswith("limit/")
        }
        self.absent_ms = ABSENT_MS

    # -- connections -------------------------------------------------------

    def connect(self, line: str, audience: str) -> Outcome:
        """Greet a new connection.

        ``audience`` is the address the Mac dialled, as the host saw it. The
        Mac signs it together with the challenge, so a proof given to one relay
        is worthless at another.
        """

        challenge = self._nonce()
        self._lines[line] = _Line(challenge, audience)
        prove = {"op": "prove", "v": PROTOCOL, "nonce": challenge, "audience": audience}
        return Outcome(send=[(line, prove)])

    def resume(self, line: str, nonce: str, audience: str, mac: str | None) -> None:
        """Take back a connection that outlived the relay object itself."""

        self._lines[line] = _Line(nonce, audience, mac)

    def describe(self, line: str) -> tuple[str, str, str | None] | None:
        """What :meth:`resume` needs to know about a connection."""

        known = self._lines.get(line)
        return None if known is None else (known.nonce, known.audience, known.mac)

    def disconnect(self, line: str, now: int) -> Outcome:
        out = Outcome()
        gone = self._lines.pop(line, None)
        if gone is not None and gone.mac is not None and not self._online(gone.mac):
            now = self._time(now, out)
            self._seen[gone.mac] = now
            out.keep[f"seen/{gone.mac}"] = now
            self._tell(out, {"op": "presence", "here": self._here(), "seen": dict(self._seen)})
        return out

    def receive(self, line: str, message: Any, now: int) -> Outcome:
        """Handle one message. Whatever it is, the relay itself stays sound.

        Every handler reads and checks all of a message before it changes
        anything, so a refused message leaves nothing behind but the time.
        """

        known = self._lines.get(line)
        if known is None:
            return Outcome()
        time = Outcome()
        now = self._time(now, time)
        out = Outcome(keep=dict(time.keep))
        said = message.get("op") if isinstance(message, dict) else None
        op = said if isinstance(said, str) and said in _OPS else None
        try:
            if op is None:
                raise Refused("unknown")
            if known.mac is None:
                self._introduce(line, known, message, now, out)
            else:
                handler = _HANDLERS.get(op)
                if handler is None:
                    raise Refused("already in")
                getattr(self, handler)(line, known.mac, message, now, out)
        except Refused as refused:
            out = self._refuse(line, known, time, {"to": op, "why": refused.why, **refused.more})
        except (KeyError, TypeError, ValueError, AttributeError):
            out = self._refuse(line, known, time, {"to": None, "why": "malformed"})
        return out

    def _refuse(self, line: str, known: _Line, time: Outcome, answer: Message) -> Outcome:
        out = Outcome(keep=time.keep, send=[(line, {"op": "refused", **answer})])
        if known.mac is None:
            # Whoever cannot say who they are gets one try per connection.
            del self._lines[line]
            out.close.append(line)
        return out

    def _introduce(
        self, line: str, known: _Line, message: Message, now: int, out: Outcome
    ) -> None:
        cards, statement = self._cards, None
        proof, token = decode(message["proof"]), _count(message["token"], most=MAX_TOKEN)
        if message["op"] == "found":
            statement = message["statement"]
            if _count(statement["n"]) != 1 or statement["prev"] != NO_ENTRY:
                raise Refused("malformed")
            mac = _id(statement["by"])
            if self._roster and fingerprint(self._roster[0]) == fingerprint(statement):
                # The founder never heard the first welcome and asks again.
                statement = None
            elif self._roster:
                raise Refused("taken")
            else:
                cards = {}
                _follow(statement, cards)
        elif message["op"] == "hello":
            mac = _id(message["mac"])
        else:
            raise Refused("who are you")
        card = cards.get(mac)
        if card is None:
            raise Refused("not linked", roster=self._roster)
        try:
            card.verify(
                "hello", greeting(self.space, known.nonce, known.audience), proof
            )
        except SealBroken as error:
            raise Refused("not proven") from error
        if statement is not None:
            self._cards = cards
            self._roster.append(statement)
            out.keep["roster/0001"] = statement
        for other, other_line in list(self._lines.items()):
            if other != line and other_line.mac == mac:
                del self._lines[other]
                out.close.append(other)
        known.mac = mac
        self._seen[mac] = now
        out.keep[f"seen/{mac}"] = now
        self._mind_the_token(token, now, out)
        out.send.append(
            (
                line,
                {
                    "op": "welcome",
                    "tips": self._tips,
                    "base": self._base,
                    "roster": self._roster,
                    "floor": self._floor_view(now),
                    "head": self._fresh_head(now, out),
                    "here": self._here(),
                    "seen": dict(self._seen),
                },
            )
        )
        self._tell(out, {"op": "presence", "here": self._here(), "seen": dict(self._seen)}, but=line)

    def _mind_the_token(self, seen: int, now: int, out: Outcome) -> None:
        """Learn from a Mac that remembers a later floor than the relay does.

        Then these records were restored from a copy. Somebody may still hold
        a floor nobody here remembers granting, so none is granted until any
        such grant is over.
        """

        if seen > self._floor["token"]:
            self._floor = {
                "holder": UNKNOWN, "token": seen, "until": now + FLOOR_MS, "touched": now,
            }
            out.keep["floor"] = dict(self._floor)

    # -- the logs ----------------------------------------------------------

    def _append(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        raw = message["entry"]
        entry = Entry.from_json(raw)
        if entry.mac != mac or entry.space != self.space:
            raise Refused("not yours")
        if len(entry.sealed) > MAX_ENTRY_BYTES:
            raise Refused("too large")
        seq, digest = self._tips.get(mac, [0, NO_ENTRY])
        if entry.seq == seq and entry.digest == digest:
            out.send.append((line, {"op": "kept", "seq": seq}))
            return
        if entry.seq != seq + 1 or entry.previous != digest:
            raise Refused("out of turn", tip=[seq, digest])
        entry.check_signature(self._cards[mac])
        self._tips[mac] = [entry.seq, entry.digest]
        out.keep[f"entry/{mac}/{entry.seq:010d}"] = raw
        out.keep[f"tip/{mac}"] = self._tips[mac]
        out.send.append((line, {"op": "kept", "seq": entry.seq}))
        self._tell(out, {"op": "entries", "entries": [raw], "more": False}, but=line)
        if entry.covers is not None:
            self._note_checkpoint(entry, out)
        self._note_have(mac, {**self._have.get(mac, {}), mac: entry.seq}, out)
        self._tidy(now, out)

    def _note_checkpoint(self, entry: Entry, out: Outcome) -> None:
        """Remember the latest summary, unless its author had read too little.

        Entries already dropped live on only in a summary. One that lacks some
        of them must never become the place to start from.
        """

        assert entry.covers is not None
        upto = {
            name: min(seq, self._tips.get(name, [0])[0]) for name, seq in entry.covers.items()
        }
        if all(upto.get(name, 0) >= base for name, base in self._base.items()):
            self._covers = {"by": entry.mac, "seq": entry.seq, "upto": upto}
            out.keep["covers"] = self._covers

    def _fetch(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        after = _places(message["after"])
        self._note_have(mac, after, out)
        behind = [
            name for name, base in self._base.items() if name in self._tips and after.get(name, 0) < base
        ]
        if behind and self._covers is not None:
            # Entries it needs are gone. The latest summary contains them.
            by, at = self._covers["by"], self._covers["seq"]
            out.send.append((line, {"op": "start over", "by": by, "seq": at}))
            out.pages.append(Page(line, {by: at - 1}, only=by))
        else:
            out.pages.append(Page(line, after))
        self._tidy(now, out)

    def _read(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        """A Mac says how far it has read, now that it holds a checkpoint."""

        self._note_have(mac, _places(message["upto"]), out)
        self._tidy(now, out)

    def _note_have(self, mac: str, have: dict[str, int], out: Outcome) -> None:
        if self._have.get(mac) != have:
            self._have[mac] = have
            out.keep[f"have/{mac}"] = have

    def _tidy(self, now: int, out: Outcome) -> None:
        """Drop entries a checkpoint contains, once nobody needs them singly."""

        if self._covers is None:
            return
        readers = [
            self._have.get(mac, {})
            for mac in self._cards
            if self._online(mac) or now - self._seen.get(mac, 0) < self.absent_ms
        ]
        by, at = self._covers["by"], self._covers["seq"]
        if any(have.get(by, 0) < at for have in readers):
            return
        changed = False
        for mac, upto in self._covers["upto"].items():
            keep_from = min(upto, at - 1) if mac == by else upto
            for seq in range(self._base.get(mac, 0) + 1, keep_from + 1):
                out.keep[f"entry/{mac}/{seq:010d}"] = None
                changed = True
            if keep_from > self._base.get(mac, 0):
                self._base[mac] = keep_from
        if changed:
            out.keep["base"] = dict(self._base)

    # -- the floor ---------------------------------------------------------

    def _ask_floor(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        idle = _count(message["idle_ms"])
        number = _count(message["n"])
        touched = max(0, now - idle)
        holder, until = self._floor["holder"], self._floor["until"]
        if holder == mac or holder is None or now >= until:
            token = self._floor["token"] + (0 if holder == mac else 1)
            if holder == mac:
                touched = max(touched, self._floor["touched"])
            self._floor = {
                "holder": mac, "token": token, "until": now + FLOOR_MS, "touched": touched,
            }
            out.keep["floor"] = dict(self._floor)
            if holder != mac:
                self._tell(out, {"op": "floor", **self._floor_view(now), "n": None}, but=line)
        elif idle < ACTIVE_MS and touched > self._floor["touched"] + LEAD_MS:
            self._tell(out, {"op": "please yield", "token": self._floor["token"]}, only=holder)
        out.send.append((line, {"op": "floor", **self._floor_view(now), "n": number}))

    def _yield(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        """The holder steps back. Whoever wants the floor may now ask.

        The floor is announced as free, never handed over unasked. A grant is
        counted from the moment its request was sent; one that nobody requested
        could be read an hour later, by a Mac that was asleep, as if it were new.
        """

        if self._floor["holder"] != mac or _count(message["token"]) != self._floor["token"]:
            return
        self._free_floor(self._floor["token"], out)
        self._tell(out, {"op": "floor", **self._floor_view(now), "n": None})

    def _free_floor(self, token: int, out: Outcome) -> None:
        self._floor = {"holder": None, "token": token, "until": 0, "touched": 0}
        out.keep["floor"] = dict(self._floor)

    def _floor_view(self, now: int) -> Message:
        live = self._floor["holder"] is not None and now < self._floor["until"]
        return {
            "holder": self._floor["holder"] if live else None,
            "token": self._floor["token"],
            "lasts_ms": FLOOR_MS if live else 0,
        }

    # -- where the person left off -----------------------------------------

    def _put_head(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        """Keep the latest workspace. Only the current floor may write it.

        A laptop that slept past its grant wakes up believing it still holds
        the floor. Its token says otherwise, and its old news is turned away.
        A Mac may take back its own offer at any time.
        """

        token, epoch = _count(message["token"]), _count(message["epoch"])
        if message["box"] is None:
            if self._head is not None and self._head["mac"] == mac:
                self._head = None
                out.keep["head"] = None
                gone = {"mac": mac, "token": token, "epoch": epoch, "box": None, "at": now}
                self._tell(out, {"op": "head", **gone}, but=line)
            return
        sealed = _word(message["box"], most=MAX_HEAD_CHARS)
        if self._floor["holder"] != mac or token != self._floor["token"]:
            raise Refused("stale", token=self._floor["token"])
        self._head = {
            "mac": mac,
            "token": token,
            "epoch": epoch,
            "box": sealed,
            "at": now,
        }
        out.keep["head"] = self._head
        self._tell(out, {"op": "head", **self._head}, but=line)

    def _fresh_head(self, now: int, out: Outcome) -> dict[str, Any] | None:
        if self._head is not None and now - int(self._head["at"]) >= HEAD_MS:
            self._head = None
            out.keep["head"] = None
        return self._head

    # -- shares of a limit -------------------------------------------------

    def _ask_share(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        """Hand out part of a limit so that the parts never exceed the whole.

        A share may be used at that rate, connected or not, until it ends.
        Only its holder can make it smaller, and does so before saying so. What
        was used under a larger share keeps counting until it leaves the window.
        The Macs may disagree about the limit for a while. The one written last
        counts, and every request says when its limit was written.
        """

        purse = _id(message["purse"])
        window = _count(message["window_ms"], most=MAX_WINDOW_MS)
        hold = _count(message["hold_ms"], most=MAX_HOLD_MS)
        want, limit, number = (_count(message[k]) for k in ("want", "limit", "n"))
        since = Stamp.from_json(message["since"])
        used = message["used"]
        if not isinstance(used, list) or len(used) > MAX_USED or window == 0:
            raise Refused("malformed")
        tail = [[units, now - age + window] for units, age in map(_pair, used)]
        key = f"{purse}/{mac}"
        mine = self._shares.get(key, {"units": 0, "until": 0, "tail": [], "n": 0})
        if number <= mine["n"]:
            raise Refused("old", purse=purse, n=mine["n"])
        latest = self._limits.get(purse)
        if since.wall_ms > now + MAX_AHEAD_MS:
            # Written on a Mac whose clock is wrong. It would outrank every
            # later change until that moment really comes.
            whole = limit if latest is None else int(latest[0])
        else:
            if latest is None or since > Stamp.from_json(latest[1]):
                latest = [limit, since.to_json()]
                self._limits[purse] = latest
                out.keep[f"limit/{purse}"] = latest
            whole = int(latest[0])
        taken = sum(
            _committed(share, now)
            for name, share in self._shares.items()
            if name.startswith(f"{purse}/") and name != key and name.split("/")[1] in self._cards
        )
        held = mine["units"] if now < mine["until"] else 0
        units = want if want <= held else max(held, min(want, max(0, whole - taken)))
        share = {
            "units": units,
            "until": now + hold,
            "window": window,
            "tail": [part for part in tail if part[1] > now],
            "n": number,
        }
        self._shares[key] = share
        out.keep[f"share/{key}"] = share
        answer = {"op": "share", "purse": purse, "units": units, "hold_ms": hold, "n": number}
        out.send.append((line, answer))

    # -- who belongs -------------------------------------------------------

    def _change_roster(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        statement = message["statement"]
        number = len(self._roster) + 1
        if _count(statement["n"]) != number or statement["by"] != mac:
            raise Refused("out of turn", n=number)
        if statement["prev"] != fingerprint(self._roster[-1]):
            raise Refused("out of turn", n=number)
        if isinstance(statement.get("adds"), dict) and len(self._cards) >= MAX_MACS:
            raise Refused("full")
        cards = dict(self._cards)
        _follow(statement, cards)
        if not cards:
            raise Refused("last one")
        removed = set(self._cards) - set(cards)
        self._cards = cards
        self._roster.append(statement)
        out.keep[f"roster/{number:04d}"] = statement
        # The one that leaves hears it too, signed, before its line closes.
        self._tell(out, {"op": "roster", "statement": statement})
        for name in removed:
            self._say_goodbye(name, out)

    def _say_goodbye(self, name: str, out: Outcome) -> None:
        """A Mac was unlinked. Keep its log, which the others may still need."""

        for other, other_line in list(self._lines.items()):
            if other_line.mac == name:
                out.close.append(other)
                del self._lines[other]
        if self._floor["holder"] == name:
            self._free_floor(self._floor["token"] + 1, out)
        if self._head is not None and self._head["mac"] == name:
            self._head = None
            out.keep["head"] = None
        for key in [key for key in self._shares if key.split("/")[1] == name]:
            del self._shares[key]
            out.keep[f"share/{key}"] = None

    # -- small things ------------------------------------------------------

    def _time(self, now: int, out: Outcome) -> int:
        """The relay's own time never runs backwards, even over a restart."""

        if now > self._latest:
            self._latest = now
            out.keep["latest"] = now
        if self._unwatched:
            self._unwatched = False
            if self._floor["holder"] is not None:
                # Whoever held the floor may still believe it, for one full
                # grant at most.
                until = max(self._floor["until"], self._latest + FLOOR_MS)
                self._floor = {**self._floor, "until": until}
                out.keep["floor"] = dict(self._floor)
        return self._latest

    def _online(self, mac: str) -> bool:
        return any(line.mac == mac for line in self._lines.values())

    def _here(self) -> list[str]:
        return sorted({line.mac for line in self._lines.values() if line.mac is not None})

    def _tell(
        self, out: Outcome, message: Message, *, but: str | None = None, only: str | None = None
    ) -> None:
        for line, known in self._lines.items():
            if known.mac is None or line == but or (only is not None and known.mac != only):
                continue
            out.send.append((line, message))


_HANDLERS = {
    "append": "_append",
    "fetch": "_fetch",
    "read": "_read",
    "floor": "_ask_floor",
    "yield": "_yield",
    "head": "_put_head",
    "share": "_ask_share",
    "roster": "_change_roster",
}


_OPS = frozenset({"found", "hello", *_HANDLERS})


def _committed(share: Mapping[str, Any], now: int) -> int:
    """The most this share can still account for in any window ending now or later."""

    window = int(share["window"])
    live = int(share["units"]) if now < int(share["until"]) + window else 0
    return max(live, sum(int(units) for units, end in share["tail"] if end > now))


# -- the roster ---------------------------------------------------------------


def greeting(space: str, nonce: str, audience: str) -> bytes:
    """What a Mac signs to prove who it is, to this relay, this once."""

    return canonical({"space": space, "nonce": nonce, "audience": audience})


def fingerprint(statement: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical(dict(statement))).hexdigest()


def _follow(statement: Mapping[str, Any], cards: dict[str, Card]) -> None:
    """Apply one signed statement about who belongs, or refuse it."""

    body = {key: value for key, value in statement.items() if key != "sig"}
    by = _id(statement["by"])
    adds, removes = statement.get("adds"), statement.get("removes")
    if isinstance(adds, dict) == isinstance(removes, str) or None not in (adds, removes):
        raise Refused("malformed")
    author = cards.get(by)
    if _count(statement["n"]) == 1:
        author = Card.from_json(adds) if isinstance(adds, dict) else None
        if author is None or author.mac != by:
            raise Refused("malformed")
    if author is None:
        raise Refused("not linked")
    author.verify("roster", canonical(body), decode(statement["sig"]))
    if isinstance(adds, dict):
        card = Card.from_json(adds)
        if card.mac in cards and statement["n"] != 1:
            raise Refused("taken")
        cards[card.mac] = card
    if isinstance(removes, str):
        if removes not in cards:
            raise Refused("not linked")
        del cards[removes]


def follow_roster(statements: list[Message]) -> dict[str, Card]:
    """Check a whole roster from the beginning, trusting nobody but its signers."""

    cards: dict[str, Card] = {}
    previous = NO_ENTRY
    for number, statement in enumerate(statements, start=1):
        if statement["n"] != number or statement["prev"] != previous:
            raise SealBroken("the roster has been tampered with")
        try:
            _follow(statement, cards)
        except Refused as error:
            raise SealBroken(f"the roster has been tampered with: {error.why}") from error
        previous = fingerprint(statement)
    return cards


# -- reading what arrives -----------------------------------------------------


def _word(value: Any, *, most: int = 128) -> str:
    if not isinstance(value, str) or not value or len(value) > most:
        raise Refused("malformed")
    return value


def _id(value: Any) -> str:
    if isinstance(value, str) and is_id(value):
        return value
    raise Refused("malformed")


def _count(value: Any, *, most: int = (1 << 53) - 1) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= most:
        return value
    raise Refused("malformed")


def _pair(value: Any) -> tuple[int, int]:
    if not isinstance(value, list) or len(value) != 2:
        raise Refused("malformed")
    return _count(value[0]), _count(value[1])


def _places(value: Any) -> dict[str, int]:
    if not isinstance(value, dict) or len(value) > 64:
        raise Refused("malformed")
    return {_id(mac): _count(seq) for mac, seq in value.items()}


__all__ = [
    "ABSENT_MS", "ACTIVE_MS", "FLOOR_MS", "HEAD_MS", "MAX_HOLD_MS", "MAX_MACS",
    "Outcome", "PAGE_CHARS", "PROTOCOL", "Page", "Refused", "Relay", "encode", "fingerprint", "follow_roster", "greeting",
]
