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

What the relay can see: how many Macs there are and when they are connected; which
of them was used last, to the second, and which may speak; the size (padded) and
time of each entry; and of each limit its height, its window, what is reserved, and
when something was used of it. So it can tell when Cortex speaks. It cannot see names,
goals, sites, files, reasons, or anything else a person would recognise.

It judges no date that a Mac writes. Its own clock may be the wrong one; it says
what that clock shows, and each Mac draws its own conclusions.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from cortex.link.chain import NO_ENTRY, Entry
from cortex.link.envelope import MAX_SEALED_BYTES, SealBroken, canonical, decode
from cortex.link.roster import MAX_MACS, Roster, fingerprint
from cortex.link.stamps import Stamp
from cortex.link.wire import Refused, is_id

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

MAX_HOLD_MS = 24 * 3_600_000
MAX_WINDOW_MS = 25 * 3_600_000
"""A day, and the little by which the Macs count it longer, because no clock is exact."""
MAX_TOKEN = 1 << 52
"""Half of what a letter can hold, so that there is always a next one."""
MAX_HEAD_CHARS = 64 * 1024
MAX_USED = 64
PAGE_CHARS = 256 * 1024
"""How much of the logs goes into one letter. A single longer entry still goes."""
ABSENT_MS = 30 * 86_400_000
"""A Mac away for longer starts over from a checkpoint."""

Message = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Page:
    """Stored entries somebody waits for: those after the given places.

    Each log is sent in order, one after another. With ``only`` it is that one
    log alone. A page ends at :data:`PAGE_CHARS`, and says whether there is more.
    """

    line: str
    after: Mapping[str, int]
    only: str | None = None
    n: int | None = None
    """The number of the question. It is answered even if there is nothing to send."""


def cut_page(entries: Iterable[str], n: int | None = None) -> str | None:
    """Write one letter from stored entries, each in the form ``wire.pack`` gave it.

    It ends at :data:`PAGE_CHARS` but holds at least one entry, however long:
    otherwise nobody would ever get past that one. ``None`` if there is no entry,
    and no question ``n`` that waits for an answer.
    """

    taken: list[str] = []
    chars, more = 0, "false"
    for entry in entries:
        chars += len(entry)
        if taken and chars > PAGE_CHARS:
            more = "true"
            break
        taken.append(entry)
    if not taken and n is None:
        return None
    number = "null" if n is None else n
    return f'{{"entries":[{",".join(taken)}],"more":{more},"n":{number},"op":"entries"}}'


