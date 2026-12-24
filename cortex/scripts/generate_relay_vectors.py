"""Write down what the relay answers, so that a second one can be held to it.

``cortex/link/relay.py`` is the reference. ``relay/cloudflare`` contains the same
logic in TypeScript, and two programs that ought to agree sooner or later do not.
So the reference is led through a number of stories, and every request is kept
together with the exact answer and a fingerprint of the records that a host then
holds. The other program has to give the same answers, to the character.

There are four kinds of stories:

*   Scenes that go right up to a limit and then one step further.
*   Good letters spoiled in one place, with a valid signature wherever there is
    one, so that nothing but the check in question can refuse them.
*   Macs that are not well, and say anything in any order at any time.
*   A few hours in the life of real, linked Macs, told by the simulator.

The result is plain text with one step per line. It could be a tenth of the size
if it were compressed, but then nobody would see in a review what a change of the
relay does to its answers, and showing that is half of its purpose. Only runs of
one repeated character, in letters that are large on purpose, are shortened.

Run it after changing the relay::

    python -m cortex.scripts.generate_relay_vectors

The lives stay as they were recorded, and only the answers in them are new. So a
change of the Macs does not look like a change of the relay. ``--new-lives``
records them again, when the Macs have something new to say.

``--check`` only compares, for continuous integration. ``--look-further N`` tells
N more of each of the last two kinds and writes them elsewhere, to search for
differences at length.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
import re
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest.mock import patch

from countermand.lab import Tape, Weather, play

from cortex.link import chain, envelope, meeting, membership, node, relay, roster, server, wire
from cortex.link.chain import NO_ENTRY, Entry, Tip
from cortex.link.envelope import (
    HANDED_BYTES,
    MAX_SEALED_BYTES,
    Card,
    Identity,
    canonical,
    encode,
)
from cortex.link.relay import FLOOR_MS, Outcome, Relay, cut_page, greeting
from cortex.link.roster import fingerprint, found
from cortex.link.stamps import Stamp
from cortex.tests.simulation.macs import EPOCH, SPACE, LinkStory

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "contracts" / "link" / "relay.json"

AUDIENCE = "relay.example"
PURSE, OTHER_PURSE = "c" * 32, "d" * 32
HOUR, DAY = 3_600_000, 86_400_000

LIVES: tuple[tuple[int, int, int], ...] = ((745, 3, 60), (459, 2, 60))
"""Seeds, numbers of Macs and lengths. When they were recorded, no other two of eight
hundred showed more of the relay in as few characters. The scenes show the rest."""
NONSENSE: tuple[tuple[int, int], ...] = ((131, 40),)
"""Seeds and lengths, chosen in the same way."""


# -- writing a story down ---------------------------------------------------


class Story:
    """What was asked of one relay, and what it answered.

    A story begins with a new start of the host (``unwatched``). ``records`` is
    what a host has stored after each step.
    """

    def __init__(self, name: str, stored: Mapping[str, Any] | None = None) -> None:
        self.name = name
        self.stored = copy.deepcopy(dict(stored or {}))
        self.records = copy.deepcopy(self.stored)
        self.absent_ms = relay.ABSENT_MS
        self.steps: list[dict[str, Any]] = []

    def note(self, step: dict[str, Any], outcome: Outcome) -> None:
        for key, value in outcome.keep.items():
            if value is None:
                self.records.pop(key, None)
            else:
                self.records[key] = copy.deepcopy(value)
        self.steps.append(
            copy.deepcopy(step)
            | {"gives": answer(outcome), "records": digest(self.records)}
            | ({"letters": [self._letter(page) for page in outcome.pages]} if outcome.pages else {})
        )

    def _letter(self, page: relay.Page) -> str | None:
        letter = cut_page(entries_after(self.records, page), page.n)
        return None if letter is None else short_hash(letter)

    def to_json(self) -> dict[str, Any]:
        return {"name": self.name, "absent_ms": self.absent_ms, "stored": self.stored}


def answer(outcome: Outcome) -> dict[str, Any]:
    """An outcome in a form both languages can write. Empty parts are left out."""

    parts = {
        "keep": outcome.keep,
        "send": [[line, letter] for line, letter in outcome.send],
        "pages": [
            {"line": p.line, "after": p.after, "only": p.only, "n": p.n} for p in outcome.pages
        ],
        "close": outcome.close,
    }
    return copy.deepcopy({name: part for name, part in parts.items() if part})


def entries_after(records: Mapping[str, Any], page: relay.Page) -> Iterator[str]:
    """The stored entries a page asks for: log after log, each in order."""

    for key in sorted(key for key in records if key.startswith("entry/")):
        _, mac, seq = key.split("/")
        if page.only in (None, mac) and int(seq) > page.after.get(mac, 0):
            yield wire.pack(records[key])


def digest(records: Mapping[str, Any]) -> str:
    return short_hash(wire.pack(dict(records)))


def short_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class Desk:
    """A relay on a desk, and a hand that passes it letters."""

    def __init__(self, name: str, *roster: dict[str, Any]) -> None:
        self.story = Story(name, {f"roster/{n:04d}": s for n, s in enumerate(roster, start=1)})
        self.now = EPOCH
        self._nonces = iter(range(1, 1 << 30))
        self._start()

    def _start(self) -> None:
        self.relay = Relay(
            SPACE, copy.deepcopy(self.story.records), unwatched=True, nonce=self._nonce
        )

    def _nonce(self) -> str:
        return f"{next(self._nonces):032x}"

    def restart(self) -> None:
        self._start()
        self.story.steps.append({"do": "restart"})

    def connect(self, line: str) -> str:
        assert self.relay.describe(line) is None, f"{line} is still open"
        outcome = self.relay.connect(line, AUDIENCE)
        nonce = str(outcome.send[0][1]["nonce"])
        self.story.note({"do": "connect", "line": line, "audience": AUDIENCE, "nonce": nonce}, outcome)
        return nonce

    def say(self, line: str, letter: Mapping[str, Any], *, after: int = 0) -> list[Any]:
        """Pass a letter on. Returns what comes back on the same line."""

        self.now += after
        read = wire.unpack(wire.pack(dict(letter)))
        outcome = self.relay.receive(line, read, self.now)
        self.story.note({"do": "say", "line": line, "now": self.now, "letter": dict(letter)}, outcome)
        return [back for to, back in outcome.send if to == line]

    def hang_up(self, line: str, *, after: int = 0) -> None:
        self.now += after
        outcome = self.relay.disconnect(line, self.now)
        self.story.note({"do": "hang up", "line": line, "now": self.now}, outcome)

    def prove(self, line: str, who: Identity) -> str:
        """Connect, and sign the challenge."""

        return encode(who.sign("hello", greeting(SPACE, self.connect(line), AUDIENCE)))

    def hello(self, line: str, who: Identity, *, token: int = 0, after: int = 0) -> list[Any]:
        letter = {"op": "hello", "mac": who.mac, "proof": self.prove(line, who), "token": token}
        return self.say(line, letter, after=after)

    def refused(self, line: str, letter: Mapping[str, Any], why: str, *, after: int = 0) -> None:
        said = self.say(line, letter, after=after)
        assert [back.get("why") for back in said] == [why], (letter, said)


# -- people and things ------------------------------------------------------


def identity(name: str) -> Identity:
    """The same keys on every machine, so that the same stories come out."""

    seed = hashlib.sha256(f"vector/{name}".encode()).digest()
    return Identity(seed.hex()[:32], seed, hashlib.sha256(seed).digest())


BOOK, STUDIO, MINI = identity("book"), identity("studio"), identity("mini")


def statement(by: Identity, n: Any, previous: Any, **content: Any) -> dict[str, Any]:
    body = {"n": n, "prev": previous, "by": by.mac, **content}
    return {**body, "sig": encode(by.sign("roster", canonical(body)))}


FOUNDED = found(BOOK)
JOINED = statement(BOOK, 2, fingerprint(FOUNDED), adds=STUDIO.card().to_json())


def entry(
    who: Identity, seq: int = 1, previous: str = NO_ENTRY, sealed: bytes = b"sealed", *,
    at: int = EPOCH, **more: Any,
) -> dict[str, Any]:
    stamp = Stamp(at, 0, who.mac)
    return Entry(SPACE, who.mac, seq, previous, stamp, 1, sealed, **more).signed_by(who).to_json()


def next_entry(who: Identity, last: Mapping[str, Any], sealed: bytes = b"sealed", **more: Any) -> dict[str, Any]:
    return entry(who, int(last["seq"]) + 1, Entry.from_json(last).digest, sealed, **more)


def two_macs(name: str) -> Desk:
    desk = Desk(name, FOUNDED, JOINED)
    desk.hello("book", BOOK)
    desk.hello("studio", STUDIO)
    return desk


def share(n: int, want: int, **more: Any) -> dict[str, Any]:
    return {
        "op": "share", "purse": PURSE, "window_ms": HOUR, "hold_ms": DAY, "want": want, "limit": 6,
        "since": [EPOCH, 0, BOOK.mac], "used": [], "n": n, **more,
    }


def floor(n: int = 1, idle: int = 0) -> dict[str, Any]:
    return {"op": "floor", "idle_ms": idle, "n": n}


def head(token: int, box: str | None = "where") -> dict[str, Any]:
    """Where the person left off: sealed and signed, but the relay judges neither."""

    sig = None if box is None else "signed"
    return {"op": "head", "mac": BOOK.mac, "token": token, "epoch": 1, "box": box, "sig": sig}


def fetch(after: Mapping[str, int], n: int = 1) -> dict[str, Any]:
    return {"op": "fetch", "after": dict(after), "n": n}


# -- scenes -----------------------------------------------------------------


def at_the_door() -> Desk:
    """Who gets in, and what the others are told."""

    desk = Desk("at the door")
    proof = desk.prove("a", BOOK)
    desk.refused("a", {"op": "hello", "mac": BOOK.mac, "proof": proof, "token": 0}, "not linked")
    desk.say("a", floor())  # its line is closed, so nobody is listening
    borrowed = statement(STUDIO, 1, NO_ENTRY, adds=BOOK.card().to_json())
    letter = {"op": "found", "statement": borrowed, "proof": desk.prove("aa", STUDIO), "token": 0}
    desk.refused("aa", letter, "not linked")
    letter = {"op": "found", "statement": JOINED, "proof": desk.prove("ab", BOOK), "token": 0}
    desk.refused("ab", letter, "out of turn")
    letter = {"op": "found", "statement": FOUNDED, "proof": desk.prove("b", BOOK), "token": 0}
    desk.say("b", letter)
    letter = {"op": "found", "statement": FOUNDED, "proof": desk.prove("c", BOOK), "token": 0}
    desk.say("c", letter, after=5)  # the founder never heard the first welcome
    desk.say("b", floor())
    for line, who, stated in (
        ("d", STUDIO, found(STUDIO)),
        ("e", MINI, found(MINI)),
    ):
        letter = {"op": "found", "statement": stated, "proof": desk.prove(line, who), "token": 0}
        desk.refused(line, letter, "taken")
    desk.refused("c", {"op": "hello", "mac": BOOK.mac, "proof": proof, "token": 0}, "already in")
    desk.refused("c", {"op": "sing"}, "unknown")
    for op in ("constructor", "__proto__", "toString", "", 5, None, ["floor"], "\ud800"):
        desk.refused("c", {"op": op}, "unknown")
    desk.refused("c", {"up": "floor"}, "unknown")

    desk.say("c", {"op": "roster", "statement": JOINED})
    desk.connect("f")
    desk.refused("f", {"op": "floor", "idle_ms": 0, "n": 1, "proof": proof, "token": 0}, "who are you")
    desk.connect("g")
    desk.refused("g", {"op": "sing"}, "unknown")
    for line, signed in (
        ("h", STUDIO.sign("hello", greeting(SPACE, "another nonce", AUDIENCE))),
        ("i", STUDIO.sign("entry", greeting(SPACE, f"{9:032x}", AUDIENCE))),
        ("j", b""),
        ("k", bytes(64)),
    ):
        desk.connect(line)
        letter = {"op": "hello", "mac": STUDIO.mac, "proof": encode(signed), "token": 0}
        desk.refused(line, letter, "not proven")
    desk.hello("l", STUDIO, after=7)
    desk.hang_up("nobody")
    desk.connect("m")
    desk.hang_up("m")
    desk.hang_up("l", after=11)
    desk.hang_up("c", after=-50)  # the clock was set back a little
    desk.hello("n", BOOK, after=-1_000)
    return desk


def how_bytes_are_written() -> Desk:
    """Base64 can spell the same bytes in several ways. Only one of them counts."""

    def other_alphabet(proof: str) -> str:
        return proof.replace("-", "+").replace("_", "/")

    def spare_bits(proof: str) -> str:
        """The last character of a proof stands for two bits. The rest of it must be zero."""

        return proof[:-1] + chr(ord(proof[-1]) + 1)

    ways: list[Callable[[str], str]] = [
        other_alphabet, spare_bits, lambda p: p + "=", lambda p: p + "==", lambda p: "=" + p,
        lambda p: p[:-1], lambda p: p[:-2], lambda p: p[:-2] + "=", lambda p: p + "A",
        lambda p: p + "AAA", lambda p: p + "\n", lambda p: p[:40] + "." + p[41:], lambda p: p[:-1] + "é",
    ]
    desk = Desk("how bytes are written", FOUNDED, JOINED)
    for number, way in enumerate(ways):
        line = f"line {number}"
        proof = desk.prove(line, BOOK)
        assert way(proof) != proof
        desk.say(line, {"op": "hello", "mac": BOOK.mac, "proof": way(proof), "token": 0})
    return desk


def shutting_out(gone: Identity, last: Tip, *staying: Identity) -> dict[str, Any]:
    """What a statement says that shuts a Mac out. The keys in it are not real."""

    keys = {mac.mac: encode(bytes(HANDED_BYTES)) for mac in staying}
    return {"removes": gone.mac, "last": [last.seq, last.digest], "keys": keys}


def who_belongs() -> Desk:
    """Adding up to eight Macs, and shutting some of them out again."""

    desk = two_macs("who belongs")

    def state(line: str, by: Identity, why: str | None = None, **content: Any) -> None:
        """Say the next thing in order, and check whether it is taken."""

        chain = desk.relay._roster.statements
        made = statement(by, len(chain) + 1, fingerprint(chain[-1]), **content)
        letter = {"op": "roster", "statement": made}
        if why is None:
            desk.say(line, letter)
            assert desk.relay._roster.statements[-1] == made, desk.story.steps[-1]
        else:
            desk.refused(line, letter, why)

    card = MINI.card().to_json()
    for wrong in (
        statement(BOOK, 2, fingerprint(JOINED), adds=card),
        statement(BOOK, 4, fingerprint(JOINED), adds=card),
        statement(BOOK, 3, fingerprint(FOUNDED), adds=card),
    ):
        desk.refused("book", {"op": "roster", "statement": wrong}, "out of turn")
    state("book", STUDIO, "not yours", adds=card)
    state("studio", MINI, "not linked", adds=card)
    forged = {**statement(BOOK, 3, fingerprint(JOINED), adds=card), "by": STUDIO.mac}
    desk.refused("studio", {"op": "roster", "statement": forged}, "malformed")
    state("studio", STUDIO, "taken", adds=STUDIO.card().to_json())
    state("studio", STUDIO, "not linked", **shutting_out(MINI, Tip(), BOOK, STUDIO))
    desk.refused("studio", {"op": "end"}, "not alone")

    # Six more fit, the seventh does not.
    spares = [identity(f"spare {number}") for number in range(6)]
    for who in (MINI, *spares[:-1]):
        state("studio", STUDIO, adds=who.card().to_json())
    state("studio", STUDIO, "full", adds=spares[-1].card().to_json())

    # The mini speaks, has offered its desk, holds shares and wrote one entry.
    desk.hello("mini", MINI, after=20)
    desk.say("mini", floor())
    desk.say("mini", head(1))
    desk.say("mini", share(1, 2, hold_ms=1_000))
    desk.say("mini", share(1, 1, purse=OTHER_PURSE))
    written = entry(MINI)
    desk.say("mini", {"op": "append", "entry": written})
    end = Tip(1, Entry.from_json(written).digest)
    staying = [BOOK, STUDIO, *spares[:-1]]
    state("book", BOOK, "out of turn", **shutting_out(MINI, Tip(), *staying))
    state("book", BOOK, "malformed", **shutting_out(MINI, end, *staying[1:]))
    state("book", BOOK, "malformed", **shutting_out(MINI, end, *staying, MINI))
    state("book", BOOK, "malformed", **shutting_out(MINI, end, *staying[:-1], spares[-1]))
    one_short = shutting_out(MINI, end, *staying)
    one_short["keys"][STUDIO.mac] = encode(bytes(HANDED_BYTES - 1))
    state("book", BOOK, "malformed", **one_short)
    state("mini", MINI, "malformed", **shutting_out(MINI, end, *staying))
    state("book", BOOK, **shutting_out(MINI, end, *staying))
    desk.say("mini", floor())
    desk.hello("mini again", MINI)
    state("book", BOOK, "taken", adds=card)
    # It may not know yet. So its turn and its shares end when they would have.
    desk.say("book", floor())
    desk.say("book", share(1, 6))
    desk.say("book", floor(2), after=FLOOR_MS)
    desk.say("book", share(2, 6), after=HOUR)
    desk.say("book", share(3, 6), after=1_000)
    state("studio", STUDIO, **shutting_out(BOOK, Tip(), STUDIO, *spares[:-1]))
    desk.say("studio", floor())
    return desk


def the_last_one() -> Desk:
    """The last Mac leaves, and nothing remains. Then somebody begins again."""

    desk = two_macs("the last one")
    desk.say("book", floor(), after=5)
    desk.say("book", head(1))
    desk.say("book", share(1, 2))
    first = entry(BOOK)
    for raw in (first, next_entry(BOOK, first), entry(STUDIO)):
        desk.say("book" if raw["mac"] == BOOK.mac else "studio", {"op": "append", "entry": raw})
    summary = next_entry(BOOK, next_entry(BOOK, first), covers={BOOK.mac: 2})
    desk.say("book", {"op": "append", "entry": summary})
    # The studio never read that summary. Once it is out, nobody needs the rest.
    end = Tip(1, Entry.from_json(entry(STUDIO)).digest)
    alone = statement(BOOK, 3, fingerprint(JOINED), **shutting_out(STUDIO, end, BOOK))
    desk.say("book", {"op": "roster", "statement": alone})
    desk.connect("somebody")
    desk.say("book", {"op": "end"}, after=1)
    assert not desk.story.records
    desk.say("book", floor())
    letter = {"op": "found", "statement": found(STUDIO), "proof": "", "token": 0}
    desk.say("anew", {**letter, "proof": desk.prove("anew", STUDIO)}, after=-60)
    desk.say("anew", {"op": "append", "entry": entry(STUDIO)})
    summary = next_entry(STUDIO, entry(STUDIO), covers={STUDIO.mac: 1})
    desk.say("anew", {"op": "append", "entry": summary})
    desk.say("anew", {"op": "end"})
    assert not desk.story.records
    return desk


def the_floor() -> Desk:
    """One voice at a time, right up to the last millisecond of a grant."""

    desk = two_macs("the floor")
    desk.say("book", floor(1, idle=4_000), after=1_000)
    desk.say("studio", floor(1, idle=14_999), after=20_998)  # 9,999 ms later than the book
    desk.say("studio", floor(2, idle=14_999), after=1)  # 10,000
    desk.say("studio", floor(3, idle=14_999), after=1)  # 10,001: please yield
    desk.say("studio", floor(4, idle=15_000), after=5_000)  # no longer at it
    desk.say("book", floor(2, idle=60_000), after=1)  # renewed, and the touch is remembered
    desk.say("studio", floor(5, idle=14_000), after=1)
    desk.say("book", {"op": "yield", "token": 0})
    desk.say("studio", {"op": "yield", "token": 1})
    desk.say("studio", {"op": "yield"})  # not the holder, so nobody reads on
    desk.refused("book", {"op": "yield"}, "malformed")
    desk.say("book", {"op": "yield", "token": 1})
    desk.say("book", {"op": "yield", "token": 1})
    desk.say("studio", floor(6), after=3)
    desk.say("book", floor(3), after=FLOOR_MS - 1)
    desk.say("book", floor(4), after=1)
    desk.say("book", floor(5), after=FLOOR_MS + 5)  # nobody took it: the same token goes on
    desk.hello("studio again", STUDIO, after=FLOOR_MS - 1)
    desk.hello("studio once more", STUDIO, after=1)
    desk.say("studio once more", floor(7, idle=1 << 52))
    # The studio vanishes. Its grant outlives its connection and a new start.
    # How long the relay was off, nobody knows, so that does not count.
    desk.hang_up("studio once more", after=60_000)
    desk.hang_up("book")
    desk.restart()
    desk.hello("book", BOOK, token=3, after=DAY)
    desk.say("book", floor(6), after=FLOOR_MS - 60_000 - 1)
    desk.say("book", floor(7), after=1)
    # The records were restored from a copy: one Mac remembers a later token.
    desk.hello("studio", STUDIO, token=9, after=2)
    desk.say("book", floor(8, idle=0), after=FLOOR_MS - 1)
    desk.say("studio", floor(8, idle=0), after=1)
    desk.hello("studio later", STUDIO, token=1 << 52)
    desk.say("studio later", floor(9), after=FLOOR_MS)
    return desk


def a_clock_that_is_set() -> Desk:
    """The relay's clock was hours wrong. Putting it right ends nothing that was granted."""

    desk = two_macs("a clock that is set")
    desk.say("book", floor(), after=8 * HOUR)
    desk.say("book", share(1, 5))
    later = desk.now
    desk.restart()  # it is put right while the relay is off
    desk.hello("studio", STUDIO, after=-8 * HOUR)
    desk.say("studio", {"op": "append", "entry": entry(STUDIO, at=later)})  # it judges no date
    desk.say("studio", share(1, 6, limit=5, since=[later, 0, "a"]))
    desk.say("studio", floor(1), after=FLOOR_MS - 1)
    desk.say("studio", floor(2), after=1)
    desk.hello("book", BOOK, after=-DAY)  # it is set back while the relay runs
    desk.say("book", floor(3), after=FLOOR_MS - 1)
    desk.say("book", floor(4), after=1)
    desk.restart()  # and once more it was far behind
    desk.hello("studio again", STUDIO, after=DAY)
    desk.say("studio again", floor(5), after=FLOOR_MS - 1)
    desk.say("studio again", floor(6), after=1)
    return desk


