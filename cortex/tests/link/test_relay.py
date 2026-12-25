"""A relay on the open internet: strangers, nonsense, and Macs that are not well.

Whatever arrives, the relay stays sound: a refused message changes nothing but
the time, and building the relay again from its records gives the same relay.
"""

from __future__ import annotations

import copy
import json
import random
from typing import Any

import pytest

from cortex.link import wire
from cortex.link.chain import NO_ENTRY, Entry, Tip
from cortex.link.envelope import (
    MAX_SEALED_BYTES,
    Identity,
    canonical,
    encode,
    new_key,
    seal,
)
from cortex.link.relay import FLOOR_MS, UNKNOWN, Relay, cut_page, greeting
from cortex.link.roster import Roster, fingerprint, found
from cortex.link.stamps import Stamp

SPACE = "5" * 32
PURSE = "c" * 32
START = 1_900_000_000_000
BOOK, STUDIO = Identity.create(), Identity.create()


def statement(by: Identity, number: int, previous: str, **content: Any) -> dict[str, Any]:
    body = {"n": number, "prev": previous, "by": by.mac, **content}
    return {**body, "sig": encode(by.sign("roster", canonical(body)))}


FOUNDED = found(BOOK)
JOINED = statement(BOOK, 2, fingerprint(FOUNDED), adds=STUDIO.card().to_json())
TWO = Roster.read([FOUNDED, JOINED])


class Host:
    """Keeps what the relay says to keep, and compares it with its memory."""

    def __init__(self, *roster: dict[str, Any]) -> None:
        self.disk: dict[str, Any] = {f"roster/{n:04d}": s for n, s in enumerate(roster, start=1)}
        self.nonces = iter(range(1, 1_000_000))
        self.relay = Relay(SPACE, copy.deepcopy(self.disk), nonce=self.nonce)
        self.now = START

    def nonce(self) -> str:
        return f"{next(self.nonces):032x}"

    def connect(self, line: str) -> dict[str, Any]:
        return self.relay.connect(line, "relay").send[0][1]

    def say(self, line: str, message: Any, *, after: int = 1) -> list[dict[str, Any]]:
        """Send a message; return what comes back on the same line."""

        self.now += after
        outcome = self.relay.receive(line, message, self.now)
        for key, value in outcome.keep.items():
            if value is None:
                self.disk.pop(key, None)
            else:
                self.disk[key] = copy.deepcopy(value)
            key.encode()
        for _, letter in outcome.send:
            wire.unpack(wire.pack(letter))
        self.closed = list(outcome.close)
        self.told = [(to, letter["op"]) for to, letter in outcome.send]
        self.compare()
        return [letter for to, letter in outcome.send if to == line]

    def compare(self) -> None:
        again = Relay(SPACE, copy.deepcopy(self.disk))
        for name in ("_passed", "_wall", "_roster", "_tips", "_base", "_covers", "_have", "_seen",
                     "_floor", "_head", "_shares", "_limits"):
            assert getattr(self.relay, name) == getattr(again, name), f"{name} differs"
        assert set(self.disk) <= set(self.relay._records()), "a record nobody would ever remove"

    def hello(self, line: str, who: Identity, **more: Any) -> list[dict[str, Any]]:
        asked = self.connect(line)
        proof = who.sign("hello", greeting(SPACE, asked["nonce"], asked["audience"]))
        letter = {"op": "hello", "mac": who.mac, "proof": encode(proof), "token": 0, **more}
        return self.say(line, {key: value for key, value in letter.items() if value is not ...})


@pytest.fixture
def host() -> Host:
    host = Host(FOUNDED, JOINED)
    assert host.hello("book", BOOK)[0]["op"] == "welcome"
    assert host.hello("studio", STUDIO)[0]["op"] == "welcome"
    return host


def share(host: Host, line: str, *, want: int, limit: int = 6, n: int = 1, **more: Any) -> dict[str, Any]:
    letter = {
        "op": "share", "purse": PURSE, "window_ms": 3_600_000, "hold_ms": 60_000, "want": want,
        "limit": limit, "since": [START, 0, BOOK.mac], "used": [], "n": n, **more,
    }
    return host.say(line, letter)[-1]


