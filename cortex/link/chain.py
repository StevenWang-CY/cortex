"""One append-only log per Mac, and this Mac's copy of all of them.

An entry is sealed, signed, numbered and tied to the one before it, so whoever
carries it can delay it but cannot change it, invent one, or leave one out of
the middle without being noticed. What can still be hidden is the newest end
of a log; every entry therefore also says, under the seal, how far its author
had read the others and what stood there. Each Mac remembers what stands at the
latest places of every log, whether it read that itself or another says so. A
relay that shows two Macs two different histories, or keeps something from one
of them, is found out by the first entry that crosses between them.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from typing import Any

from cortex.link import shared_json
from cortex.link.envelope import (
    Card,
    Identity,
    Keyring,
    SealBroken,
    canonical,
    decode,
    encode,
    seal,
    unseal,
)
from cortex.link.shared import Shared
from cortex.link.stamps import HybridClock, Stamp
from cortex.link.wire import is_digest, is_id

NO_ENTRY = "0" * 64
MOST_LOGS = 64
"""More Macs than anyone will ever have linked, counting those that left."""
PLACES_KEPT = 64
"""How many places of each log a Mac can compare. A Mac that is further behind
finds out by itself, because what it reads next does not follow what it has."""


class OutOfTurn(ValueError):
    """The entry does not follow the last one held. Ask for what is missing."""


class Forked(ValueError):
    """Two different entries claim the same place in one Mac's log.

    No Mac writes such entries: it reads its own log to the end before it adds
    to it. So the relay tells two different stories.
    """

    def __init__(self, mac: str, seq: int) -> None:
        super().__init__(f"two entries claim place {seq} in the log of {mac}")
        self.mac = mac
        self.seq = seq


@dataclass(frozen=True, slots=True)
class Tip:
    """The end of a log: how many entries, and the last one's fingerprint."""

    seq: int = 0
    digest: str = NO_ENTRY


@dataclass(frozen=True, slots=True)
class Entry:
    """One line in one Mac's log, exactly as it travels."""

    space: str
    mac: str
    seq: int
    previous: str
    at: Stamp
    epoch: int
    sealed: bytes
    signature: bytes = b""
    covers: Mapping[str, int] | None = None
    """Set on a checkpoint: everything up to here is contained in it."""

    def header(self) -> dict[str, Any]:
        head: dict[str, Any] = {
            "v": 1,
            "space": self.space,
            "mac": self.mac,
            "seq": self.seq,
            "prev": self.previous,
            "at": self.at.to_json(),
            "epoch": self.epoch,
        }
        if self.covers is not None:
            head["covers"] = dict(self.covers)
        return head

    def _signed_part(self) -> bytes:
        return canonical(self.header()) + b"\n" + self.sealed

    @property
    def digest(self) -> str:
        return hashlib.sha256(self._signed_part()).hexdigest()

    def signed_by(self, identity: Identity) -> Entry:
        return replace(self, signature=identity.sign("entry", self._signed_part()))

    def check_signature(self, card: Card) -> None:
        if card.mac != self.mac:
            raise SealBroken("the card belongs to another Mac")
        card.verify("entry", self._signed_part(), self.signature)

    def to_json(self) -> dict[str, Any]:
        return {**self.header(), "box": encode(self.sealed), "sig": encode(self.signature)}

    @classmethod
    def from_json(cls, value: Any) -> Entry:
        try:
            if _count(value["v"]) != 1:
                raise ValueError("unknown entry version")
            covers = value.get("covers")
            entry = cls(
                space=_id(value["space"]),
                mac=_id(value["mac"]),
                seq=_count(value["seq"]),
                previous=_digest(value["prev"]),
                at=Stamp.from_json(value["at"]),
                epoch=_count(value["epoch"]),
                sealed=decode(value["box"]),
                signature=decode(value["sig"]),
                covers=None
                if covers is None
                else {_id(mac): _count(seq) for mac, seq in covers.items()},
            )
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError("malformed entry") from error
        if (
            entry.seq < 1
            or entry.at.mac != entry.mac
            or len(entry.covers or ()) > MOST_LOGS
            or entry.to_json() != value
        ):
            # The last one: something in it is not covered by the signature.
            raise ValueError("malformed entry")
        return entry