def where_the_person_left_off() -> Desk:
    desk = two_macs("where the person left off")
    desk.refused("book", head(0), "stale")
    desk.say("book", floor())
    desk.refused("book", head(0), "stale")
    desk.refused("studio", head(1), "stale")
    desk.say("book", head(1), after=1)
    desk.say("studio", {**head(1, None), "mac": STUDIO.mac})  # it has made none
    desk.refused("studio", {**head(1, None), "mac": None}, "malformed")
    desk.say("studio", head(1, None))  # everything is erased, and the other one is away
    desk.say("book", head(1), after=1)
    desk.say("book", head(0, None))
    desk.say("book", head(0, None))
    # Sixty-four thousand characters, some of which JavaScript counts as two.
    limit = relay.MAX_HEAD_CHARS
    desk.say("book", head(1, "😀" + "a" * (limit - 1)))
    desk.refused("book", head(1, "a" * (limit + 1)), "malformed")
    desk.say("book", head(1, 'half a pair \ud800, "quotes", \x00\x1f\x7f\u2028 and é'))
    desk.hello("studio in time", STUDIO, after=relay.HEAD_MS - 1)
    desk.hello("studio too late", STUDIO, after=1)
    desk.hello("studio later still", STUDIO)
    return desk


def shares_of_a_limit() -> Desk:
    """Parts that never add up to more than the whole."""

    desk = two_macs("shares of a limit")
    desk.say("book", share(1, 4))
    desk.say("studio", share(1, 4))
    desk.say("studio", share(2, 4, purse=OTHER_PURSE))
    desk.refused("book", share(1, 1), "old")
    desk.refused("book", share(0, 1, purse="e" * 32), "old")
    desk.say("book", share(2, 1, used=[[2, 1_000], [1, HOUR - 1], [1, HOUR]]), after=5)
    desk.say("studio", share(3, 6))  # what the book used still counts
    desk.say("studio", share(4, 6), after=1)
    desk.say("studio", share(5, 6), after=HOUR - 1_001)
    desk.say("studio", share(6, 6), after=1)
    # A share that has ended counts for one more window.
    desk.say("book", share(3, 1, hold_ms=1_000))
    desk.say("studio", share(7, 6), after=1_000 + HOUR - 1)
    desk.say("studio", share(8, 6), after=1)
    desk.say("book", share(4, 6, hold_ms=0))
    desk.say("book", share(5, 1))
    # The limit written last counts. Ties go by tick, then by name, letter by letter.
    since = desk.now
    desk.say("book", share(6, 9, limit=8, since=[since, 0, "a"]))
    desk.say("book", share(7, 9, limit=1, since=[since, 0, "a"]))
    desk.say("book", share(8, 9, limit=9, since=[since, 0, "\uffff"]))
    desk.say("book", share(9, 9, limit=10, since=[since, 0, "😀"]))
    desk.say("book", share(10, 9, limit=11, since=[since, 0, "\uffff"]))
    desk.say("book", share(11, 9, limit=7, since=[since, 1, "a"]))
    desk.say("book", share(12, 9, limit=2, since=[since, 0, "z"]))
    desk.say("book", share(13, 9, limit=8, since=[since, (1 << 20) - 1, "a"]))
    desk.refused("book", share(14, 9, limit=9, since=[since, 1 << 20, "a"]), "malformed")
    # Whatever its date: the clock that is wrong may be the relay's.
    desk.say("studio", share(9, 9, limit=4, since=[since + DAY, 0, "b"]))
    desk.say("studio", share(10, 9, limit=5, since=[since + HOUR, 0, "b"]))
    # Whoever has a share may keep it until it ends, although the limit is lower by now.
    third = "9" * 32
    lower: dict[str, Any] = {"limit": 1, "since": [since, 1, "a"], "purse": third}
    desk.say("book", share(14, 4, purse=third, hold_ms=1_000))
    desk.say("book", share(15, 5, hold_ms=1_000, **lower), after=999)
    desk.say("book", share(16, 4, **lower), after=1_000)
    # Numbers whose sum is more than JavaScript holds exactly.
    most = wire.MAX_WHOLE
    desk.say("book", share(12, 1, limit=most, used=[[most, 0], [most, 0], [1, 0]], purse="a" * 32))
    desk.say("studio", share(13, most, limit=most, purse="a" * 32))
    desk.say("studio", share(14, 1, used=[[1, most]], purse="a" * 32))
    desk.say("studio", share(15, 1, used=[[1, n] for n in range(relay.MAX_USED)], purse="b" * 32))
    too_much: list[dict[str, Any]] = [
        {"used": [[1, n] for n in range(relay.MAX_USED + 1)]},
        {"window_ms": 0},
        {"window_ms": relay.MAX_WINDOW_MS + 1},
        {"hold_ms": relay.MAX_HOLD_MS + 1},
        {"used": ["ab"]},
        {"used": [{"a": 1, "b": 2}]},
        {"used": [[1]]},
        {"used": [[1, 2, 3]]},
    ]
    for n, more in enumerate(too_much, start=20):
        desk.refused("book", share(n, 1, **more), "malformed")
    desk.say("book", share(40, 1, window_ms=relay.MAX_WINDOW_MS))
    desk.hang_up("studio", after=1)
    desk.restart()
    desk.hello("book", BOOK, after=1)
    desk.say("book", share(41, 99))
    return desk