def entry(who: Identity, seq: int = 1, previous: str = NO_ENTRY, **more: Any) -> dict[str, Any]:
    made = Entry(SPACE, who.mac, seq, previous, Stamp(START, 0, who.mac), 1, b"x" * 64, **more)
    return made.signed_by(who).to_json()


# -- at the door ------------------------------------------------------------


@pytest.mark.parametrize("token", [..., "1", -1, 1 << 53])
def test_a_proof_without_a_sound_token_lets_nobody_in(host: Host, token: Any) -> None:
    assert host.hello("again", BOOK, token=token)[0]["why"] == "malformed"
    assert host.closed == ["again"]
    # The connection that was there before is still the one that counts.
    assert host.say("book", {"op": "floor", "idle_ms": 0, "n": 1})[0]["holder"] == BOOK.mac


def test_a_new_connection_replaces_the_old_one_of_the_same_mac(host: Host) -> None:
    assert host.hello("again", BOOK)[0]["op"] == "welcome"
    assert host.closed == ["book"]
    assert host.say("book", {"op": "floor", "idle_ms": 0, "n": 1}) == []


def test_founding_happens_once() -> None:
    host = Host()
    for line, expected in (("one", "welcome"), ("two", "welcome")):
        asked = host.connect(line)
        proof = BOOK.sign("hello", greeting(SPACE, asked["nonce"], asked["audience"]))
        letter = {"op": "found", "statement": FOUNDED, "proof": encode(proof), "token": 0}
        assert host.say(line, letter)[0]["op"] == expected
    asked = host.connect("stranger")
    proof = STUDIO.sign("hello", greeting(SPACE, asked["nonce"], asked["audience"]))
    letter = {"op": "found", "statement": found(STUDIO), "proof": encode(proof), "token": 0}
    assert host.say("stranger", letter)[0]["why"] == "taken"


def test_a_proof_works_once_and_here_only(host: Host) -> None:
    first = host.connect("spy")
    proof = encode(BOOK.sign("hello", greeting(SPACE, first["nonce"], "another relay")))
    letter = {"op": "hello", "mac": BOOK.mac, "proof": proof, "token": 0}
    assert host.say("spy", letter)[0]["why"] == "not proven"
    proof = encode(BOOK.sign("hello", greeting(SPACE, first["nonce"], "relay")))
    host.connect("spy")
    assert host.say("spy", {**letter, "proof": proof})[0]["why"] == "not proven"


def test_true_is_not_the_first_statement() -> None:
    host = Host()
    asked = host.connect("one")
    proof = BOOK.sign("hello", greeting(SPACE, asked["nonce"], asked["audience"]))
    odd = statement(BOOK, True, NO_ENTRY, adds=BOOK.card().to_json())
    letter = {"op": "found", "statement": odd, "proof": encode(proof), "token": 0}
    assert host.say("one", letter)[0]["why"] == "malformed"


# -- who belongs ------------------------------------------------------------


def shut_out(host: Host, last: Tip | None = None, by: Identity = BOOK) -> dict[str, Any]:
    gone = STUDIO if by is BOOK else BOOK
    said = host.relay._roster.shutting_out(gone.mac, last or Tip(), new_key(), by)
    host.say("book" if by is BOOK else "studio", {"op": "roster", "statement": said})
    return said


def test_a_statement_is_added_only_by_the_mac_that_signed_it(host: Host) -> None:
    said = TWO.letting_in(Identity.create().card(), BOOK)
    assert host.say("studio", {"op": "roster", "statement": said})[0]["why"] == "not yours"
    assert host.say("book", {"op": "roster", "statement": said})[0]["statement"] == said
    late = TWO.letting_in(Identity.create().card(), STUDIO)
    refused = host.say("studio", {"op": "roster", "statement": late})[0]
    assert (refused["why"], refused["n"]) == ("out of turn", 4)


def test_whoever_is_shut_out_hears_it_and_is_cut_off(host: Host) -> None:
    said = shut_out(host)
    assert host.closed == ["studio"] and ("studio", "roster") in host.told
    answer = host.hello("back", STUDIO)[0]
    assert answer["why"] == "not linked" and answer["roster"][-1] == said
    assert not [key for key in host.disk if key in (f"have/{STUDIO.mac}", f"seen/{STUDIO.mac}")]


