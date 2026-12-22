"""This Mac's books: its own log and a copy of everybody else's, in step with the relay.

:mod:`~cortex.link.chain` checks one entry. This keeps all of them, and knows
what to do when this Mac and the relay do not have the same:

*   **The relay lacks the end of this Mac's log.** It is sent again.
*   **This Mac lacks the end of its own log**, because it was restored from a
    backup. It reads the missing part back before it writes anything.
*   **Both have an entry in the same place, and they differ.** This Mac wrote
    something after it was restored and before it knew. The relay's version
    stands, and what was written here is written again behind it.
*   **Too much was tidied away to follow entry by entry.** This Mac starts over
    from a summary, and adds what the summary does not have from it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from cortex.link import shared_json
from cortex.link.chain import NO_ENTRY, Entry, Forked, News, OutOfTurn, Replica, Tip
from cortex.link.envelope import Identity, Keyring
from cortex.link.outcome import Changed, Instant, Outcome, Trouble
from cortex.link.roster import Roster
from cortex.link.shared import Shared
from cortex.link.stamps import ClockTooFarAhead, Stamp

SNAPSHOT_EVERY = 64
CHECKPOINT_EVERY = 400
KEEP_SENT = 256
"""How many of its own entries a Mac keeps after the relay has them, in case
the relay loses its last few writes to a power cut."""


class Books:
    """Every log this Mac holds, folded into one state."""

    def __init__(
        self,
        space: str,
        identity: Identity,
        keyring: Keyring,
        roster: Roster,
        kept: Mapping[str, Any],
        *,
        fell_behind: Callable[[Instant, Outcome], None],
    ) -> None:
        entries = [Entry.from_json(kept[key]) for key in sorted(kept) if key.startswith("entry/")]
        self.replica = _remember(space, identity, keyring, roster, kept, entries)
        """What the logs add up to."""
        self.online = False
        self.confirmed = 0
        """The last entry of its own that this Mac knows the relay to have."""
        self.checkpoint_every = CHECKPOINT_EVERY
        self.snapshot_every = SNAPSHOT_EVERY
        self._fell_behind = fell_behind
        self._log = {(entry.mac, entry.seq): entry for entry in entries}
        self._since_snapshot = 0
        self._covered = max((_covers(entry) for entry in self._log.values()), default=0)
        self._waiting = [shared_json.from_json(raw) for raw in kept.get("waiting") or []]
        for change in self._waiting:
            self.replica.state = self.replica.state.merge(change)
        self._catching_up_to = 0
        self._read_again = False
        self._restarting: tuple[str, int] | None = None
        self._refused_entry = False

    @property
    def unsent(self) -> int:
        """How many of this Mac's own changes the relay does not have yet."""

        own = self.replica.tip(self.replica.mac).seq
        return own - self.confirmed + len(self._waiting)

    # -- writing -----------------------------------------------------------

    def write(self, change: Shared, now: Instant, out: Outcome) -> None:
        """Write a change into this Mac's log and pass it on."""

        if not change:
            return
        if self._catching_up_to:
            # Writing now would claim a place in the log that is already taken.
            self._waiting.append(change)
            self.replica.state = self.replica.state.merge(change)
            out.keep["waiting"] = [shared_json.to_json(change) for change in self._waiting]
            return
        self._append(self.replica.compose(change, now.wall_ms), out)

    def _append(self, entry: Entry, out: Outcome) -> None:
        news = self.replica.read_kept(entry)
        self._take_in(entry, out)
        self.replica.add(news)
        out.keep["clock"] = self.replica.clock.last.to_json()
        if self.online:
            out.send.append({"op": "append", "entry": entry.to_json()})

    def _write_waiting(self, now: Instant, out: Outcome) -> None:
        """Write down what was changed while this Mac was still catching up."""

        waiting, self._waiting = self._waiting, []
        if waiting:
            out.keep["waiting"] = None
        for change in waiting:
            self._append(self.replica.compose(change, now.wall_ms), out)

    # -- in step with the relay --------------------------------------------

    def came_up(self, tips: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        """The relay says how far it has each log. Give what it lacks, ask for the rest."""

        self.online = True
        for mac, (seq, digest) in tips.items():
            if mac != self.replica.mac and self.replica.differs(mac, seq, digest):
                out.news.append(Trouble("relay differs", mac, "history"))
        self._compare(tips.get(self.replica.mac, [0, NO_ENTRY]), now, out)
        if not self._catching_up_to:
            self._write_waiting(now, out)
        self._fetch(out)

    def went_down(self) -> None:
        self.online = False
        self._restarting = None
        self._refused_entry = self._read_again = False

    def kept(self, seq: int) -> None:
        """The relay has this Mac's log up to here."""

        self.confirmed = max(self.confirmed, seq)

    def refused(self, tip: Any, now: Instant, out: Outcome) -> None:
        """An entry did not follow what the relay has."""

        self._compare(tip, now, out)
        if self._catching_up_to:
            self._fetch(out)

    def _fetch(self, out: Outcome) -> None:
        out.send.append({"op": "fetch", "after": self.replica.have()})

    def _compare(self, theirs: Any, now: Instant, out: Outcome) -> None:
        """Compare the relay's copy of this Mac's log with the original."""

        seq, digest = theirs
        mac, own = self.replica.mac, self.replica.tip(self.replica.mac)
        self.confirmed = min(seq, own.seq)
        if seq > own.seq:
            self._catch_up(seq, now, out)
            return
        known = own.digest if seq == own.seq else self._digest_at(seq)
        if known is not None and known != digest:
            self._read_own_log_again(seq, now, out)
            return
        for missing in range(seq + 1, own.seq + 1):
            entry = self._log.get((mac, missing))
            if entry is not None:
                out.send.append({"op": "append", "entry": entry.to_json()})

    def _digest_at(self, seq: int) -> str | None:
        if seq == 0:
            return NO_ENTRY
        entry = self._log.get((self.replica.mac, seq))
        if entry is not None:
            return entry.digest
        following = self._log.get((self.replica.mac, seq + 1))
        return following.previous if following is not None else None

    def _catch_up(self, seq: int, now: Instant, out: Outcome) -> None:
        """This Mac remembers less than it did. Read before writing anything."""

        self._catching_up_to = seq
        self._fell_behind(now, out)

    def _read_own_log_again(self, seq: int, now: Instant, out: Outcome) -> None:
        """Give up this Mac's version of its log for the relay's.

        Nothing written here is lost: it is written again behind the relay's
        version, and since changes merge, writing one twice does no harm. This
        helps once. If the relay's version differs from what the others have
        seen as well, it is the relay that forgot something.
        """

        self._read_again = True
        mac, again = self.replica.mac, Shared()
        for entry in [entry for (author, _), entry in self._log.items() if author == mac]:
            again = again.merge(self.replica.read_kept(entry).change)
            del self._log[mac, entry.seq]
            out.keep[_key(mac, entry.seq)] = None
        if again:
            self._waiting.append(again)
            out.keep["waiting"] = [shared_json.to_json(change) for change in self._waiting]
        self.replica.tips[mac] = Tip()
        self.replica.places.pop(mac, None)
        self.confirmed = 0
        out.keep["snapshot"] = self._snapshot()
        self._catch_up(seq, now, out)

    # -- reading -----------------------------------------------------------

    def read(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        """Take in a page of entries."""

        starting_over = self._restarting is not None
        for raw in message["entries"]:
            try:
                entry = Entry.from_json(raw)
                news = (
                    self.replica.read(entry, now.wall_ms)
                    if self._restarting is None
                    else self._restart(entry, now)
                )
            except OutOfTurn:
                self._refused_entry = True
                continue
            except ClockTooFarAhead as error:
                out.news.append(Trouble("clock is wrong", raw["mac"], str(error.ahead_ms)))
                continue
            except Forked as error:
                if error.mac == self.replica.mac and not self._read_again:
                    self._read_own_log_again(max(error.seq, self._catching_up_to), now, out)
                    self._fetch(out)
                    return
                out.news.append(Trouble("relay differs", error.mac, "history"))
                continue
            except ValueError as error:
                author = raw.get("mac") if isinstance(raw, dict) else None
                out.news.append(Trouble("broken entry", str(author), str(error)[:200]))
                continue
            if news is not None:
                self._add(news, now, out)
        if message["more"] or (starting_over and self._restarting is None):
            # There is another page, or there is what came after the summary.
            self._fetch(out)
        own = self.replica.tip(self.replica.mac).seq
        if self._catching_up_to and own >= self._catching_up_to:
            self._catching_up_to = 0
            self._write_waiting(now, out)

    def _add(self, news: News, now: Instant, out: Outcome) -> None:
        entry, own = news.entry, self.replica.mac
        self._take_in(entry, out)
        self.replica.add(news)
        self._keep_progress(now, out)
        if news.newer:
            out.news.append(Trouble("needs update", own, ", ".join(sorted(news.newer))))
        if entry.covers is not None:
            # The relay may drop what this one contains once all have it.
            out.send.append({"op": "read", "upto": self.replica.have()})
        if entry.mac == own:
            # It came from the relay, so the relay has it.
            self.kept(entry.seq)
        else:
            out.news.append(Changed(entry.mac, news.change))

    def start_over(self, by: str, seq: int) -> None:
        """Too much was tidied away to follow entry by entry. A summary comes next."""

        self._restarting = (by, seq)

    def _restart(self, entry: Entry, now: Instant) -> News | None:
        if (entry.mac, entry.seq) != self._restarting:
            return None
        news, own = self.replica.restart_from(entry, now.wall_ms), self.replica.mac
        mine, theirs = self.replica.tip(own), news.seen.get(own, Tip())
        unread = [
            self.replica.read_kept(entry).change
            for (mac, seq), entry in sorted(self._log.items())
            if mac == own and seq > theirs.seq
        ]
        self._restarting = None
        self.kept(theirs.seq)
        self.replica.tips = {**news.seen, own: mine if mine.seq > theirs.seq else theirs}
        self.replica.state = Shared()
        for change in [*unread, *self._waiting]:
            self.replica.state = self.replica.state.merge(change)
        self._since_snapshot = self.snapshot_every
        return news

    # -- keeping -----------------------------------------------------------

    def _take_in(self, entry: Entry, out: Outcome) -> None:
        self._log[entry.mac, entry.seq] = entry
        out.keep[_key(entry.mac, entry.seq)] = entry.to_json()
        self._since_snapshot += 1
        self._covered = max(self._covered, _covers(entry))

    def _keep_progress(self, now: Instant, out: Outcome) -> None:
        """Write down how far the logs were read, and now and then the sum of it."""

        out.keep["clock"] = self.replica.clock.last.to_json()
        if self._since_snapshot < self.snapshot_every:
            return
        self._since_snapshot = 0
        self.replica.state = self.replica.state.prune(now.wall_ms)
        out.keep["snapshot"] = self._snapshot()
        for mac, seq in list(self._log):
            needed = mac == self.replica.mac and seq > self.confirmed - KEEP_SENT
            if not needed and seq <= self.replica.tip(mac).seq:
                del self._log[mac, seq]
                out.keep[_key(mac, seq)] = None

    def _snapshot(self) -> dict[str, Any]:
        return {
            "tips": {mac: [tip.seq, tip.digest] for mac, tip in self.replica.tips.items()},
            "places": {
                mac: [[seq, digest] for seq, digest in known.items()]
                for mac, known in self.replica.places.items()
            },
            "state": shared_json.to_json(self.replica.state),
        }

    def look_after(self, *, my_turn: bool, now: Instant, out: Outcome) -> None:
        """Ask again for what did not fit, and now and then sum everything up.

        A summary lets the relay drop what it contains. One of the connected
        Macs writes it for all. Should two think it is their turn, there are
        two, which is wasteful but not wrong.
        """

        if self._refused_entry:
            self._refused_entry = False
            self._fetch(out)
        total = sum(self.replica.have().values())
        if self._catching_up_to or not my_turn or total - self._covered < self.checkpoint_every:
            return
        self.replica.state = self.replica.state.prune(now.wall_ms)
        try:
            entry = self.replica.checkpoint(now.wall_ms)
        except ValueError:
            # More than fits into one entry. The logs simply stay long.
            self._covered = total
            return
        self._append(entry, out)
        self._since_snapshot = self.snapshot_every
        self._keep_progress(now, out)


def _remember(
    space: str,
    identity: Identity,
    keyring: Keyring,
    roster: Roster,
    kept: Mapping[str, Any],
    entries: Iterable[Entry],
) -> Replica:
    """Build the replica again from what was kept: a snapshot, and what followed it."""

    snapshot = kept.get("snapshot") or {"tips": {}, "places": {}, "state": {}}
    clock = kept.get("clock")
    replica = Replica(
        space, identity, keyring, roster.known, ended=roster.ended,
        state=shared_json.from_json(snapshot["state"]),
        tips={mac: Tip(int(seq), str(digest)) for mac, (seq, digest) in snapshot["tips"].items()},
        places={mac: dict(known) for mac, known in snapshot["places"].items()},
        last=None if clock is None else Stamp.from_json(clock),
    )
    for entry in entries:
        if entry.seq > replica.tip(entry.mac).seq:
            replica.add(replica.read_kept(entry))
    return replica


def _key(mac: str, seq: int) -> str:
    return f"entry/{mac}/{seq:010d}"


def _covers(entry: Entry) -> int:
    """How many entries this one makes unnecessary. Zero unless a summary."""

    return 0 if entry.covers is None else sum(entry.covers.values())


__all__ = ["Books"]