def the_logs() -> Desk:
    """One log per Mac, in order, and dropped once a summary contains it."""

    desk = Desk("the logs", FOUNDED, JOINED)
    third = statement(BOOK, 3, fingerprint(JOINED), adds=MINI.card().to_json())
    desk.hello("book", BOOK)
    desk.say("book", {"op": "roster", "statement": third})
    desk.hello("studio", STUDIO)

    def append(line: str, raw: Mapping[str, Any], *, after: int = 0) -> list[Any]:
        return desk.say(line, {"op": "append", "entry": raw}, after=after)

    first = entry(BOOK)
    desk.say("book", fetch({}))  # there is nothing, but it was asked
    append("book", first)
    append("book", first)
    append("studio", first)
    append("book", entry(BOOK, sealed=b"another"))
    append("book", entry(BOOK, 3))
    second = next_entry(BOOK, first)
    append("book", second)
    append("book", {**next_entry(BOOK, second), "sig": first["sig"]})
    append("book", {**entry(BOOK, 3, second["prev"]), "prev": "\ud800" * 64})
    append("book", {**second, "prev": "\ud800" * 64})
    foreign = Entry("6" * 32, BOOK.mac, 3, second["prev"], Stamp(EPOCH, 0, BOOK.mac), 1, b"x")
    append("book", foreign.signed_by(BOOK).to_json())
    desk.say("studio", fetch({BOOK.mac: 1}, 1))
    desk.say("studio", fetch({BOOK.mac: 1}, 2))
    desk.say("studio", {"op": "read", "upto": {BOOK.mac: 2, "9" * 32: 7}})

    # The studio sums up, claiming more than there is. The mini has been away.
    own = entry(STUDIO)
    append("studio", own)
    summary = next_entry(STUDIO, own, covers={BOOK.mac: 99, STUDIO.mac: 99, "9" * 32: 3})
    append("studio", summary)
    desk.say("book", {"op": "read", "upto": {BOOK.mac: 2, STUDIO.mac: 1}})
    desk.hello("mini", MINI, after=5)
    desk.hang_up("mini")
    desk.say("book", {"op": "read", "upto": {BOOK.mac: 2, STUDIO.mac: 2}}, after=relay.ABSENT_MS - 1)
    desk.say("book", {"op": "read", "upto": {BOOK.mac: 2, STUDIO.mac: 2}}, after=1)
    # The mini comes back. What it lacks exists only in the summary.
    desk.hello("mini", MINI)
    desk.say("mini", fetch({}))
    desk.say("mini", fetch({BOOK.mac: 2}))
    desk.say("mini", fetch({BOOK.mac: 2, STUDIO.mac: 1}))
    # A summary by somebody who had read too little is kept, but not relied on.
    early = entry(MINI, covers={BOOK.mac: 1})
    append("mini", early)
    append("mini", next_entry(MINI, early, covers={BOOK.mac: 2, STUDIO.mac: 1, MINI.mac: 1}))
    everything = {BOOK.mac: 2, STUDIO.mac: 2, MINI.mac: 2}
    desk.say("book", {"op": "read", "upto": everything})
    desk.say("studio", fetch(everything))
    desk.say("studio", {"op": "read", "upto": everything})
    desk.say("book", fetch({}))
    many = {f"{n:032x}": 0 for n in range(chain.MOST_LOGS + 1)}
    desk.refused("book", fetch(many), "malformed")
    del many[f"{0:032x}"]
    desk.say("book", {"op": "read", "upto": many})
    append("book", next_entry(BOOK, second, covers=many))
    return desk