def test_the_end_of_a_log_is_where_the_relay_has_it(host: Host) -> None:
    written = entry(STUDIO)
    host.say("studio", {"op": "append", "entry": written})
    end = Tip(1, Entry.from_json(written).digest)
    said = TWO.shutting_out(STUDIO.mac, Tip(), new_key(), BOOK)
    refused = host.say("book", {"op": "roster", "statement": said})[0]
    assert (refused["why"], refused["tip"]) == ("out of turn", [end.seq, end.digest])
    shut_out(host, end)
    assert host.relay._roster.ended == {STUDIO.mac: end}


def test_the_floor_of_who_was_shut_out_is_not_free_before_its_time(host: Host) -> None:
    """It may be out of touch, and still believe that it may speak."""

    host.say("studio", {"op": "floor", "idle_ms": 0, "n": 1})
    shut_out(host)
    assert host.disk["floor"]["holder"] == UNKNOWN
    asked = {"op": "floor", "idle_ms": 0, "n": 1}
    assert host.say("book", asked, after=FLOOR_MS - 5)[0]["holder"] == UNKNOWN
    assert host.say("book", {**asked, "n": 2}, after=10)[0]["holder"] == BOOK.mac


def test_the_shares_of_who_was_shut_out_count_until_they_end(host: Host) -> None:
    assert share(host, "studio", want=4)["units"] == 4
    shut_out(host)
    assert share(host, "book", want=6)["units"] == 2
    host.now += 60_000 + 3_600_000
    assert share(host, "book", want=6, n=2)["units"] == 6
    assert not [key for key in host.disk if key == f"share/{PURSE}/{STUDIO.mac}"]


def test_the_last_one_takes_everything_with_it(host: Host) -> None:
    for line in ("book", "studio"):
        assert share(host, line, want=1)["units"] == 1
        who = BOOK if line == "book" else STUDIO
        host.say(line, {"op": "append", "entry": entry(who)})
        host.say(line, {"op": "fetch", "after": {}, "n": 1})
        host.say(line, {"op": "floor", "idle_ms": 0, "n": 1})
    head = {"op": "head", "mac": BOOK.mac, "token": 1, "epoch": 1, "box": "aa", "sig": "bb"}
    host.say("book", head)
    assert host.say("book", {"op": "end"})[0]["why"] == "not alone"
    shut_out(host, Tip(1, Entry.from_json(entry(STUDIO)).digest))
    assert host.say("book", {"op": "end"})[0]["op"] == "ended"
    assert host.disk == {} and host.closed == ["book"]
    # Nothing is left that could stand in the way of a new beginning.
    asked = host.connect("anew")
    proof = STUDIO.sign("hello", greeting(SPACE, asked["nonce"], asked["audience"]))
    letter = {"op": "found", "statement": found(STUDIO), "proof": encode(proof), "token": 0}
    assert host.say("anew", letter)[0]["op"] == "welcome"


# -- the logs ---------------------------------------------------------------


def test_only_what_was_signed_is_passed_on(host: Host) -> None:
    honest = entry(BOOK)
    for altered in ({**honest, "extra": "z" * 100}, {**honest, "v": True}):
        assert host.say("book", {"op": "append", "entry": altered})[0]["why"] == "malformed"
    assert host.say("book", {"op": "append", "entry": honest})[0]["op"] == "kept"
    assert ("studio", "entries") in host.told


def test_a_mac_writes_its_own_log_in_order(host: Host) -> None:
    assert host.say("studio", {"op": "append", "entry": entry(BOOK)})[0]["why"] == "not yours"
    refused = host.say("book", {"op": "append", "entry": entry(BOOK, 2)})[0]
    assert (refused["why"], refused["tip"]) == ("out of turn", [0, NO_ENTRY])
    crowded = entry(BOOK, covers={f"{n:032x}": 0 for n in range(65)})
    assert host.say("book", {"op": "append", "entry": crowded})[0]["why"] == "malformed"


