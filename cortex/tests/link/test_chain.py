"""What a careless or hostile carrier can and cannot do to a log."""

from __future__ import annotations

from dataclasses import replace

import pytest

from cortex.link.chain import PLACES_KEPT, Entry, Forked, OutOfTurn, Replica
from cortex.link.envelope import (
    Identity,
    Keyring,
    Rendezvous,
    SealBroken,
    canonical,
    new_code,
    new_key,
    seal,
    show_code,
    tidy_code,
    unseal,
)
from cortex.link.shared import Pause, Shared, Written
from cortex.link.stamps import ClockTooFarAhead, Stamp

NOW = 1_900_000_000_000
SPACE = "5" * 32


@pytest.fixture
def pair() -> tuple[Replica, Replica]:
    book, studio = Identity.create(), Identity.create()
    cards = {book.mac: book.card(), studio.mac: studio.card()}
    keys = Keyring.create()
    return Replica(SPACE, book, keys, cards), Replica(SPACE, studio, keys, cards)


def write(replica: Replica, change: Shared, wall: int = NOW) -> Entry:
    entry = replica.compose(change, wall)
    news = replica.read(entry, wall)
    assert news is not None
    replica.add(news)
    return entry


def pause(name: str) -> Shared:
    return Shared(pauses={name: Pause("pause", NOW)})


def test_an_entry_survives_the_journey(pair: tuple[Replica, Replica]) -> None:
    book, studio = pair
    entry = Entry.from_json(write(book, pause("p")).to_json())
    news = studio.read(entry, NOW)
    assert news is not None
    studio.add(news)
    assert studio.state == book.state
    assert studio.read(entry, NOW) is None


def test_nothing_readable_leaves_the_mac(pair: tuple[Replica, Replica]) -> None:
    book, _ = pair
    at = Stamp(NOW, 0, book.mac)
    secret = write(book, Shared(goal=Written("divorce lawyer", at)))
    short = write(book, Shared(lifted={"p": NOW}))
    assert b"divorce" not in canonical(secret.to_json())
    assert len(secret.sealed) == len(short.sealed), "size must not tell them apart"


def test_an_entry_left_out_is_noticed(pair: tuple[Replica, Replica]) -> None:
    book, studio = pair
    write(book, pause("one"))
    second = write(book, pause("two"))
    with pytest.raises(OutOfTurn):
        studio.read(second, NOW)


@pytest.mark.parametrize("field", ["sealed", "epoch", "at", "previous"])
def test_an_altered_entry_is_refused(pair: tuple[Replica, Replica], field: str) -> None:
    book, studio = pair
    entry = write(book, pause("one"))
    altered = {
        "sealed": replace(entry, sealed=entry.sealed[:-1] + bytes([entry.sealed[-1] ^ 1])),
        "epoch": replace(entry, epoch=2),
        "at": replace(entry, at=Stamp(NOW + 1, 0, book.mac)),
        "previous": replace(entry, previous="1" * 64),
    }[field]
    with pytest.raises((SealBroken, Forked)):
        studio.read(altered, NOW)


def test_one_mac_cannot_speak_for_another(pair: tuple[Replica, Replica]) -> None:
    book, studio = pair
    forged = replace(studio.compose(pause("x"), NOW), mac=book.mac, at=Stamp(NOW, 0, book.mac))
    contents = {"change": {}, "seen": {}}
    key = studio.keyring.for_mac(1, book.mac)
    forged = replace(forged, sealed=seal(key, contents, canonical(forged.header())))
    forged = forged.signed_by(studio.identity)
    with pytest.raises(SealBroken, match="not signed by"):
        studio.read(forged, NOW)


def test_two_entries_for_one_place_are_a_fork(pair: tuple[Replica, Replica]) -> None:
    book, studio = pair
    copy = Replica(SPACE, book.identity, book.keyring, book.cards)
    ours, theirs = write(book, pause("a")), write(copy, pause("b"))
    news = studio.read(ours, NOW)
    assert news is not None
    studio.add(news)
    with pytest.raises(Forked):
        studio.read(theirs, NOW)
    follow_up = write(copy, pause("c"))
    with pytest.raises(Forked):
        studio.read(follow_up, NOW)


def test_a_clock_far_ahead_is_refused_and_teaches_nothing(pair: tuple[Replica, Replica]) -> None:
    book, studio = pair
    entry = write(book, pause("p"), wall=NOW + 3_600_000)
    with pytest.raises(ClockTooFarAhead):
        studio.read(entry, NOW)
    assert studio.clock.last.wall_ms == 0 and not studio.state