def long_entries() -> Desk:
    """Letters of the largest size, and pages that are full to the last character."""

    desk = two_macs("long entries")
    longest = entry(BOOK, sealed=bytes(MAX_SEALED_BYTES))
    desk.say("book", {"op": "append", "entry": longest})
    too_long = next_entry(BOOK, longest, bytes(MAX_SEALED_BYTES + 1))
    desk.refused("book", {"op": "append", "entry": too_long}, "too large")
    # Two entries that fill a page exactly. A third one never fits.
    empty = len(wire.pack(entry(STUDIO, sealed=b"")))
    first = entry(STUDIO, sealed=bytes(90_000))
    desk.say("studio", {"op": "append", "entry": first})
    room = relay.PAGE_CHARS - len(wire.pack(first)) - empty
    second = next_entry(STUDIO, first, bytes(room * 3 // 4))
    desk.say("studio", {"op": "append", "entry": second})
    assert len(wire.pack(first)) + len(wire.pack(second)) == relay.PAGE_CHARS
    third = next_entry(STUDIO, second, b"")
    desk.say("studio", {"op": "append", "entry": third})
    for book, studio in ((0, 0), (0, 3), (1, 0), (1, 1), (1, 3)):
        desk.say("studio", fetch({BOOK.mac: book, STUDIO.mac: studio}))
    # One character more, and the page ends earlier.
    fourth = next_entry(STUDIO, third, bytes(90_001))
    desk.say("studio", {"op": "append", "entry": fourth})
    desk.say("studio", {"op": "append", "entry": next_entry(STUDIO, fourth, bytes(room * 3 // 4))})
    desk.say("studio", fetch({BOOK.mac: 1, STUDIO.mac: 3}))
    return desk


# -- spoiled letters --------------------------------------------------------

MISSING = object()


def odd_things(instead_of: Any) -> tuple[Any, ...]:
    """What might stand in a place where it should not, by what belongs there."""

    if isinstance(instead_of, int):
        return (MISSING, None, True, -1, wire.MAX_WHOLE, "1", [1])
    if isinstance(instead_of, str):
        return (MISSING, None, 5, "", "x", "\ud800", ["a"])
    return (MISSING, None, 5, "ab", [], {}, [[]], {"__proto__": 1})


def spoil(letter: Mapping[str, Any], *, deep: int = 9) -> Iterator[tuple[str, dict[str, Any]]]:
    """A letter again and again, each time wrong in one place, which is named."""

    def places(value: Any, deep: int) -> Iterator[tuple[Any, Any]]:
        if deep and isinstance(value, dict | list):
            for key in list(value) if isinstance(value, dict) else range(len(value)):
                yield value, key
                yield from places(value[key], deep - 1)

    whole = copy.deepcopy(dict(letter))
    for around, key in list(places(whole, deep)):
        right = around[key]
        for odd in odd_things(right):
            if odd is MISSING:
                del around[key]
            else:
                around[key] = copy.deepcopy(odd)
            yield str(key), copy.deepcopy(whole)
            if odd is MISSING and isinstance(around, list):
                around.insert(key, right)
            else:
                around[key] = right
    yield "more", {**whole, "more": {"\ud800": [1]}}


def spoiled_requests() -> Desk:
    desk = two_macs("spoiled requests")
    for good in (
        fetch({BOOK.mac: 0}),
        {"op": "read", "upto": {BOOK.mac: 0}},
        floor(),
        {"op": "yield", "token": 1},
        head(1),
        share(1, 1, used=[[1, 5]]),
    ):
        for _, bad in spoil(good):
            desk.say("studio", bad)
    return desk


def spoiled_entries() -> Desk:
    """Signed again after they were spoiled, so that only the checks can tell."""

    desk = two_macs("spoiled entries")
    good = entry(BOOK, covers={BOOK.mac: 0})
    for where, bad in spoil(good):
        if where not in ("sig", "box"):
            header = {key: value for key, value in bad.items() if key not in ("sig", "box")}
            bad["sig"] = encode(BOOK.sign("entry", _bytes(header) + b"\nsealed"))
        desk.say("book", {"op": "append", "entry": bad})
    for more in ({"covers": None}, {"box": good["box"] + "="}):
        desk.say("book", {"op": "append", "entry": {**entry(BOOK), **more}})
    for whole in odd_things({}):
        desk.say("book", {"op": "append"} | ({} if whole is MISSING else {"entry": whole}))
    desk.say("book", {"op": "append", "entry": good})
    return desk


def spoiled_statements() -> Desk:
    desk = two_macs("spoiled statements")
    chain = {"n": 3, "prev": fingerprint(JOINED), "by": BOOK.mac}
    for good in (
        {**chain, "adds": MINI.card().to_json()},
        {**chain, **shutting_out(STUDIO, Tip(), BOOK)},
    ):
        for where, bad in spoil(good):
            if good.keys() == {"n", "prev", "by", "adds"} or where not in chain:
                signature = encode(BOOK.sign("roster", _bytes(bad)))
                desk.say("book", {"op": "roster", "statement": {**bad, "sig": signature}})
    for signature in odd_things("a signature"):
        more = {} if signature is MISSING else {"sig": signature}
        desk.say("book", {"op": "roster", "statement": {**good, **more}})
    return desk


def spoiled_greetings() -> Desk:
    """Whoever cannot say who they are gets one try per connection."""

    desk = Desk("spoiled greetings")
    number = 0
    for good in (
        {"op": "found", "statement": FOUNDED, "proof": "", "token": 0},
        {"op": "hello", "mac": BOOK.mac, "proof": "", "token": 0},
    ):
        for where, bad in spoil(good, deep=1):
            number += 1
            proof = desk.prove(f"line {number}", BOOK)
            desk.say(f"line {number}", bad if where == "proof" else {**bad, "proof": proof})
    return desk


def nonsense(seed: int, steps: int) -> Desk:
    """Three Macs that are not well: anything, in any order, at any time."""

    rng = random.Random(seed)
    third = statement(BOOK, 3, fingerprint(JOINED), adds=MINI.card().to_json())
    desk = Desk(f"nonsense {seed}", FOUNDED, JOINED, third)
    macs = {"book": BOOK, "studio": STUDIO, "mini": MINI}
    last: dict[str, dict[str, Any]] = {}
    numbers = iter(range(1, 1 << 30))

    def seq() -> int:
        return rng.randrange(6)

    def letter(name: str) -> dict[str, Any]:
        who, token = macs[name], desk.relay._floor["token"] - rng.choice([0, 0, 0, 1])
        reach = {mac.mac: seq() for mac in rng.sample([*macs.values()], rng.randrange(4))}
        written = next_entry(who, last[name]) if name in last else entry(who)
        if rng.random() < 0.3:
            written = next_entry(who, last[name], covers=reach) if name in last else entry(who, covers=reach)
        used = [[rng.randrange(4), rng.choice([0, 1_000, HOUR - 1])] for _ in range(rng.randrange(3))]
        since = [desk.now + rng.choice([-HOUR, 0, 0, HOUR, DAY]), seq(), who.mac]
        return rng.choice(
            [
                floor(next(numbers), rng.choice([0, 0, 14_999, 15_000, HOUR])),
                floor(next(numbers), 0),
                {"op": "yield", "token": max(0, token)},
                head(max(0, token), rng.choice(["here", "there", None])),
                share(next(numbers), seq(), hold_ms=rng.choice([0, 1_000, HOUR]), used=used,
                      limit=rng.randrange(9), since=since),
                {"op": "append", "entry": written},
                {"op": "append", "entry": written},
                fetch(reach, next(numbers)),
                {"op": "read", "upto": {mac.mac: 99 for mac in macs.values()}},
            ]
        )

    lines = dict.fromkeys(macs, "")
    for _ in range(steps):
        name = rng.choice([*macs])
        line = lines[name]
        after = rng.choice(
            [0, 1, 1, 4_000, 9_999, 10_001, FLOOR_MS - 1, FLOOR_MS, HOUR, DAY, -5_000]
            + [relay.ABSENT_MS] * (rng.random() < 0.1)
        )
        if line not in desk.relay._lines or rng.random() < 0.05:
            lines[name] = f"{name} {next(numbers)}"
            token = rng.choice([0, 0, desk.relay._floor["token"] + 1])
            desk.hello(lines[name], macs[name], token=token, after=after)
        elif rng.random() < 0.05:
            desk.hang_up(line, after=after)
        elif rng.random() < 0.02:
            desk.restart()
        else:
            said = letter(name)
            if rng.random() < 0.15:
                said = rng.choice([*spoil(said)])[1]
            back = desk.say(line, said, after=after)
            if back and back[0]["op"] == "kept":
                last[name] = said["entry"]
    return desk


def _bytes(body: Any) -> bytes:
    """What to sign. Half a surrogate pair cannot be signed by anyone."""

    try:
        return canonical(body)
    except UnicodeEncodeError:
        return b""


# -- lives ------------------------------------------------------------------


class Overheard(LinkStory):
    """A few hours of linked Macs, with somebody at the relay who writes it all down."""

    def __init__(self, name: str, seed: int, macs: int) -> None:
        self.story: Story | None = None
        self.title = name
        super().__init__(Tape(seed), Weather(crash=0.02), macs=macs)

    def _awake_relay(self) -> Any:
        return Listener(super()._awake_relay(), self._told())

    def _told(self) -> Story:
        if self.story is None:
            self.story = Story(self.title, self.relay_disk)
            self.story.absent_ms = self.relay.absent_ms
        return self.story

    def _relay_dies(self, *offsets: int) -> None:
        super()._relay_dies(*offsets)
        self._told().steps.append({"do": "restart"})


class Listener:
    """Stands in front of the relay and notes what goes in and what comes out."""

    def __init__(self, real: Relay, story: Story) -> None:
        self._real, self._story = real, story

    def connect(self, line: str, audience: str) -> Outcome:
        outcome = self._real.connect(line, audience)
        nonce = outcome.send[0][1]["nonce"]
        self._story.note(
            {"do": "connect", "line": line, "audience": audience, "nonce": nonce}, outcome
        )
        return outcome

    def disconnect(self, line: str, now: int) -> Outcome:
        outcome = self._real.disconnect(line, now)
        self._story.note({"do": "hang up", "line": line, "now": now}, outcome)
        return outcome

    def receive(self, line: str, letter: dict[str, Any], now: int) -> Outcome:
        outcome = self._real.receive(line, letter, now)
        self._story.note({"do": "say", "line": line, "now": now, "letter": letter}, outcome)
        return outcome


def life(seed: int, macs: int, steps: int) -> Story:
    told = Overheard(f"life {seed} of {macs} Macs", seed, macs)
    broken = play(told, steps=steps)
    assert broken is None and told.story is not None, broken
    return told.story


def told_again(told: Mapping[str, Any]) -> Story:
    """The same letters at the same times, and what the relay answers to them now."""

    story = Story(told["story"]["name"], told["story"]["stored"])
    story.absent_ms = told["story"]["absent_ms"]
    nonce = ""

    def new_start() -> Relay:
        return Relay(
            SPACE, copy.deepcopy(story.records), unwatched=True,
            absent_ms=story.absent_ms, nonce=lambda: nonce,
        )

    clerk = new_start()
    for told_step in told["steps"]:
        step = {k: v for k, v in told_step.items() if k not in ("gives", "records", "letters")}
        if step["do"] == "restart":
            clerk = new_start()
            story.steps.append(step)
            continue
        if step["do"] == "connect":
            nonce = step["nonce"]
            outcome = clerk.connect(step["line"], step["audience"])
        elif step["do"] == "say":
            outcome = clerk.receive(step["line"], copy.deepcopy(step["letter"]), step["now"])
        else:
            outcome = clerk.disconnect(step["line"], step["now"])
        story.note(step, outcome)
    return story


def recorded_lives() -> Iterator[Story]:
    told = stretch(json.loads(CONTRACT.read_text(encoding="ascii")))
    return (told_again(one) for one in told["relay"] if one["story"]["name"].startswith("life "))


class Glass:
    """Stands in for sealing: short, and the same on every machine.

    A real box is a few hundred random bytes. The relay cannot tell the
    difference, but the size of the contract can.
    """

    def __init__(self) -> None:
        self._contents: dict[bytes, Any] = {}

    def _hide(self, contents: Any, size: int) -> bytes:
        name = hashlib.sha256(repr((contents, len(self._contents))).encode()).digest()
        name = name[:size].ljust(size, b"\0")
        self._contents[name] = copy.deepcopy(contents)
        return name

    def seal(self, key: bytes, contents: Mapping[str, Any], bound_to: bytes) -> bytes:
        return self._hide(dict(contents), 6)

    def unseal(self, key: bytes, sealed: bytes, bound_to: bytes) -> dict[str, Any]:
        return dict(copy.deepcopy(self._contents[sealed]))

    def new_key(self) -> bytes:
        return self._hide("a key", 32)

    def hand_over(self, card: Card, secret: bytes, purpose: str) -> bytes:
        return self._hide(secret, HANDED_BYTES)

    def open_from(self, reader: Identity, sealed: bytes, purpose: str) -> bytes:
        return bytes(self._contents[sealed])


def behind_glass(tell: Callable[[], Iterable[Story]]) -> list[Story]:
    """Tell stories in which nothing is left to chance, not even the sealing."""

    glass = Glass()
    stand_ins: list[tuple[Any, str, Any]] = [
        (chain, "seal", glass.seal), (chain, "unseal", glass.unseal),
        (node, "seal", glass.seal), (node, "unseal", glass.unseal),
        (membership, "new_key", glass.new_key),
        (Card, "hand_over", lambda card, secret, purpose: glass.hand_over(card, secret, purpose)),
        (Identity, "open_from", lambda who, sealed, purpose: glass.open_from(who, sealed, purpose)),
    ]
    with ExitStack() as patches:
        for place, name, stand_in in stand_ins:
            patches.enter_context(patch.object(place, name, stand_in))
        return list(tell())


# -- the first meeting, and the way letters are written ----------------------


def meetings() -> list[dict[str, Any]]:
    """What the relay says at the place where two Macs first meet."""

    place = meeting.Meeting(opened_at=EPOCH)
    steps: list[dict[str, Any]] = []

    def join(line: str, role: Any, after: int) -> None:
        now = EPOCH + after
        gives = place.join(line, role, now)
        steps.append({"do": "join", "line": line, "as": role, "now": now, "gives": gives})

    def letter(line: str, said: Any) -> None:
        steps.append({"do": "letter", "line": line, "letter": said, "gives": place.pass_on(line, said)})

    def leave(line: str) -> None:
        place.leave(line)
        steps.append({"do": "leave", "line": line, "gives": None})

    join("g", "guest", 0)
    join("h", "host", 0)
    letter("h", {"op": "letter", "box": "nobody there yet"})
    join("i", "host", 1)
    join("g", "guest", 2)
    join("k", "guest", 3)
    letter("k", {"op": "letter", "box": "not let in"})
    longest = "a" * meeting.MAX_LETTER_CHARS
    boxes: tuple[Any, ...] = (longest + "a", "😀" + longest[1:], None, 5, ["a"], {})
    for box in boxes:
        letter("g", {"op": "letter", "box": box})
    letter("h", {"up": "letter"})
    letter("g", {"op": "letter", "box": longest})
    leave("g")
    leave("nobody")
    join("l", "guest", meeting.MEETING_MS - 1)
    for number in range(meeting.MAX_LETTERS):
        letter("h", {"op": "letter", "box": f"letter {number}"})
    leave("l")
    join("m", "guest", meeting.MEETING_MS)
    return steps


def frames() -> list[dict[str, Any]]:
    """Which frames are letters. Both languages must accept the same ones."""

    longest = '{"a":"' + "x" * (wire.MAX_FRAME_CHARS - 8) + '"}'
    deepest = '{"a":' + "[" * (wire.MAX_DEPTH - 1) + "]" * (wire.MAX_DEPTH - 1) + "}"
    texts = [
        "{}", '{"a":1,"b":[true,false,null,{}],"c":"\\u00e9\\ud83d\\ude00"}', '{"":""}',
        '{"a":"\\ud800"}', '{"a":"\\udc00\\ud800"}', '{"\\ud800":1}', '{"__proto__":{"a":1}}',
        '{"constructor":1,"toString":2}', '{"a":9007199254740991,"b":-9007199254740991}',
        '{"a":"\\"\\\\/\\b\\f\\n\\r\\t\\u0000\\u001f\\u007f"}', '{"0":1,"1":2,"10":3,"2":4}',
        # Python sorts names by character, JavaScript by halves of a surrogate pair.
        '{"\\uffff":1,"\\ud83d\\ude00":2}', '{"\\ud83d\\ude00":2,"\\uffff":1}',
        '{"\\uffffa":1,"\\uffffb":2}', '{"\\uffffb":1,"\\uffffa":2}',
        '{"\\ud800":1,"\\ue000":2,"\\ud800\\udc00":3}', '{"A":1,"a":2,"b":3}',
        longest, longest + " ", '{"a":"x' + longest[6:], deepest, deepest.replace("[]", "[[]]"),
        '{"a":"[[[[[[[[[[[[[[[[[[[[[["}',
        "", " ", "null", "5", '"a"', "[]", "[{}]", "{", '{"a":1', '{"a":1}}', '{"a":1,}', "{a:1}",
        ' {"a":1}', '{"a":1} ', '{"a": 1}', '{ "a":1}', '{"a":1}\n', '{"b":1,"a":2}', '{"a":1,"a":1}',
        '{"a":1,"a":2}', '{"a":1.0}', '{"a":1.5}', '{"a":1e3}', '{"a":1E3}', '{"a":-0}', '{"a":01}',
        '{"a":+1}', '{"a":9007199254740992}', '{"a":-9007199254740992}', '{"a":9007199254740993}',
        '{"a":100000000000000000000}', '{"a":1e400}', '{"a":NaN}', '{"a":Infinity}',
        '{"a":-Infinity}', '{"a":"\\uD800"}', '{"a":"\\u00E9"}', '{"a":"\\u0041"}', '{"a":"\\/"}',
        '{"a":"\\x"}', '{"a":"\\u12"}', '{"a":"\t"}', '{"a":"\x7f"}', '{"a":"é"}', '{"é":1}',
        "\ufeff{}", '{"a":"\\u000a"}', '{"a":undefined}', "{'a':1}", '{"a":true,"b":True}',
        "[" * 100_000, '{"a":' + "[" * 990 + "]" * 990 + "}", '"' + '\\"' * 50_000,
    ]
    return [{"text": text, "reads": _reads(text)} for text in texts]


def _reads(text: str) -> bool:
    try:
        wire.unpack(text)
    except wire.Malformed:
        return False
    return True


LIMITS = {
    "wire": ("MAX_FRAME_CHARS", "MAX_DEPTH"),
    "envelope": ("MAX_SEALED_BYTES",),
    "roster": ("MAX_MACS", "HANDED_BYTES", "MOST_LOGS"),
    "relay": (
        "PROTOCOL", "FLOOR_MS", "ACTIVE_MS", "LEAD_MS", "HEAD_MS", "MAX_HOLD_MS",
        "MAX_WINDOW_MS", "MAX_TOKEN", "MAX_HEAD_CHARS", "MAX_USED", "PAGE_CHARS", "ABSENT_MS",
    ),
    "meeting": ("MEETING_MS", "MAX_LETTER_CHARS", "MAX_LETTERS"),
    "server": (
        "SHORTEST_KEY", "HELLO_MS", "HELLO_CHARS", "MOST_PARTS", "LETTERS_A_MINUTE",
        "CHARS_A_MINUTE", "UNREAD_CHARS",
    ),
}


def limits() -> dict[str, dict[str, int]]:
    modules = {
        "wire": wire, "envelope": envelope, "roster": roster, "relay": relay, "meeting": meeting,
        "server": server,
    }
    return {
        name: {limit: int(getattr(modules[name], limit)) for limit in names}
        for name, names in LIMITS.items()
    }


# -- the file ---------------------------------------------------------------


RUN = re.compile(r"(.{1,2}?)\1{99,}", re.DOTALL)


def squeeze(value: Any) -> Any:
    """Shorten texts that repeat themselves: ``{"~": ["before", ["ab", 1000], "after"]}``."""

    if isinstance(value, dict):
        return {key: squeeze(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [squeeze(item) for item in value]
    if not isinstance(value, str) or RUN.search(value) is None:
        return value
    parts: list[Any] = []
    done = 0
    for run in RUN.finditer(value):
        parts += [value[done : run.start()], [run[1], len(run[0]) // len(run[1])]]
        done = run.end()
    return {"~": [*parts, value[done:]]}


def stretch(value: Any) -> Any:
    """Undo what :func:`squeeze` did."""

    if isinstance(value, dict):
        if value.keys() == {"~"}:
            return "".join(p if isinstance(p, str) else p[0] * p[1] for p in value["~"])
        return {key: stretch(item) for key, item in value.items()}
    return [stretch(item) for item in value] if isinstance(value, list) else value


ABOUT = (
    "Generated by python -m cortex.scripts.generate_relay_vectors from cortex/link. Do not edit.",
    "door: what a host says at /, and how often one address may knock in a minute.",
    "wire: which frames are letters. meeting: steps of one first meeting. relay: stories.",
    "A story begins with a relay built from `stored`, unwatched. `gives` is the exact outcome,",
    "`records` a hash of all records after it, `letters` one of each page as it is sent.",
    "Between any two steps the relay may be thrown away and built again from its records.",
)


def text_of(stories: Iterable[Story]) -> str:
    """The whole contract, one step per line."""

    def rows(items: Iterable[Any]) -> str:
        return ",\n".join(wire.pack(squeeze(item)) for item in items)

    told = ",\n".join(
        f'{{"story":{wire.pack(squeeze(story.to_json()))},"steps":[\n{rows(story.steps)}\n]}}'
        for story in stories
    )
    door = {"sentence": server.SENTENCE, "visits_a_minute": server.VISITS_A_MINUTE}
    return (
        f'{{"about":[\n{rows(ABOUT)}\n],\n"limits":{wire.pack(limits())},\n"door":{wire.pack(door)},\n'
        f'"wire":[\n{rows(frames())}\n],\n"meeting":[\n{rows(meetings())}\n],\n'
        f'"relay":[\n{told}\n]}}\n'
    )


def scenes() -> Iterator[Story]:
    for scene in (
        at_the_door, how_bytes_are_written, who_belongs, the_last_one, the_floor,
        a_clock_that_is_set, where_the_person_left_off, shares_of_a_limit, the_logs, long_entries,
        spoiled_requests, spoiled_entries, spoiled_statements, spoiled_greetings,
    ):
        yield scene().story


def contract(*, new_lives: bool = False) -> str:
    def tell() -> Iterator[Story]:
        yield from scenes()
        for seed, steps in NONSENSE:
            yield nonsense(seed, steps).story
        yield from (life(*chosen) for chosen in LIVES) if new_lives else recorded_lives()

    return text_of(behind_glass(tell))


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only compare with the committed file")
    parser.add_argument("--new-lives", action="store_true", help="record what the Macs say now")
    parser.add_argument("--look-further", type=int, metavar="N", help="tell new stories instead")
    parser.add_argument("--first", type=int, default=1_000, help="the seed of the first of them")
    parser.add_argument("--to", type=Path, help="where to write them")
    args = parser.parse_args(argv)
    if args.look_further and args.to is None:
        parser.error("say where to write the new stories, with --to")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.look_further:
        seeds = range(args.first, args.first + args.look_further)
        stories = behind_glass(
            lambda: (
                story
                for seed in seeds
                for story in (life(seed, 2 + seed % 3, 150), nonsense(seed, 300).story)
            )
        )
        args.to.write_text(text_of(stories), encoding="ascii")
        return 0
    expected = contract(new_lives=args.new_lives)
    if args.check:
        if CONTRACT.read_text(encoding="ascii") == expected:
            print("the relay's contract is current")
            return 0
        print(
            f"{CONTRACT.relative_to(ROOT)} is not what the relay answers now; run "
            "python -m cortex.scripts.generate_relay_vectors and read the difference",
            file=sys.stderr,
        )
        return 1
    CONTRACT.parent.mkdir(parents=True, exist_ok=True)
    CONTRACT.write_text(expected, encoding="ascii")
    steps = expected.count('"records":')
    print(f"{CONTRACT.relative_to(ROOT)}: {steps} steps, {len(expected) // 1024} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