@dataclass(frozen=True, slots=True)
class News:
    """What an accepted entry said."""

    entry: Entry
    change: Shared
    seen: Mapping[str, Tip]
    """How far its author had read every log, when it was written."""
    newer: frozenset[str] = frozenset()
    """Parts written by a newer Cortex, which this one cannot read yet."""


class Replica:
    """This Mac's copy of every log, folded into one shared state."""

    def __init__(
        self,
        space: str,
        identity: Identity,
        keyring: Keyring,
        cards: Mapping[str, Card],
        *,
        ended: Mapping[str, Tip] | None = None,
        state: Shared | None = None,
        tips: Mapping[str, Tip] | None = None,
        places: Mapping[str, Mapping[int, str]] | None = None,
        clock: HybridClock | None = None,
    ) -> None:
        self.space = space
        self.identity = identity
        self.keyring = keyring
        self.cards: Mapping[str, Card] = cards
        """All Macs that ever belonged. What those that left had written counts."""
        self.ended: Mapping[str, Tip] = ended or {}
        """Where the logs of those that left end."""
        self.state = state or Shared()
        self.tips = dict(tips or {})
        self.places = {mac: dict(known) for mac, known in (places or {}).items()}
        """What stands at the latest places of each log, read here or seen by others."""
        self.clock = clock or HybridClock(identity.mac)

    @property
    def mac(self) -> str:
        return self.identity.mac

    def tip(self, mac: str) -> Tip:
        return self.tips.get(mac, Tip())

    def have(self) -> dict[str, int]:
        return {mac: tip.seq for mac, tip in self.tips.items()}

    def differs(self, mac: str, seq: int, digest: str) -> bool:
        """Whether something else is known to stand at this place."""

        return self.places.get(mac, {}).get(seq, digest) != digest

    def note(self, mac: str, tip: Tip) -> None:
        """Remember what somebody says stands at the end of a log."""

        known = self.places.setdefault(mac, {})
        known[tip.seq] = tip.digest
        if len(known) > PLACES_KEPT:
            del known[min(known)]

    def lacks(self) -> dict[str, int]:
        """Logs that go on where this Mac's copy ends, and how far, by all accounts."""

        ends = {mac: max(known, default=0) for mac, known in self.places.items()}
        for mac, end in self.ended.items():
            ends[mac] = min(ends.get(mac, 0), end.seq)
        return {mac: seq for mac, seq in ends.items() if seq > self.tip(mac).seq}

    # -- writing -----------------------------------------------------------

    def compose(self, change: Shared, at: Stamp) -> Entry:
        """Prepare the next line of this Mac's own log, without adding it.

        ``at`` must be later than every stamp in ``change`` and in what this Mac
        has read, so that whoever reads the line learns from it.
        """

        return self._compose(change, at, covers=None)

    def checkpoint(self, at: Stamp) -> Entry:
        """A line that contains everything known, so older lines may go."""

        return self._compose(self.state, at, covers=self.have())

    def _compose(self, change: Shared, at: Stamp, covers: Mapping[str, int] | None) -> Entry:
        tip = self.tip(self.mac)
        entry = Entry(
            space=self.space,
            mac=self.mac,
            seq=tip.seq + 1,
            previous=tip.digest,
            at=at,
            epoch=self.keyring.epoch,
            sealed=b"",
            covers=covers,
        )
        seen = {mac: [tip.seq, tip.digest] for mac, tip in self.tips.items()}
        contents = {"change": shared_json.to_json(change), "seen": seen}
        key = self.keyring.for_mac(entry.epoch, self.mac)
        sealed = seal(key, contents, canonical(entry.header()))
        return replace(entry, sealed=sealed).signed_by(self.identity)

    # -- reading -----------------------------------------------------------

    def read(self, entry: Entry) -> News | None:
        """Check an entry completely. ``None`` means it is already held."""

        if entry.space != self.space:
            raise SealBroken("an entry from another link")
        tip = self.tip(entry.mac)
        if self.differs(entry.mac, entry.seq, entry.digest):
            raise Forked(entry.mac, entry.seq)
        if entry.seq <= tip.seq:
            return None
        if entry.previous != tip.digest and entry.seq == tip.seq + 1:
            raise Forked(entry.mac, tip.seq)
        self._check_author(entry)
        if entry.seq != tip.seq + 1:
            # Its author says how far the log goes. What lies between is missing.
            self.note(entry.mac, Tip(entry.seq, entry.digest))
            raise OutOfTurn(f"expected {tip.seq + 1} from {entry.mac}, got {entry.seq}")
        return self._open(entry)

    def restart_from(self, entry: Entry) -> News:
        """Read a checkpoint without holding what came before it."""

        if entry.space != self.space or entry.covers is None:
            raise SealBroken("not a checkpoint of this link")
        self._check_author(entry)
        return self._open(entry)

    def read_kept(self, entry: Entry, only: Collection[str] | None = None) -> News:
        """Read an entry this Mac wrote or already checked and stored.

        ``only`` names the parts that are still wanted.
        """

        return self._unseal(entry, only)

    def _check_author(self, entry: Entry) -> None:
        """Signed by a linked Mac, and written while it belonged."""

        card, end = self.cards.get(entry.mac), self.ended.get(entry.mac)
        if card is None:
            raise SealBroken("an entry from a Mac that was never linked")
        entry.check_signature(card)
        if end is not None and entry.seq >= end.seq and entry.digest != end.digest:
            raise SealBroken("an entry in the name of a Mac that had left")

    def _open(self, entry: Entry) -> News:
        news = self._unseal(entry)
        for mac, theirs in news.seen.items():
            if self.differs(mac, theirs.seq, theirs.digest):
                raise Forked(mac, theirs.seq)
        self.clock.witness(entry.at)
        return news

    def _unseal(self, entry: Entry, only: Collection[str] | None = None) -> News:
        key = self.keyring.for_mac(entry.epoch, entry.mac)
        contents = unseal(key, entry.sealed, canonical(entry.header()))
        change, seen = contents.get("change"), contents.get("seen")
        if not isinstance(change, dict) or not isinstance(seen, dict):
            raise SealBroken("malformed contents")
        if only is not None:
            change = {part: value for part, value in change.items() if part in only}
        return News(
            entry,
            shared_json.from_json(change),
            {_id(mac): Tip(_count(seq), _digest(digest)) for mac, (seq, digest) in seen.items()},
            frozenset(shared_json.unknown_parts(change)),
        )

    def add(self, news: News, *, starts_here: bool = False) -> None:
        """Take an entry in, once it is safely stored.

        A checkpoint says nothing new to a Mac that has read what it sums up. Its
        contents count only for one that ``starts_here``. To merge them would
        bring back what this Mac has since seen removed and forgotten.
        """

        self.tips[news.entry.mac] = Tip(news.entry.seq, news.entry.digest)
        for mac, seen in [*news.seen.items(), (news.entry.mac, self.tips[news.entry.mac])]:
            self.note(mac, seen)
        if news.entry.covers is None or starts_here:
            self.state = self.state.merge(news.change)


def _id(value: Any) -> str:
    if isinstance(value, str) and is_id(value):
        return value
    raise ValueError("malformed name")


def _digest(value: Any) -> str:
    if isinstance(value, str) and is_digest(value):
        return value
    raise ValueError("malformed fingerprint")


def _count(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1 << 53:
        return value
    raise ValueError("malformed number")
