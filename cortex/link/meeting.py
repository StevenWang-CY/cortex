"""Where two Macs meet for the first time.

The Mac that invites shows a code. The other one types it. Both derive from it
the name of a meeting place at the relay and a key nobody else has, and pass
three sealed letters:

1.  The guest says who it is.
2.  The person sees the guest's name on the first Mac and agrees, or not.
3.  The first Mac hands over the keys and the signed roster, or says no.

The keys in the third letter are sealed once more, for the guest alone. So a code
that turns up later, on a photograph or in a clipboard, does not open a letter
that somebody has recorded.

:class:`Meeting` is the relay's side: it passes letters on and forgets them.
:class:`Host` and :class:`Guest` are the two Macs' sides. None of them does
any input or output.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from cortex.link.envelope import (
    Card,
    Identity,
    Keyring,
    Rendezvous,
    SealBroken,
    decode,
    encode,
    seal,
    unseal,
)
from cortex.link.roster import Roster
from cortex.link.shared import MacInfo
from cortex.link.wire import Refused

MEETING_MS = 10 * 60_000
"""A code works for ten minutes, and for one guest."""

MAX_LETTER_CHARS = 256 * 1024
"""The letter that lets a Mac in carries the whole roster. In the longest life of a
link, 64 Macs with eight at a time, that comes to 175,000 characters."""
MAX_LETTERS = 6


# -- the relay's side -------------------------------------------------------


@dataclass(slots=True)
class Meeting:
    """Two connections and nothing else. Only the host can open it."""

    opened_at: int
    lines: dict[str, Literal["host", "guest"]] = field(default_factory=dict)
    letters: int = 0

    def hindrance(self, role: Literal["host", "guest"], now: int) -> str | None:
        """Why nobody can come in as this now, if so."""

        if now - self.opened_at >= MEETING_MS:
            return "over"
        if role in self.lines.values():
            return "taken"
        if role == "guest" and "host" not in self.lines.values():
            return "nobody there"
        return None

    def join(self, line: str, role: Literal["host", "guest"], now: int) -> str | None:
        """Let a connection in, or say why not."""

        why = self.hindrance(role, now)
        if why is None:
            self.lines[line] = role
        return why

    def leave(self, line: str) -> None:
        self.lines.pop(line, None)

    def pass_on(self, line: str, letter: Any) -> list[str]:
        """Return who should get this letter. An empty list refuses it."""

        box = letter.get("box") if isinstance(letter, dict) else None
        if line not in self.lines or not isinstance(box, str) or len(box) > MAX_LETTER_CHARS:
            return []
        if self.letters >= MAX_LETTERS:
            return []
        self.letters += 1
        return [other for other in self.lines if other != line]


# -- the Macs' sides --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Arrival:
    """A Mac that knows the code and would like to belong."""

    card: Card
    info: MacInfo


@dataclass(frozen=True, slots=True)
class Admission:
    """All a new Mac needs to take part."""

    space: str
    relay: str
    door: str = field(repr=False)
    """The relay's own key, if it only lets in people it knows."""
    keyring: Keyring
    roster: list[dict[str, Any]]


class Declined(Exception):
    """The person said no on the other Mac."""


class Host:
    """The Mac that shows the code."""

    def __init__(self, code: str) -> None:
        self.place = Rendezvous.from_code(code)
        self._guest: Card | None = None

    def read(self, letter: Mapping[str, Any]) -> Arrival:
        """Hear who is there. Whoever comes first is the one the person decides about."""

        said = _open(self.place, "guest", letter)
        if self._guest is not None:
            raise SealBroken("somebody is there already")
        name, model, app = said["info"]
        arrival = Arrival(
            Card.from_json(said["card"]),
            MacInfo(_short(name), _short(model), _short(app)),
        )
        self._guest = arrival.card
        return arrival

    def admit(self, admission: Admission) -> dict[str, Any]:
        if self._guest is None:
            raise ValueError("nobody is there")
        return _write(
            self.place,
            "host",
            {
                "space": admission.space,
                "relay": admission.relay,
                "door": admission.door,
                "keys": admission.keyring.handed_to(self._guest),
                "roster": admission.roster,
            },
        )

    def decline(self) -> dict[str, Any]:
        return _write(self.place, "host", {"declined": True})


class Guest:
    """The Mac where the code is typed in."""

    def __init__(self, code: str, identity: Identity, info: MacInfo) -> None:
        self.place = Rendezvous.from_code(code)
        self.identity = identity
        self.info = info

    def introduce(self) -> dict[str, Any]:
        said = {
            "card": self.identity.card().to_json(),
            "info": [self.info.name, self.info.model, self.info.app],
        }
        return _write(self.place, "guest", said)

    def read(self, letter: Mapping[str, Any]) -> Admission:
        """Take the keys, after checking that the roster really names this Mac."""

        said = _open(self.place, "host", letter)
        if said.get("declined"):
            raise Declined
        roster = list(said["roster"])
        try:
            cards = Roster.read(roster).cards
        except Refused as error:
            raise SealBroken("the roster does not follow its own rules") from error
        if cards.get(self.identity.mac) != self.identity.card():
            raise SealBroken("the roster does not name this Mac")
        keyring = Keyring.opened_by(self.identity, said["keys"])
        return Admission(
            str(said["space"]), str(said["relay"]), str(said["door"]), keyring, roster
        )


def _write(place: Rendezvous, by: str, said: Mapping[str, Any]) -> dict[str, Any]:
    return {"op": "letter", "box": encode(seal(place.key, said, _bound(place, by)))}


def _open(place: Rendezvous, by: str, letter: Mapping[str, Any]) -> dict[str, Any]:
    return unseal(place.key, decode(letter.get("box")), _bound(place, by))


def _bound(place: Rendezvous, by: str) -> bytes:
    """Who wrote it is under the seal, so a letter cannot be sent back as an answer."""

    return f"meeting/{place.mailbox}/{by}".encode()


def _short(value: Any) -> str:
    if not isinstance(value, str):
        raise SealBroken("expected text")
    return " ".join(value.split())[:80]