def test_a_checkpoint_replaces_what_came_before(pair: tuple[Replica, Replica]) -> None:
    book, studio = pair
    write(book, pause("a"))
    write(book, Shared(lifted={"a": NOW}))
    checkpoint = book.checkpoint(NOW)
    assert checkpoint.covers == {book.mac: 2}
    news = studio.restart_from(Entry.from_json(checkpoint.to_json()), NOW)
    assert news.change == book.state


def take(replica: Replica, *entries: Entry) -> None:
    for entry in entries:
        news = replica.read(entry, NOW)
        assert news is not None
        replica.add(news)


@pytest.mark.parametrize("order", ["the log first", "the witness first", "after a while"])
def test_two_histories_are_found_out_whoever_is_further(order: str) -> None:
    """One Mac wrote two different things in place 2: before and after its restore."""

    book, studio, mini = (Identity.create() for _ in range(3))
    cards = {who.mac: who.card() for who in (book, studio, mini)}
    keys = Keyring.create()
    author, witness, reader = (Replica(SPACE, who, keys, cards) for who in (book, studio, mini))
    first = write(author, pause("a"))
    restored = Replica(SPACE, book, keys, cards)
    take(restored, first)
    here = [first, *(write(author, pause(f"here {n}")) for n in range(4))]
    there = [first, *(write(restored, pause(f"there {n}")) for n in range(4))]

    take(witness, *there[:2])
    says = write(witness, pause("w"))
    if order == "the witness first":
        take(reader, says)
        with pytest.raises(Forked) as split:
            take(reader, *here)
        assert (split.value.mac, split.value.seq) == (book.mac, 2)
        return
    if order == "after a while":
        # Kept places outlive the entries themselves.
        reader.places = {}
        take(reader, *here)
        reader = Replica(
            SPACE, mini, keys, cards, tips=reader.tips, places=reader.places, state=reader.state
        )
    else:
        take(reader, *here)
    with pytest.raises(Forked) as split:
        take(reader, says)
    assert (split.value.mac, split.value.seq) == (book.mac, 2)


def test_only_the_latest_places_are_remembered(pair: tuple[Replica, Replica]) -> None:
    book, _ = pair
    for number in range(PLACES_KEPT + 10):
        write(book, pause(str(number)))
    assert len(book.places[book.mac]) == PLACES_KEPT
    assert max(book.places[book.mac]) == PLACES_KEPT + 10


def test_a_relay_that_tells_two_stories_is_found_out(pair: tuple[Replica, Replica]) -> None:
    book, studio = pair
    other = Replica(SPACE, book.identity, book.keyring, book.cards)
    told_here, told_there = write(book, pause("a")), write(other, pause("b"))
    assert told_here.digest != told_there.digest
    news = studio.read(told_there, NOW)
    assert news is not None
    studio.add(news)
    # Whatever the studio writes next says what it was shown.
    with pytest.raises(Forked):
        book.read(write(studio, pause("c")), NOW)


def test_a_bomb_in_a_sealed_box_is_refused() -> None:
    import os
    import zlib

    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

    key, nonce = bytes(32), os.urandom(12)
    plain = zlib.compress(b"[" + b"0," * 9_000_000 + b"0]", 9)
    padded = len(plain).to_bytes(4, "big") + plain
    sealed = nonce + ChaCha20Poly1305(key).encrypt(nonce, padded, b"cortex-link/v1/")
    with pytest.raises(SealBroken, match="too large"):
        unseal(key, sealed, b"")


def test_a_new_epoch_shuts_out_who_left() -> None:
    keys = Keyring.create()
    later = keys.with_epoch(2, new_key())
    sealed = seal(later.for_mac(2, "m"), {"a": 1}, b"")
    assert unseal(later.for_mac(2, "m"), sealed, b"") == {"a": 1}
    with pytest.raises(SealBroken):
        keys.for_mac(2, "m")
    with pytest.raises(SealBroken):
        unseal(keys.for_mac(1, "m"), sealed, b"")
    assert later.label("purse") == keys.label("purse")


def test_a_code_can_be_typed_the_way_people_type() -> None:
    code = new_code()
    assert tidy_code(show_code(code).lower()) == code
    assert tidy_code("o1il-0000-0000-0000") == "01110000" + "0" * 8
    with pytest.raises(ValueError, match="16 letters"):
        tidy_code("too-short")
    assert Rendezvous.from_code(code) == Rendezvous.from_code(show_code(code))
