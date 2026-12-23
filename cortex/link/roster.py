"""Who belongs to a link: a chain of signed statements.

The first Mac vouches for itself. Every later statement is signed by a Mac that
belongs, names the statement before it, and lets one Mac in or shuts one out.
The relay and the Macs follow the same chain by the same rules, so none of them
has to take another's word for it.

Shutting a Mac out does two more things. It hands a new shared key to each Mac
that stays, sealed for it alone. And it says where the log of the one that
leaves ends: what it wrote while it belonged still counts, and nothing that
appears in its name afterwards does, even if the relay plays along.

A statement holds exactly the fields of its kind. Anything else would travel in
every greeting from then on, and two programs could read it two ways.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from cortex.link.chain import MOST_LOGS, NO_ENTRY, Tip
from cortex.link.envelope import (
    HANDED_BYTES,
    Card,
    Identity,
    Keyring,
    canonical,
    decode,
    encode,
)
from cortex.link.wire import MAX_WHOLE, Refused, is_digest, is_id

Statement = dict[str, Any]

MAX_MACS = 8
"""At one time."""

_ADDS = frozenset({"n", "prev", "by", "adds", "sig"})
_REMOVES = frozenset({"n", "prev", "by", "removes", "last", "keys", "sig"})


@dataclass(frozen=True, slots=True)
class Roster:
    """A chain that was followed from its beginning."""

    statements: tuple[Statement, ...] = ()
    cards: Mapping[str, Card] = field(default_factory=dict)
    """The Macs that belong now."""
    known: Mapping[str, Card] = field(default_factory=dict)
    """These, and all that ever did."""
    ended: Mapping[str, Tip] = field(default_factory=dict)
    """Where the logs of those that left end."""

    @classmethod
    def read(cls, statements: Iterable[Statement]) -> Roster:
        roster = cls()
        for statement in statements:
            roster = roster.after(statement)
        return roster

    @property
    def epoch(self) -> int:
        """Which shared key is current. A new one begins whenever a Mac leaves."""

        return 1 + len(self.ended)

    def after(self, statement: Any) -> Roster:
        """The chain and one more statement.

        Raises ``ValueError`` if it is not a statement, or not signed by the Mac
        it names, and :class:`Refused` if it may not stand here.
        """

        _check_form(statement)
        place, by = len(self.statements) + 1, statement["by"]
        if statement["n"] != place or statement["prev"] != self._last():
            raise Refused("out of turn", n=place)
        adds = "adds" in statement
        # The first Mac is not in the chain yet. It vouches for itself.
        author = Card.from_json(statement["adds"]) if adds and place == 1 else self.cards.get(by)
        if author is None or author.mac != by:
            raise Refused("not linked")
        body = {name: value for name, value in statement.items() if name != "sig"}
        author.verify("roster", canonical(body), decode(statement["sig"]))
        return self._let_in(statement) if adds else self._shut_out(statement)

    def followed(
        self, statements: Iterable[Any], reader: Identity, keyring: Keyring
    ) -> tuple[Roster, Keyring]:
        """The chain with these statements, and every key they hand to ``reader``.

        So a Mac needs to store its keys only once, as it received them when it was
        let in. Whatever came later stands in the roster, sealed for it.
        """

        roster = self
        for statement in statements:
            roster = roster.after(statement)
            key = roster.new_key(reader)
            if key is not None:
                keyring = keyring.with_epoch(roster.epoch, key)
        return roster, keyring

    def _let_in(self, statement: Statement) -> Roster:
        card = Card.from_json(statement["adds"])
        if card.mac in self.known:
            raise Refused("taken")
        if len(self.cards) >= MAX_MACS or len(self.known) >= MOST_LOGS:
            raise Refused("full")
        return Roster(
            (*self.statements, statement),
            {**self.cards, card.mac: card},
            {**self.known, card.mac: card},
            self.ended,
        )

    def _shut_out(self, statement: Statement) -> Roster:
        gone = statement["removes"]
        if gone not in self.cards:
            raise Refused("not linked")
        staying = {mac: card for mac, card in self.cards.items() if mac != gone}
        # A Mac cannot shut itself out: it would know the key it leaves behind.
        if statement["by"] not in staying or statement["keys"].keys() != staying.keys():
            raise Refused("malformed")
        ended = {**self.ended, gone: Tip(*statement["last"])}
        return Roster((*self.statements, statement), staying, self.known, ended)

    # -- making statements -------------------------------------------------

    def letting_in(self, card: Card, author: Identity) -> Statement:
        """``author`` vouches that another Mac belongs here now."""

        return self._signed(author, {"adds": card.to_json()})

    def shutting_out(self, gone: str, last: Tip, key: bytes, author: Identity) -> Statement:
        """``author`` ends the log of ``gone`` at ``last`` and gives the others a new ``key``.

        What the Mac that leaves has already read cannot be taken back.
        """

        purpose = _purpose(self.epoch + 1)
        keys = {
            mac: encode(card.hand_over(key, purpose))
            for mac, card in self.cards.items()
            if mac != gone
        }
        said = {"removes": gone, "last": [last.seq, last.digest], "keys": keys}
        return self._signed(author, said)

    def new_key(self, reader: Identity) -> bytes | None:
        """The key that the latest statement hands to ``reader``, if it does."""

        handed = self.statements[-1].get("keys", {}) if self.statements else {}
        if reader.mac not in handed:
            return None
        return reader.open_from(decode(handed[reader.mac]), _purpose(self.epoch))

    def _signed(self, author: Identity, said: Mapping[str, Any]) -> Statement:
        body = {"n": len(self.statements) + 1, "prev": self._last(), "by": author.mac, **said}
        return {**body, "sig": encode(author.sign("roster", canonical(body)))}

    def _last(self) -> str:
        return fingerprint(self.statements[-1]) if self.statements else NO_ENTRY


def found(identity: Identity) -> Statement:
    """The first statement of a new link."""

    return Roster().letting_in(identity.card(), identity)


def fingerprint(statement: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical(dict(statement))).hexdigest()


def _purpose(epoch: int) -> str:
    return f"epoch/{epoch}"


# -- the form of a statement --------------------------------------------------


def _check_form(statement: Any) -> None:
    """Exactly the fields of one kind, each of its exact size."""

    said = statement.keys() if isinstance(statement, dict) else None
    if said == _ADDS:
        Card.from_json(statement["adds"])
    elif said == _REMOVES:
        last, keys = statement["last"], statement["keys"]
        _require(is_id(statement["removes"]))
        _require(isinstance(last, list) and len(last) == 2)
        _require(_is_place(last[0]) and is_digest(last[1]))
        _require(isinstance(keys, dict))
        _require(all(is_id(mac) and _is_bytes(key, HANDED_BYTES) for mac, key in keys.items()))
    else:
        raise ValueError("not a statement")
    _require(_is_place(statement["n"]) and is_digest(statement["prev"]))
    _require(is_id(statement["by"]) and _is_bytes(statement["sig"], 64))


def _require(good: bool) -> None:
    if not good:
        raise ValueError("not a statement")


def _is_place(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_WHOLE


def _is_bytes(value: object, size: int) -> bool:
    return len(decode(value)) == size


__all__ = ["MAX_MACS", "Roster", "Statement", "fingerprint", "found"]
