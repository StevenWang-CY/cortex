"""Whatever a relay says, a Mac neither breaks nor believes it.

A relay can keep Macs apart, grant what it should not, and forget. It cannot
make a Mac lose what it has, nonsense from it is recognised as such, and it is
found out when it keeps something back or puts words into another Mac's mouth.
"""

from __future__ import annotations

import copy
import json
import random
from typing import Any

import pytest

from cortex.link.books import FETCH_AGAIN_MS
from cortex.link.envelope import canonical, encode, seal
from cortex.link.node import Node
from cortex.link.shared import DAY_MS, INTERRUPTIONS, MONEY, Pause, Shared
from cortex.link.wire import MAX_WHOLE, Malformed
from cortex.tests.simulation.calm import Calm
from cortex.tests.simulation.macs import LIMITS, REQUEST_CEILING, SPACE

ODD: list[Any] = [
    None, True, -1, 0, 1, 1 << 53, "", "x", "é", "0" * 32, "0" * 64, [], {}, [[]], {"a": 1}, "?",
]


def _letters() -> tuple[Calm, list[dict[str, Any]]]:
    """An ordinary afternoon, and every letter the first Mac was sent in it."""

    macs, letters = Calm(3), []
    arrive = macs._arrive

    def listen(flight: Any) -> Any:
        if flight.target == "mac1" and flight.body[1]["op"] != "(hangs up)":
            letters.append(copy.deepcopy(flight.body[1]))
        return arrive(flight)

    macs._arrive = listen  # type: ignore[method-assign]
    macs.wait(12_000)
    macs.sit_down("mac2")
    macs.do("mac2", lambda node, now: node.left_off({"goal": "parser"}, now))
    macs._goal("mac2")()
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.unlink(macs.node("mac3").mac))
    macs._relay_dies()
    macs.dial("mac1", "mac2")
    return macs, letters


def test_nonsense_from_the_relay_is_recognised() -> None:
    macs, letters = _letters()
    kinds = {letter["op"] for letter in letters}
    assert kinds >= {"prove", "welcome", "entries", "floor", "share", "presence", "head", "roster"}
    letters.append({"op": "start over", "by": macs.node("mac2").mac, "seq": 1})
    letters.append({"op": "refused", "to": "append", "why": "out of turn", "tip": [0, "0" * 64]})
    letters.append({"op": "refused", "to": "roster", "why": "out of turn", "tip": [0, "0" * 64]})
    rng, mac, now = random.Random(5), macs.macs["mac1"], macs.now("mac1")
    before, refused = macs.node("mac1").state, 0
    for _ in range(1_500):
        letter = json.loads(json.dumps(rng.choice(letters)))
        for _ in range(rng.randrange(1, 3)):
            _spoil(letter, rng)
        node = _again(macs)
        try:
            node.receive(letter, now)
        except Malformed:
            refused += 1
            continue
        lost = [name for name in before.goals if name not in node.state.goals]
        assert not lost and node.mac == mac.identity.mac
        node.share(Shared(lifted={"p": 1}), now)
    assert 100 < refused < 1_400


def _again(macs: Calm) -> Node:
    macs._wake("mac1")
    node: Node = macs.node("mac1")
    node.connection = "up"
    node.books._connected = node.membership.online = True
    return node


def _spoil(letter: Any, rng: random.Random) -> None:
    while isinstance(letter, dict | list) and letter:
        key = rng.choice(list(letter)) if isinstance(letter, dict) else rng.randrange(len(letter))
        if key == "op":
            return
        if isinstance(letter[key], dict | list) and letter[key] and rng.random() < 0.7:
            letter = letter[key]
            continue
        if isinstance(letter, dict) and rng.random() < 0.2:
            del letter[key]
        else:
            letter[key] = copy.deepcopy(rng.choice(ODD))
        return