def test_the_relay_judges_no_date(host: Host) -> None:
    """Its own clock may be the wrong one. The Macs find out between themselves."""

    ahead = Entry(SPACE, BOOK.mac, 1, NO_ENTRY, Stamp(START + 86_400_000, 0, BOOK.mac), 1, b"x" * 64)
    letter = {"op": "append", "entry": ahead.signed_by(BOOK).to_json()}
    assert host.say("book", letter)[0]["op"] == "kept"


def test_the_largest_seal_there_is_fits(host: Host) -> None:
    box = seal(bytes(32), {"noise": random.Random(1).randbytes(300_000).hex()}, b"")
    assert len(box) == MAX_SEALED_BYTES
    made = Entry(SPACE, BOOK.mac, 1, NO_ENTRY, Stamp(START, 0, BOOK.mac), 1, box).signed_by(BOOK)
    assert host.say("book", {"op": "append", "entry": made.to_json()})[0]["op"] == "kept"
    more = Entry(SPACE, BOOK.mac, 2, made.digest, Stamp(START, 1, BOOK.mac), 1, box + b"x")
    letter = {"op": "append", "entry": more.signed_by(BOOK).to_json()}
    assert host.say("book", letter)[0]["why"] == "too large"


def test_every_question_is_answered(host: Host) -> None:
    asked = {"op": "fetch", "after": {}, "n": 7}
    assert host.say("book", {**asked, "n": None})[0]["why"] == "malformed"
    page = host.relay.receive("book", asked, host.now).pages[0]
    assert cut_page([], page.n) == '{"entries":[],"more":false,"n":7,"op":"entries"}'
    assert cut_page([]) is None
    assert json.loads(cut_page(['{"a":1}'], page.n) or "") == {
        "op": "entries", "entries": [{"a": 1}], "more": False, "n": 7,
    }


# -- the floor --------------------------------------------------------------


def test_the_highest_token_still_has_a_next_one(host: Host) -> None:
    host.hello("again", BOOK, token=1 << 52)
    granted = host.say("again", {"op": "floor", "idle_ms": 0, "n": 1}, after=FLOOR_MS + 1)[0]
    assert granted["holder"] == BOOK.mac and granted["token"] == (1 << 52) + 1


HOUR = 3_600_000


def new_start(host: Host, clock: int) -> None:
    """The relay's computer starts again, and its clock says something else."""

    host.relay = Relay(SPACE, copy.deepcopy(host.disk), nonce=host.nonce, unwatched=True)
    host.now = clock


def test_a_clock_that_was_wrong_once_locks_nobody_out() -> None:
    host = Host(FOUNDED, JOINED)
    host.now = START + 8 * HOUR
    host.hello("book", BOOK)
    asked = {"op": "floor", "idle_ms": 0, "n": 1}
    assert host.say("book", asked)[0]["holder"] == BOOK.mac
    new_start(host, START)
    assert host.hello("studio", STUDIO)[0]["now"] == START + 1
    assert host.say("studio", asked)[0]["holder"] == BOOK.mac
    assert host.say("studio", {**asked, "n": 2}, after=FLOOR_MS)[0]["holder"] == STUDIO.mac


@pytest.mark.parametrize("jump", [-8 * HOUR, 0, 8 * HOUR])
def test_a_new_start_never_ends_a_grant_early(host: Host, jump: int) -> None:
    host.say("book", {"op": "floor", "idle_ms": 0, "n": 1})
    assert share(host, "book", want=5)["units"] == 5
    new_start(host, host.now + jump)
    host.hello("studio", STUDIO)
    asked = {"op": "floor", "idle_ms": 0, "n": 1}
    assert host.say("studio", asked, after=FLOOR_MS - 10)[0]["holder"] == BOOK.mac
    assert share(host, "studio", want=6)["units"] == 1


def test_a_clock_that_is_set_back_does_not_stop_the_time(host: Host) -> None:
    host.say("book", {"op": "floor", "idle_ms": 0, "n": 1})
    host.now -= 8 * HOUR
    asked = {"op": "floor", "idle_ms": 0, "n": 1}
    assert host.say("studio", asked, after=0)[0]["holder"] == BOOK.mac
    assert host.say("studio", {**asked, "n": 2}, after=FLOOR_MS)[0]["holder"] == STUDIO.mac