@dataclass(slots=True)
class Outcome:
    """Store ``keep``, all of it or none. Then ``send``, then ``pages``, then ``close``."""

    keep: dict[str, Any] = field(default_factory=dict)
    """Records to write, by key. ``None`` removes one."""
    send: list[tuple[str, Message]] = field(default_factory=list)
    pages: list[Page] = field(default_factory=list)
    close: list[str] = field(default_factory=list)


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
        absent_ms: int = ABSENT_MS,
        nonce: Callable[[], str] = lambda: secrets.token_hex(16),
    ) -> None:
        """Take up the records.

        ``unwatched`` says that this is a new start of the host. Until now nobody
        was counting time, and the clock may have been set.
        """

        self.space = space
        self.absent_ms = absent_ms
        self._nonce = nonce
        self._unwatched = unwatched
        self._lines: dict[str, _Line] = {}
        self._take_up(stored)

    def _take_up(self, stored: Mapping[str, Any]) -> None:
        self._passed: int
        """Time that is known to have passed."""
        self._wall: int
        """What the clock said last."""
        self._passed, self._wall = stored.get("latest", (0, 0))
        self._roster = Roster.read(
            stored[key] for key in sorted(k for k in stored if k.startswith("roster/"))
        )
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
        self._head: dict[str, Any] | None = stored.get("head")
        self._shares: dict[str, dict[str, Any]] = {
            key[6:]: dict(value) for key, value in stored.items() if key.startswith("share/")
        }
        self._limits: dict[str, list[Any]] = {
            key[6:]: list(value) for key, value in stored.items() if key.startswith("limit/")
        }

    def _records(self) -> list[str]:
        """The names of all records there may be about this link."""

        return [
            "latest", "base", "covers", "floor", "head",
            *(f"roster/{place:04d}" for place, _ in enumerate(self._roster.statements, start=1)),
            *(f"tip/{mac}" for mac in self._tips),
            *(f"have/{mac}" for mac in self._have),
            *(f"seen/{mac}" for mac in self._seen),
            *(f"share/{name}" for name in self._shares),
            *(f"limit/{purse}" for purse in self._limits),
            *(
                f"entry/{mac}/{seq:010d}"
                for mac, (last, _) in self._tips.items()
                for seq in range(self._base.get(mac, 0) + 1, last + 1)
            ),
        ]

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
        if gone is not None and gone.mac is not None:
            self._time(now, out)
            self._seen[gone.mac] = now
            out.keep[f"seen/{gone.mac}"] = now
            self._tell(out, {"op": "presence", "here": self._here(), "seen": dict(self._seen)})
        return out

    def receive(self, line: str, message: Any, now: int) -> Outcome:
        """Handle one message at ``now``, by the host's clock.

        Whatever the message is, the relay itself stays sound.

        Every handler reads and checks all of a message before it changes
        anything, so a refused message leaves nothing behind but the time.
        """

        known = self._lines.get(line)
        if known is None:
            return Outcome()
        time = Outcome()
        passed = self._time(now, time)
        out = Outcome(keep=dict(time.keep))
        said = message.get("op") if isinstance(message, dict) else None
        op = said if isinstance(said, str) and said in _OPS else None
        try:
            if op is None:
                raise Refused("unknown")
            if known.mac is None:
                self._introduce(line, known, message, passed, out)
            else:
                handler = _HANDLERS.get(op)
                if handler is None:
                    raise Refused("already in")
                getattr(self, handler)(line, known.mac, message, passed, out)
        except Refused as refused:
            out = self._refuse(line, known, time, {"to": op, "why": refused.why, **refused.more})
        except (KeyError, TypeError, ValueError, AttributeError):
            out = self._refuse(line, known, time, {"to": op, "why": "malformed"})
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
        roster = self._roster
        proof, token = decode(message["proof"]), _count(message["token"], most=MAX_TOKEN)
        if message["op"] == "found":
            founded = Roster().after(message["statement"])
            mac = founded.statements[0]["by"]
            if not roster.statements:
                roster = founded
            elif roster.statements[0] != founded.statements[0]:
                raise Refused("taken")
            # Otherwise the founder never heard the first welcome and asks again.
        elif message["op"] == "hello":
            mac = _id(message["mac"])
        else:
            raise Refused("who are you")
        card = roster.cards.get(mac)
        if card is None:
            raise Refused("not linked", roster=list(roster.statements))
        try:
            card.verify(
                "hello", greeting(self.space, known.nonce, known.audience), proof
            )
        except SealBroken as error:
            raise Refused("not proven") from error
        if roster is not self._roster:
            self._roster = roster
            out.keep["roster/0001"] = roster.statements[0]
        for other, other_line in list(self._lines.items()):
            if other != line and other_line.mac == mac:
                del self._lines[other]
                out.close.append(other)
        known.mac = mac
        self._seen[mac] = self._wall
        out.keep[f"seen/{mac}"] = self._wall
        self._mind_the_token(token, now, out)
        out.send.append(
            (
                line,
                {
                    "op": "welcome",
                    "now": self._wall,
                    "tips": self._tips,
                    "base": self._base,
                    "roster": list(self._roster.statements),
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
        if len(entry.sealed) > MAX_SEALED_BYTES:
            raise Refused("too large")
        seq, digest = self._tips.get(mac, [0, NO_ENTRY])
        if entry.seq == seq and entry.digest == digest:
            out.send.append((line, {"op": "kept", "seq": seq}))
            return
        if entry.seq != seq + 1 or entry.previous != digest:
            raise Refused("out of turn", tip=[seq, digest])
        entry.check_signature(self._roster.cards[mac])
        self._tips[mac] = [entry.seq, entry.digest]
        out.keep[f"entry/{mac}/{entry.seq:010d}"] = raw
        out.keep[f"tip/{mac}"] = self._tips[mac]
        out.send.append((line, {"op": "kept", "seq": entry.seq}))
        self._tell(out, {"op": "entries", "entries": [raw], "more": False, "n": None}, but=line)
        if entry.covers is not None:
            self._note_checkpoint(entry, out)
        self._note_have(mac, {**self._have.get(mac, {}), mac: entry.seq}, out)
        self._tidy(out)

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
        after, number = _places(message["after"]), _count(message["n"])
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
            out.pages.append(Page(line, after, n=number))
        self._tidy(out)

    def _read(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        """A Mac says how far it has read, now that it holds a checkpoint."""

        self._note_have(mac, _places(message["upto"]), out)
        self._tidy(out)

    def _note_have(self, mac: str, have: dict[str, int], out: Outcome) -> None:
        if self._have.get(mac) != have:
            self._have[mac] = have
            out.keep[f"have/{mac}"] = have

    def _tidy(self, out: Outcome) -> None:
        """Drop entries a checkpoint contains, once nobody needs them singly."""

        if self._covers is None:
            return
        readers = [
            self._have.get(mac, {})
            for mac in self._roster.cards
            if self._online(mac) or self._wall - self._seen.get(mac, 0) < self.absent_ms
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
        self._floor = {**self._floor, "holder": None, "until": 0, "touched": 0}
        out.keep["floor"] = dict(self._floor)
        self._tell(out, {"op": "floor", **self._floor_view(now), "n": None})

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
        A Mac may take back its own offer at any time, and that of another one,
        which may be away for good when everything is erased.
        """

        token, epoch = _count(message["token"]), _count(message["epoch"])
        if message["box"] is None:
            whose = _id(message["mac"])
            if self._head is not None and self._head["mac"] == whose:
                self._head = None
                out.keep["head"] = None
                gone = {
                    "mac": whose, "token": token, "epoch": epoch, "box": None, "sig": None, "at": now,
                }
                self._tell(out, {"op": "head", **gone}, but=line)
            return
        sealed, signature = _word(message["box"], most=MAX_HEAD_CHARS), _word(message["sig"])
        if self._floor["holder"] != mac or token != self._floor["token"]:
            raise Refused("stale", token=self._floor["token"])
        self._head = {
            "mac": mac,
            "token": token,
            "epoch": epoch,
            "box": sealed,
            "sig": signature,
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
        if latest is None or since > Stamp.from_json(latest[1]):
            latest = [limit, since.to_json()]
            self._limits[purse] = latest
            out.keep[f"limit/{purse}"] = latest
        whole = int(latest[0])
        taken = 0
        for name, other in list(self._shares.items()):
            if not name.startswith(f"{purse}/") or name == key:
                continue
            taken += _committed(other, now)
            if not _committed(other, now) and name.split("/")[1] not in self._roster.cards:
                # It left, and what it was still allowed is over as well.
                del self._shares[name]
                out.keep[f"share/{name}"] = None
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
        """Add a statement about who belongs.

        One that shuts a Mac out must name the end of that Mac's log as it is
        here. Otherwise some Macs would count entries that others never get.
        """

        statement = message["statement"]
        roster = self._roster.after(statement)
        if statement["by"] != mac:
            raise Refused("not yours")
        gone = statement.get("removes")
        if gone is not None and statement["last"] != self._tips.get(gone, [0, NO_ENTRY]):
            place = len(roster.statements)
            raise Refused("out of turn", n=place, tip=self._tips.get(gone, [0, NO_ENTRY]))
        self._roster = roster
        out.keep[f"roster/{len(roster.statements):04d}"] = statement
        # The one that leaves hears it too, signed, before its line closes.
        self._tell(out, {"op": "roster", "statement": statement})
        if gone is not None:
            self._say_goodbye(gone, out)
            self._tidy(out)

    def _say_goodbye(self, gone: str, out: Outcome) -> None:
        """A Mac was shut out. Its log stays, which the others may still need.

        If it is out of touch it does not know yet, and goes on speaking and
        spending until what it was granted runs out. So the floor is not free
        before then, and its shares count until they end by themselves.
        """

        for line, known in list(self._lines.items()):
            if known.mac == gone:
                out.close.append(line)
                del self._lines[line]
        if self._floor["holder"] == gone:
            self._floor = {**self._floor, "holder": UNKNOWN}
            out.keep["floor"] = dict(self._floor)
        if self._head is not None and self._head["mac"] == gone:
            self._head = None
            out.keep["head"] = None
        for record, about in (("have", self._have), ("seen", self._seen)):
            if about.pop(gone, None) is not None:
                out.keep[f"{record}/{gone}"] = None

    def _end(self, line: str, mac: str, message: Message, now: int, out: Outcome) -> None:
        """The last Mac leaves and takes everything with it."""

        if self._roster.cards.keys() != {mac}:
            raise Refused("not alone")
        out.keep = dict.fromkeys(self._records())
        out.send.append((line, {"op": "ended"}))
        out.close.append(line)
        del self._lines[line]
        self._take_up({})

    # -- small things ------------------------------------------------------

    def _time(self, wall: int, out: Outcome) -> int:
        """How much time has passed, as far as anybody can tell.

        Everything granted is measured in this. A clock may be set, and a grant
        must neither end sooner because of that nor last for ever. So what counts
        are the steps from one message to the next. A step over a new start of
        the host counts as nothing: nobody knows how long it was, and counting
        too much would give away what somebody still believes to hold.
        """

        before = (self._passed, self._wall)
        if self._passed == 0:
            self._passed = wall
        elif not self._unwatched:
            self._passed += max(0, wall - self._wall)
        self._wall, self._unwatched = wall, False
        if (self._passed, wall) != before:
            out.keep["latest"] = [self._passed, wall]
        return self._passed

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
    "end": "_end",
}


_OPS = frozenset({"found", "hello", *_HANDLERS})


def _committed(share: Mapping[str, Any], now: int) -> int:
    """The most this share can still account for in any window ending now or later."""

    window = int(share["window"])
    live = int(share["units"]) if now < int(share["until"]) + window else 0
    return max(live, sum(int(units) for units, end in share["tail"] if end > now))


def greeting(space: str, nonce: str, audience: str) -> bytes:
    """What a Mac signs to prove who it is, to this relay, this once."""

    return canonical({"space": space, "nonce": nonce, "audience": audience})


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
    "Outcome", "PAGE_CHARS", "PROTOCOL", "Page", "Refused", "Relay", "cut_page",
    "fingerprint", "greeting",
]
