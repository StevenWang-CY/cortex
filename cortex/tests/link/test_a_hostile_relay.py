"""Whatever a relay says, a Mac neither breaks nor believes it.

A relay can keep Macs apart, grant what it should not, and forget. It cannot
make a Mac lose what it has, and nonsense from it is recognised as such.
"""

from __future__ import annotations

import copy
import json
import random
from typing import Any

from cortex.link.node import Node
from cortex.link.shared import Shared
from cortex.link.wire import Malformed
from cortex.tests.simulation.calm import Calm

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
    letters.append({"op": "refused", "to": "append", "why": "from the future"})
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
    node.books.online = node.membership.online = True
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
