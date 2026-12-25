"""The first meeting of two Macs, and the letters they write."""

from __future__ import annotations

import json
import time

import pytest

from cortex.link.chain import MOST_LOGS, Tip
from cortex.link.envelope import (
    HANDED_BYTES,
    Identity,
    Keyring,
    Rendezvous,
    SealBroken,
    decode,
    encode,
    new_code,
    new_key,
    unseal,
)
from cortex.link.meeting import (
    MAX_LETTER_CHARS,
    MAX_LETTERS,
    MEETING_MS,
    Admission,
    Declined,
    Guest,
    Host,
    Meeting,
)
from cortex.link.roster import MAX_MACS, Roster, found
from cortex.link.shared import MacInfo
from cortex.link.wire import Malformed, is_id, pack, unpack


def test_a_new_mac_is_let_in() -> None:
    code = new_code()
    book, studio = Identity.create(), Identity.create()
    host, guest = Host(code), Guest(code, studio, MacInfo("Studio", "Mac14,13", "0.7.0"))
    arrival = host.read(guest.introduce())
    assert (arrival.card, arrival.info.name) == (studio.card(), "Studio")

    alone, keys = Roster.read([found(book)]), Keyring.create()
    roster = [found(book), alone.letting_in(arrival.card, book)]
    letter = host.admit(Admission("5" * 32, "wss://relay", "", keys, roster))
    admission = guest.read(letter)
    assert admission.keyring == keys and admission.roster == roster


def test_saying_no_is_heard() -> None:
    code = new_code()
    guest = Guest(code, Identity.create(), MacInfo("Studio"))
    with pytest.raises(Declined):
        guest.read(Host(code).decline())


def test_nobody_without_the_code_can_read_or_answer() -> None:
    guest = Guest(new_code(), Identity.create(), MacInfo("Studio"))
    letter = guest.introduce()
    with pytest.raises(SealBroken):
        Host(new_code()).read(letter)
    with pytest.raises(SealBroken):
        guest.read(letter)  # its own words, sent back as if they were the answer


def test_a_roster_without_this_mac_is_refused() -> None:
    code, book = new_code(), Identity.create()
    guest, host = Guest(code, Identity.create(), MacInfo("Studio")), Host(code)
    host.read(guest.introduce())
    letter = host.admit(Admission("s", "r", "", Keyring.create(), [found(book)]))
    with pytest.raises(SealBroken, match="does not name"):
        guest.read(letter)


def test_the_code_alone_does_not_open_the_keys() -> None:
    """Somebody recorded the letters, and finds the code on a photograph a year later."""

    code, book, studio = new_code(), Identity.create(), Identity.create()
    guest, host = Guest(code, studio, MacInfo("Studio")), Host(code)
    arrival = host.read(guest.introduce())
    alone = Roster.read([found(book)])
    roster = [found(book), alone.letting_in(arrival.card, book)]
    letter = host.admit(Admission("s", "r", "", Keyring.create(), roster))
    later = Guest(code, Identity(studio.mac, *_others_keys()), MacInfo("Studio"))
    with pytest.raises(SealBroken):
        later.read(letter)
    place = Rendezvous.from_code(code)
    said = unseal(place.key, decode(letter["box"]), f"meeting/{place.mailbox}/host".encode())
    assert "keyring" not in said and len(decode(said["keys"]["1"])) == HANDED_BYTES


def _others_keys() -> tuple[bytes, bytes]:
    other = Identity.create()
    return other.signing, other.agreeing


def test_only_the_first_guest_is_heard() -> None:
    """The person says yes to a name on the screen. Nobody may slip in behind it."""

    code = new_code()
    host = Host(code)
    host.read(Guest(code, Identity.create(), MacInfo("Studio")).introduce())
    with pytest.raises(SealBroken, match="already"):
        host.read(Guest(code, Identity.create(), MacInfo("Studio")).introduce())
    with pytest.raises(ValueError, match="nobody"):
        Host(code).admit(Admission("s", "r", "", Keyring.create(), []))