# -- shares -----------------------------------------------------------------


def test_shares_never_add_up_to_more_than_the_whole(host: Host) -> None:
    assert share(host, "book", want=6)["units"] == 6
    assert share(host, "studio", want=6)["units"] == 0


@pytest.mark.parametrize("purse", ["p/q", "\ud800", "", "C" * 32, 5])
def test_a_purse_has_a_proper_name(host: Host, purse: Any) -> None:
    assert share(host, "book", want=1, purse=purse)["why"] == "malformed"


@pytest.mark.parametrize("used", [["ab"], [{"a": 1, "b": 2}], [[1]], [[1, 2, 3]], [[1, True]]])
def test_what_was_used_comes_in_pairs(host: Host, used: Any) -> None:
    assert share(host, "book", want=1, used=used)["why"] == "malformed"


def test_the_limit_written_last_counts(host: Host) -> None:
    assert share(host, "book", want=9, limit=1, since=[START, 1, BOOK.mac])["units"] == 1
    assert share(host, "studio", want=9, limit=9, since=[START, 0, STUDIO.mac])["units"] == 0
    assert share(host, "studio", want=9, limit=9, since=[START, 2, STUDIO.mac], n=2)["units"] == 8


def test_who_does_not_know_the_limit_goes_by_what_the_relay_knows(host: Host) -> None:
    unknown = [0, 0, "-"]
    assert share(host, "book", want=9, limit=4, since=unknown)["units"] == 4
    assert share(host, "book", want=9, limit=2, since=[START, 0, BOOK.mac], n=2)["units"] == 4
    assert share(host, "studio", want=9, limit=9, since=unknown)["units"] == 0


# -- nonsense ---------------------------------------------------------------

ODD: list[Any] = [
    None, True, -1, 0, 1, 1 << 53, 1.5, "", "x", "é", "\ud800", "0" * 32, "0" * 64, [], {}, [[]],
    {"__proto__": 1}, "a" * 200,
]


def test_nonsense_is_refused_and_leaves_nothing_behind(host: Host) -> None:
    rng = random.Random(7)
    good: list[dict[str, Any]] = [
        {"op": "append", "entry": entry(BOOK)},
        {"op": "fetch", "after": {BOOK.mac: 0}, "n": 1},
        {"op": "read", "upto": {BOOK.mac: 0}},
        {"op": "floor", "idle_ms": 0, "n": 1},
        {"op": "yield", "token": 0},
        {"op": "head", "mac": BOOK.mac, "token": 0, "epoch": 1, "box": "aa", "sig": "bb"},
        {
            "op": "share", "purse": PURSE, "window_ms": 1000, "hold_ms": 1000, "want": 1,
            "limit": 6, "since": [START, 0, BOOK.mac], "used": [[1, 5]], "n": 1,
        },
        {"op": "roster", "statement": TWO.letting_in(Identity.create().card(), BOOK)},
        {"op": "roster", "statement": TWO.shutting_out(STUDIO.mac, Tip(), new_key(), BOOK)},
        {"op": "end"},
        {"op": "hello", "mac": BOOK.mac, "proof": "aa", "token": 0},
        {"op": "nothing like it"},
    ]
    for turn in range(1_500):
        letter = json.loads(json.dumps(rng.choice(good)))
        for _ in range(rng.randrange(1, 3)):
            _spoil(letter, rng)
        host.say(rng.choice(["book", "studio"]), letter)
        if turn % 50 == 0:
            host.hello("book", BOOK)
            host.hello("studio", STUDIO)
    for whole in ODD:
        host.say("book", whole)


def _spoil(letter: Any, rng: random.Random) -> None:
    """Put something odd in some place, at any depth."""

    while isinstance(letter, dict | list) and letter:
        key = rng.choice(list(letter)) if isinstance(letter, dict) else rng.randrange(len(letter))
        if isinstance(letter[key], dict | list) and letter[key] and rng.random() < 0.6:
            letter = letter[key]
            continue
        if isinstance(letter, dict) and rng.random() < 0.2:
            del letter[key]
        else:
            letter[key] = copy.deepcopy(rng.choice(ODD))
        return