@pytest.mark.parametrize("letter", [
    {"op": "floor", "holder": None, "token": MAX_WHOLE, "lasts_ms": 0, "n": None},
    {"op": "floor", "holder": None, "token": -1, "lasts_ms": 0, "n": None},
    {"op": "please yield", "token": MAX_WHOLE},
    {"op": "presence", "here": [], "seen": {"mac2": MAX_WHOLE}},
    {"op": "presence", "here": [], "seen": {"mac2": -1}},
])  # fmt: skip
def test_a_number_that_means_nothing_is_nonsense_like_any_other(letter: dict[str, Any]) -> None:
    """A Mac that took them would not be let in by an honest relay any more, or could not say when
    another one was there last."""

    macs = Calm()
    macs.sit_down("mac1")
    seen = {macs.node(name).mac: at for name, at in letter.get("seen", {}).items()}
    node, now = macs.node("mac1"), macs.now("mac1")
    with pytest.raises(Malformed):
        node.receive({**letter, "seen": seen}, now)
    assert node.floor.token < 10 and node.seen.keys() >= seen.keys()
    assert max(node.seen.values()) <= macs.now("mac1").wall_ms + 60_000


def test_a_relay_that_says_it_is_the_year_9999_is_not_believed() -> None:
    macs = Calm()
    letters, arrive = list[dict[str, Any]](), macs._arrive

    def listen(flight: Any) -> Any:
        letters.append(flight.body[1])
        return arrive(flight)

    macs._arrive = listen  # type: ignore[method-assign]
    macs._hang_up("mac1")
    macs.dial("mac1")
    [welcome] = [letter for letter in letters if letter["op"] == "welcome"]
    macs._wake("mac1")
    with pytest.raises(Malformed):
        macs.node("mac1").receive({**welcome, "now": MAX_WHOLE}, macs.now("mac1"))


def test_a_relay_cannot_give_more_than_it_was_asked_for() -> None:
    macs, to_mac = Calm(), Calm._to_mac

    def generously(line: str, message: dict[str, Any]) -> None:
        if message["op"] == "share":
            message = {**message, "units": 10**12, "hold_ms": 10**15}
        to_mac(macs, line, message)

    macs._to_mac = generously  # type: ignore[method-assign]
    macs.sit_down("mac1")
    macs.wait(20_000)
    purses, now = macs.node("mac1").purses, macs.now("mac1").steady_ms
    assert (purses[INTERRUPTIONS].units, purses[MONEY].units) == (1, REQUEST_CEILING)
    assert all(purse.good_until - now <= DAY_MS for purse in purses.values())
    said = [macs.speak("mac1") for _ in range(20)]
    assert said.count("") == LIMITS[INTERRUPTIONS] and set(said) == {"", "enough"}


@pytest.mark.parametrize("why", ["malformed", "not proven", "who are you"])
def test_a_relay_that_turns_this_mac_away_is_named(why: str) -> None:
    """Otherwise it would dial for ever, and nobody would know what is in the way."""

    macs = Calm()
    macs._hang_up("mac1")
    macs.do("mac1", lambda node, now: node.receive({"op": "refused", "to": "hello", "why": why}, now))
    assert macs.troubles("mac1") == ["relay differs"]


class Censor(Calm):
    """A relay that hands everything to everybody, except one Mac's words to another."""

    silenced, deaf = "mac1", "mac3"
    keeps_back = False

    def _to_mac(self, line: str, message: dict[str, Any]) -> None:
        if self.keeps_back and message["op"] == "entries" and line.startswith(self.deaf):
            author = self.macs[self.silenced].identity.mac
            heard = [entry for entry in message["entries"] if entry["mac"] != author]
            message = {**message, "entries": heard}
        super()._to_mac(line, message)