def test_a_mac_can_be_let_in_at_the_end_of_the_longest_life_of_a_link() -> None:
    """Eight Macs, one after another replaced by a new one, until 64 have belonged."""

    first, key = Identity.create(), new_key()
    roster, there = Roster.read([found(first)]), []
    while len(roster.known) < MOST_LOGS:
        if len(roster.cards) == MAX_MACS:
            gone = there.pop(0)
            roster = roster.after(roster.shutting_out(gone.mac, Tip(5, "ab" * 32), key, first))
        there.append(Identity.create())
        roster = roster.after(roster.letting_in(there[-1].card(), first))

    code = new_code()
    host, guest = Host(code), Guest(code, there[-1], MacInfo("Studio"))
    host.read(guest.introduce())
    admission = Admission("5" * 32, "wss://relay", "k" * 64, Keyring.create(), list(roster.statements))
    letter = host.admit(admission)
    assert len(letter["box"]) <= MAX_LETTER_CHARS and unpack(pack(letter)) == letter
    assert guest.read(letter).roster == admission.roster


def test_a_meeting_place_is_small_and_short() -> None:
    meeting = Meeting(opened_at=0)
    assert meeting.join("g", "guest", 0) == "nobody there"
    assert meeting.join("h", "host", 0) is None
    assert meeting.join("g", "guest", 1) is None
    assert meeting.join("x", "guest", 2) == "taken"
    assert meeting.pass_on("h", {"box": "a"}) == ["g"]
    assert meeting.pass_on("x", {"box": "a"}) == []
    assert meeting.pass_on("g", {"box": 5}) == []
    for _ in range(MAX_LETTERS - 1):
        meeting.pass_on("g", {"box": "a"})
    assert meeting.pass_on("g", {"box": "a"}) == []
    meeting.leave("g")
    assert meeting.join("y", "guest", MEETING_MS) == "over"


@pytest.mark.parametrize(
    "text",
    [
        '{"b":1,"a":2}', '{"a": 1}', '{"a":1.0}', '{"a":1,"a":1}', '{"a":"\\ud800"}x', "[]",
        '{"a":"é"}', '{"a":NaN}', "", "{", '{"a":1e3}', "[" * 100_000,
        '{"a":1.5}', '{"a":9007199254740992}', '{"a":-0}', '{"a":' + "[" * 16 + "]" * 16 + "}",
        '{"a":' + "[" * 993 + "]" * 993 + "}",
    ],
)
def test_only_one_way_to_write_a_letter(text: str) -> None:
    with pytest.raises(Malformed):
        unpack(text)


@pytest.mark.parametrize("piece", ['\\"', '"', '"\\\n', "[", "[]", '{"a":'])
def test_no_letter_takes_long_to_refuse(piece: str) -> None:
    """Anyone can send one, before saying who they are."""

    text = '"' + piece * (900_000 // len(piece))
    started = time.perf_counter()
    with pytest.raises(Malformed):
        unpack(text)
    assert time.perf_counter() - started < 2


def test_letters_survive_the_journey() -> None:
    message = {"op": "x", "n": [1, None, True, "é \U0001f600 [[{{"], "deep": {"b": 1, "a": {}}}
    assert unpack(pack(message)) == message
    assert json.loads(pack(message)) == message
    assert is_id("0" * 32) and not is_id("0" * 31 + "O") and not is_id("0" * 32 + "\n")


@pytest.mark.parametrize("odd", ["AAAA=", "AAAA====", "AA==", "AB", "+/+/", "AA\n", "A", "é", None])
def test_there_is_one_way_to_write_bytes(odd: object) -> None:
    """Python 3.11 reads the first of these, Python 3.12 does not."""

    with pytest.raises(SealBroken):
        decode(odd)
    assert decode(encode(b"\xfb\xff")) == b"\xfb\xff" and decode("") == b""
