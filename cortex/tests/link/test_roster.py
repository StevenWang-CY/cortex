"""Who belongs: what a statement may say, and what follows from the chain."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.link.chain import MOST_LOGS, NO_ENTRY, Tip
from cortex.link.envelope import Identity, Keyring, SealBroken, canonical, encode, new_key
from cortex.link.roster import MAX_MACS, Roster, fingerprint, found
from cortex.link.wire import MAX_FRAME_CHARS, Refused, pack

BOOK, STUDIO, MINI = Identity.create(), Identity.create(), Identity.create()
ONE = Roster.read([found(BOOK)])
TWO = ONE.after(ONE.letting_in(STUDIO.card(), BOOK))
THREE = TWO.after(TWO.letting_in(MINI.card(), STUDIO))


def signed(body: dict[str, Any], by: Identity = BOOK) -> dict[str, Any]:
    body = {name: value for name, value in body.items() if name != "sig" and value is not ...}
    return {**body, "sig": encode(by.sign("roster", canonical(body)))}


def test_a_chain_says_who_belongs() -> None:
    assert ONE.cards == {BOOK.mac: BOOK.card()}
    assert set(THREE.cards) == {BOOK.mac, STUDIO.mac, MINI.mac} and THREE.epoch == 1
    assert Roster.read(THREE.statements) == THREE


def test_shutting_one_out_gives_the_others_a_new_key() -> None:
    key, end = new_key(), Tip(7, "a" * 64)
    said = THREE.shutting_out(STUDIO.mac, end, key, MINI)
    after = THREE.after(said)
    assert set(after.cards) == {BOOK.mac, MINI.mac}
    assert after.ended == {STUDIO.mac: end} and after.known.keys() == THREE.cards.keys()
    assert after.epoch == 2 and after.new_key(BOOK) == after.new_key(MINI) == key
    assert after.new_key(STUDIO) is None
    # What was sealed for one Mac opens for no other, and in no other place.
    stolen = {**said["keys"], STUDIO.mac: said["keys"][BOOK.mac]}
    with pytest.raises(SealBroken):
        Roster((*THREE.statements, {**said, "keys": stolen}), ended=after.ended).new_key(STUDIO)


@pytest.mark.parametrize(
    "change",
    [
        {"extra": "x"}, {"adds": ...}, {"adds": "x"}, {"adds": [0]}, {"adds": {}},
        {"adds": {**MINI.card().to_json(), "note": "x" * 100}},
        {"adds": {**MINI.card().to_json(), "mac": 5}},
        {"adds": {**MINI.card().to_json(), "mac": "G" * 32}},
        {"adds": {**MINI.card().to_json(), "signing": "AAAA"}},
        {"adds": {**MINI.card().to_json(), "agreeing": MINI.card().to_json()["agreeing"] + "="}},
        {"removes": None}, {"removes": STUDIO.mac}, {"n": True}, {"n": "3"}, {"prev": "x"},
        {"by": "x"}, {"by": None},
    ],
)
def test_a_statement_that_lets_one_in_says_nothing_else(change: dict[str, Any]) -> None:
    good = TWO.letting_in(MINI.card(), BOOK)
    assert MINI.mac in TWO.after(good).cards
    with pytest.raises(ValueError):
        TWO.after(signed({**good, **change}))


@pytest.mark.parametrize(
    "change",
    [
        {"extra": [[[[]]]]}, {"last": ...}, {"last": None}, {"last": [1]}, {"last": [True, NO_ENTRY]},
        {"last": [1, "x"]}, {"last": [-1, NO_ENTRY]}, {"last": [0, NO_ENTRY, 0]}, {"keys": ...},
        {"keys": []}, {"keys": {BOOK.mac: "AAAA"}}, {"keys": {"x": "A" * 123}}, {"removes": ["x"]},
        {"epoch": 2},
    ],
)
def test_a_statement_that_shuts_one_out_says_nothing_else(change: dict[str, Any]) -> None:
    good = TWO.shutting_out(STUDIO.mac, Tip(), new_key(), BOOK)
    assert STUDIO.mac not in TWO.after(good).cards
    with pytest.raises(ValueError):
        TWO.after(signed({**good, **change}))


def test_a_statement_has_one_place_and_one_author() -> None:
    said = TWO.letting_in(MINI.card(), BOOK)
    for chain in (ONE, THREE):
        with pytest.raises(Refused, match="out of turn"):
            chain.after(said)
    with pytest.raises(SealBroken):
        TWO.after({**said, "by": STUDIO.mac})
    with pytest.raises(SealBroken):
        TWO.after({**said, "adds": Identity.create().card().to_json()})
    stranger = Identity.create()
    with pytest.raises(Refused, match="not linked"):
        TWO.after(TWO.letting_in(MINI.card(), stranger))
    with pytest.raises(Refused, match="not linked"):
        Roster().after(Roster().letting_in(STUDIO.card(), BOOK))


def test_everyone_who_stays_gets_the_key_and_nobody_else() -> None:
    good = THREE.shutting_out(STUDIO.mac, Tip(), new_key(), BOOK)
    too_few = {mac: key for mac, key in good["keys"].items() if mac != MINI.mac}
    too_many = {**good["keys"], STUDIO.mac: good["keys"][BOOK.mac]}
    for keys in (too_few, too_many):
        with pytest.raises(Refused, match="malformed"):
            THREE.after(signed({**good, "keys": keys}))


def test_a_mac_finds_every_key_since_it_was_let_in_in_the_roster() -> None:
    """What it stored then never has to be written again."""

    received, second, third = Keyring.create(), new_key(), new_key()
    chain = THREE.after(THREE.shutting_out(STUDIO.mac, Tip(), second, BOOK))
    guest = Identity.create()
    chain = chain.after(chain.letting_in(guest.card(), MINI))
    chain = chain.after(chain.shutting_out(BOOK.mac, Tip(), third, MINI))
    after, keyring = Roster().followed(chain.statements, MINI, received)
    assert after == chain and keyring.epochs == {**received.epochs, 2: second, 3: third}
    # One that came later was given the first two when it was let in.
    given = Keyring({**received.epochs, 2: second})
    assert Roster().followed(chain.statements, guest, given)[1].epochs == keyring.epochs
    # One that has left finds nothing new.
    assert Roster().followed(chain.statements, STUDIO, received)[1] == received


def test_no_mac_shuts_itself_out() -> None:
    """It would know the key it leaves behind."""

    with pytest.raises(Refused, match="malformed"):
        TWO.after(TWO.shutting_out(BOOK.mac, Tip(), new_key(), BOOK))


def test_whoever_was_shut_out_does_not_come_back_under_the_same_name() -> None:
    without = TWO.after(TWO.shutting_out(STUDIO.mac, Tip(), new_key(), BOOK))
    with pytest.raises(Refused, match="taken"):
        without.after(without.letting_in(STUDIO.card(), BOOK))
    with pytest.raises(Refused, match="not linked"):
        without.after(without.letting_in(MINI.card(), STUDIO))


def test_a_link_has_room_for_so_many_and_still_fits_into_a_letter() -> None:
    roster = ONE
    for _ in range(MAX_MACS - 1):
        roster = roster.after(roster.letting_in(Identity.create().card(), BOOK))
    with pytest.raises(Refused, match="full"):
        roster.after(roster.letting_in(MINI.card(), BOOK))
    while len(roster.known) < MOST_LOGS:
        gone = next(mac for mac in roster.cards if mac != BOOK.mac)
        roster = roster.after(roster.shutting_out(gone, Tip(), new_key(), BOOK))
        roster = roster.after(roster.letting_in(Identity.create().card(), BOOK))
    gone = next(mac for mac in roster.cards if mac != BOOK.mac)
    roster = roster.after(roster.shutting_out(gone, Tip(), new_key(), BOOK))
    with pytest.raises(Refused, match="full"):
        roster.after(roster.letting_in(MINI.card(), BOOK))
    assert len(pack({"roster": list(roster.statements)})) < MAX_FRAME_CHARS // 4
    assert fingerprint(roster.statements[-1]) != NO_ENTRY