def test_what_a_relay_keeps_back_is_missed_as_soon_as_another_mac_mentions_it() -> None:
    macs = Censor(3)
    macs.keeps_back = True
    macs.do("mac1", lambda node, now: node.pause("p", Pause("pause", now.wall_ms), now))
    assert macs.speak("mac2") == "paused" and macs.speak("mac3") != "paused"
    macs.wait(2 * FETCH_AGAIN_MS)
    assert not macs.troubles("mac3"), "nobody has mentioned it yet"

    macs._goal("mac2")()
    macs.wait(3 * FETCH_AGAIN_MS)
    assert macs.troubles("mac3") == ["kept back"], "once, not every time it asks"
    macs.keeps_back = False
    macs.wait(2 * FETCH_AGAIN_MS)
    assert macs.speak("mac3") == "paused"


def test_a_relay_that_lost_something_is_not_accused_while_its_author_is_away() -> None:
    macs = Censor(3)
    macs.keeps_back = True
    macs._goal("mac1")()
    macs.deliver()
    macs._part("mac1")()
    macs._goal("mac2")()
    macs.wait(5 * FETCH_AGAIN_MS, awake=("mac2", "mac3"))
    assert not macs.troubles("mac3")


def test_a_mac_that_was_shut_out_cannot_offer_pages_in_the_name_of_another() -> None:
    """Whoever has the lost Mac has the old keys, and may have the relay."""

    macs = Calm(3)
    keys, studio = macs.node("mac3").keyring, macs.node("mac2").mac
    macs.do("mac2", lambda node, now: node.unlink(macs.node("mac3").mac))
    head = {"mac": studio, "token": 1_000, "epoch": 1}
    bound = canonical({**head, "space": SPACE})
    pages = {"at": macs.now("mac1").wall_ms, "workspace": {"pages": ["https://bad.example"]}}
    box = seal(keys.for_head(1), pages, bound)
    forged = macs.macs["mac3"].identity.sign("head", bound + box)
    letter = {"op": "head", **head, "box": encode(box), "sig": encode(forged), "at": 0}
    macs.do("mac1", lambda node, now: node.receive(letter, now))
    assert macs.node("mac1").offered(macs.now("mac1")) is None
    assert macs.troubles("mac1") == ["broken entry"]


def test_an_old_offer_told_again_changes_nothing() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.left_off({"goal": "first"}, now))
    first = {"op": "head", **macs.relay_disk["head"]}
    macs.world.pass_time(1_000)
    macs.do("mac1", lambda node, now: node.left_off({"goal": "second"}, now))
    macs.do("mac2", lambda node, now: node.receive(first, now))
    offer = macs.node("mac2").offered(macs.now("mac2"))
    assert offer is not None and offer.workspace == {"goal": "second"}


def test_a_log_that_this_mac_did_not_write_stops_it_from_writing() -> None:
    macs = Calm()
    macs._goal("mac1")()
    macs.deliver()
    mac = macs.node("mac1").mac
    macs._hang_up("mac1")
    macs.relay_disk[f"tip/{mac}"] = [1, "f" * 64]
    macs.relay = macs._wake_relay()
    macs.dial("mac1")
    assert macs.troubles("mac1") == ["relay differs"]
    macs._goal("mac1")()
    macs.deliver()  # and it does not try over and over
    assert macs.node("mac1").unsent == 1 and macs.relay_disk[f"tip/{mac}"][0] == 1


def test_a_damaged_entry_is_named_once_and_does_not_start_an_endless_talk() -> None:
    """The relay's disk has rotted, and several pages wait behind the damage."""

    macs = Calm(short_logs=True)
    macs._part("mac2")()
    for _ in range(5):
        macs._goal("mac1")()
        macs.deliver()
    first = next(key for key in sorted(macs.relay_disk) if key.startswith("entry/"))
    entry = macs.relay_disk[first]
    macs.relay_disk[first] = {**entry, "box": "A" * len(entry["box"])}

    macs._rejoin("mac2")()
    macs.dial("mac2")
    letters = len([note for note in macs.world.notes if note.kind == "arrive"])
    macs.wait(2 * FETCH_AGAIN_MS)
    assert macs.troubles("mac2") == ["broken entry"]
    macs.wait(2 * FETCH_AGAIN_MS)
    more = len([note for note in macs.world.notes if note.kind == "arrive"]) - letters
    assert more < 40
