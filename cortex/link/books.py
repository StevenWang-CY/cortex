"""This Mac's books: its own log and a copy of everybody else's, in step with the relay.

:mod:`~cortex.link.chain` checks one entry. This keeps all of them, and decides
when a change becomes an entry. Until then it waits here, counted in this Mac's
own state but not yet part of any log. It becomes an entry when

*   this Mac is connected,
*   it has read its own log to the end, for it may have gone back to a backup
    and not remember what it wrote, and
*   its clock and the relay's agree, because most changes are full of dates.
    What the person asks for at once does not wait for that: a pause, a resume,
    a withdrawal. Whatever bears a date that has not come is put right first.

So two different entries never claim one place, and next year never appears in
the middle of this one. Apart from that:

*   **The relay lacks the end of this Mac's log.** It is sent again. If the
    relay has another log under this Mac's name, nothing more is written.
*   **Too much was tidied away to follow entry by entry.** This Mac starts over
    from a summary, and adds what the summary does not have from it.
*   **Another Mac has read more than the relay hands over.** This one asks again,
    and tells the person if the relay keeps something back.
*   **The person wants something forgotten.** It goes from this Mac's disk with
    the same write, and a summary is due at once, so that every Mac and the relay
    can drop the entries it was in.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Set
from functools import partial
from typing import Any

from cortex.link import shared_json
from cortex.link.chain import NO_ENTRY, Entry, Forked, News, OutOfTurn, Replica, Tip
from cortex.link.envelope import Identity, Keyring
from cortex.link.outcome import Changed, Outcome, Trouble
from cortex.link.roster import Roster
from cortex.link.shared import Shared
from cortex.link.stamps import MAX_APART_MS, Daytime, HybridClock, Instant, Stamp

SNAPSHOT_EVERY = 64
CHECKPOINT_EVERY = 400
FETCH_AGAIN_MS = 30_000
GREET_AGAIN_MS = 10 * 60_000
"""While the clocks disagree, ask the relay for the time this often. Perhaps it
was the relay's clock, and somebody has set it."""
STEP_IN_MS = 60_000
"""How long to wait for somebody whose turn it is to sum up."""
KEEP_SENT = 256
"""How many of its own entries a Mac keeps after the relay has them, in case
the relay loses its last few writes to a power cut."""
NEVER = 1 << 62
"""A date that does not come."""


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
        daytime: Daytime,
        fell_behind: Callable[[Instant, Outcome], None],
    ) -> None:
        entries = [Entry.from_json(kept[key]) for key in sorted(kept) if key.startswith("entry/")]
        self.replica = _remember(space, identity, keyring, roster, kept, entries)
        """What the logs add up to, and nothing else. This is what is summed up
        and kept: a change that waits may still have its dates put right."""
        self.confirmed = int(kept.get("confirmed", 0))
        """The last entry of its own that this Mac knows the relay to have."""
        self.checkpoint_every = CHECKPOINT_EVERY
        self.snapshot_every = SNAPSHOT_EVERY
        self._daytime = daytime
        self._fell_behind = fell_behind
        self._log = {(entry.mac, entry.seq): entry for entry in entries}
        self._since_snapshot = 0
        self._summary = max(
            (entry for entry in entries if entry.covers is not None),
            key=lambda entry: _size(entry.covers), default=None,
        )
        """The one that goes furthest."""
        self._covered = _size(self._summary.covers) if self._summary else 0
        self._to_forget: dict[str, int] = dict(kept.get("to forget") or {})
        """How far each log has to be summed up, so that the entries with what is
        forgotten can go."""
        self._gone_up_to = int(kept.get("gone up to") or 0)
        """Somebody wanted everything forgotten and it could not be told yet. What the
        logs knew then goes up to this date, and is gone from this disk already."""
        self._waiting = _what_waits(kept)
        self._unread: dict[tuple[str, int], list[str]] = {}
        """Parts of entries that only a newer Cortex can read, by the entry's place."""
        self._read_what_was_unreadable(kept.get("unread") or [])
        self.state: Shared
        """What this Mac goes by: the logs, and on top of them what still waits."""
        self._add_up()
        self._connected = False
        self._greeted_at = 0
        self._were_apart = False
        self._handed_in = 0
        """How far the relay has this Mac's own log, or was given it on this connection."""
        self._estranged = False
        """The relay's copy of this Mac's log is not the one it wrote."""
        self._catching_up_to = 0
        self._restarting: tuple[str, int] | None = None
        self._question = 0
        self._asked_after: dict[str, int] = {}
        """How far this Mac had read when it asked."""
        self._fetched_at = 0
        self._expected: dict[str, int] = {}
        """How far each log has to go in the answer, according to the other Macs."""
        self._short: dict[str, int] = {}
        """Logs that were too short in an answer although their author is here, and since when."""
        self._summary_due: int | None = None
        """Since when this Mac thinks that somebody should sum up."""
        self._told: set[tuple[str, str]] = set()

    @property
    def unsent(self) -> int:
        """How many of this Mac's own changes the relay does not have yet."""

        own = self.replica.tip(self.replica.mac).seq
        return max(0, own - self.confirmed) + len(self._waiting)

    def _add_up(self) -> None:
        self.state = self.replica.state
        for change in self._waiting.values():
            self.state = self.state.merge(change)

    # -- writing -----------------------------------------------------------

    def write(self, change: Shared, now: Instant, out: Outcome) -> None:
        """Make a change on this Mac, and tell the others as soon as possible."""

        if not change:
            return
        if self._may_write() and not self._waiting and not self._daytime.apart(now):
            self._append(change, self.replica.clock.stamp(now.wall_ms), out)
            self._add_up()
        else:
            if change.cleared:
                # What waits was written before this, whatever its dates say.
                self._heed(Shared(cleared={self.replica.mac: NEVER}), out)
                self._gone_up_to = max(self._gone_up_to, self.replica.state.latest_record() + 1)
                out.keep["gone up to"] = self._gone_up_to
            self._heed(change, out)
            self._wait(max(self._waiting, default=0) + 1, change, out)
            if change.forgets:
                self._add_up()
            else:
                self.state = self.state.merge(change)
            self.tell(now, out)
        if change.forgets:
            self._tidy_up(now, out)

    def _may_write(self) -> bool:
        return self._connected and not self._catching_up_to and not self._estranged

    def _append(self, change: Shared, at: Stamp, out: Outcome) -> None:
        try:
            entry = self.replica.compose(change, at)
        except ValueError:
            # Too much for one entry. This Mac was out of touch for very long.
            half, rest = change.halves()
            if not rest:
                raise
            self._append(half, at, out)
            self._append(rest, at, out)
            return
        self._add_own(entry, out)

    def _add_own(self, entry: Entry, out: Outcome) -> None:
        news = self.replica.read_kept(entry)
        self._take_in(entry, out)
        self.replica.add(news)
        self._mark_what_is_forgotten(news, out)
        self._keep_clock(out)
        self._hand_in(entry, out)

    def _hand_in(self, entry: Entry, out: Outcome) -> None:
        """Once on each connection. While that stands, nothing is lost on the way."""

        if entry.seq > self._handed_in:
            self._handed_in = entry.seq
            out.send.append({"op": "append", "entry": entry.to_json()})

    def _heed(self, notes: Shared, out: Outcome) -> None:
        """What is to be forgotten must not wait here to be told after all."""

        if not notes.forgets:
            return
        for number, change in list(self._waiting.items()):
            rest = change.heeding(notes)
            if rest != change:
                self._no_longer_waits(number, rest, out)

    def forget_what_waits(self, first: int, until: int, out: Outcome) -> None:
        """Of all that nobody else knows yet whatever began between these two moments."""

        self._heed(Shared(forgotten={(first, until): 0}), out)
        self._add_up()

    def _wait(self, number: int, change: Shared, out: Outcome) -> None:
        self._waiting[number] = change
        out.keep[_place(number)] = shared_json.to_json(change)

    def tell(self, now: Instant, out: Outcome) -> None:
        """Write down what waits, all in one entry, as far as it may be told now."""

        if not self._waiting or not self._may_write():
            return
        apart, clock, telling = self._daytime.apart(now), self.replica.clock, Shared()
        if not apart:
            self._put_dates_right(now, out)
        for number, change in list(self._waiting.items()):
            urgent, rest = change.urgent() if apart else (change, Shared())
            if apart and not urgent:
                continue
            self._no_longer_waits(number, rest, out)
            telling = telling.merge(urgent.postponed(max(0, -apart)))
        if telling.cleared:
            # The date of the wish may have been put right. What is gone here goes everywhere.
            telling = telling.merge(Shared(cleared={self.replica.mac: self._gone_up_to}))
            self._gone_up_to = 0
            out.keep["gone up to"] = None
        if telling:
            self._append(telling, clock.next_to_all() if apart else clock.stamp(now.wall_ms), out)
        if telling or not apart:
            self._add_up()

    def _no_longer_waits(self, number: int, rest: Shared, out: Outcome) -> None:
        del self._waiting[number]
        out.keep[_place(number)] = None
        if rest:
            self._wait(number, rest, out)

    def _put_dates_right(self, now: Instant, out: Outcome) -> None:
        """Correct what was written while this Mac's clock was ahead.

        Nobody else has seen it. What the person asked for begins now instead,
        and what merely happened at some time nobody can name is left out.
        """

        clock, latest = self.replica.clock, self._daytime.latest(now)
        limit = max(latest, clock.common.wall_ms) + MAX_APART_MS
        if all(change.latest_date() <= limit for change in self._waiting.values()):
            return
        right = [at for w in self._waiting.values() for at in w.stamps() if at.wall_ms <= limit]
        # What stands in this Mac's log is final, whether or not the relay has it yet.
        right += [
            entry.at
            for (mac, seq), entry in self._log.items()
            if mac == self.replica.mac and seq > self.confirmed
        ]
        clock.turn_back(max(right, default=clock.common))
        at = now.wall_ms
        for number, change in sorted(self._waiting.items()):
            if change.forgets:
                # That goes up to the latest moment. What the person wrote after it is to stay.
                at = latest
            stamp = partial(clock.stamp, at)
            self._waiting[number] = change.redated(at, latest, limit, stamp)
        clock.stamp(at)
        self._keep_clock(out)

    # -- in step with the relay --------------------------------------------

    def came_up(self, tips: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        """The relay says how far it has each log. Give what it lacks, ask for the rest."""

        self._connected, self._greeted_at = True, now.steady_ms
        self._were_apart = self._daytime.apart(now) != 0
        for mac, (seq, digest) in tips.items():
            if self.replica.differs(mac, seq, digest):
                self._say_once(Trouble("relay differs", mac, "history"), out)
            elif seq:
                self.replica.note(mac, Tip(seq, digest))
        for (mac, _), parts in self._unread.items():
            self._cannot_read(mac, parts, out)
        self._compare(tips.get(self.replica.mac, [0, NO_ENTRY]), now, out)
        self.tell(now, out)
        self._fetch(now, out)

    def went_down(self) -> None:
        self._connected = self._estranged = False
        self._restarting = None
        self._summary_due = None
        self._short.clear()
        self._told.clear()

    def should_greet_again(self, now: Instant) -> bool:
        """Whether the clocks agree is settled at the greeting. Has that changed?"""

        apart = self._daytime.apart(now) != 0
        waited = now.steady_ms - self._greeted_at
        return apart != self._were_apart or (apart and waited >= GREET_AGAIN_MS)

    def kept(self, seq: int, now: Instant, out: Outcome) -> None:
        """The relay has this Mac's log up to here, for everybody to read."""

        self.confirmed = max(self.confirmed, seq)
        out.keep["confirmed"] = self.confirmed
        entry = self._log.get((self.replica.mac, seq))
        if entry is not None:
            self.replica.clock.witness(entry.at)
        self._drop_what_is_forgotten(now, out)

    def _compare(self, theirs: Any, now: Instant, out: Outcome) -> None:
        """Compare the relay's copy of this Mac's log with the original."""

        seq, digest = theirs
        self._handed_in = seq
        mac, own = self.replica.mac, self.replica.tip(self.replica.mac)
        if seq > own.seq:
            # This Mac remembers less than it did. Read before writing anything.
            self._catching_up_to = seq
            self._fell_behind(now, out)
            return
        missing = [self._log.get((mac, n)) for n in range(seq + 1, own.seq + 1)]
        if None in missing or self.replica.differs(mac, seq, digest):
            self._estranged = True
            self._say_once(Trouble("relay differs", mac, "history"), out)
            return
        self.confirmed = seq
        out.keep["confirmed"] = seq
        for entry in missing:
            if entry is not None:
                self._hand_in(entry, out)
        # Its last answer may have been lost on the way.
        self._drop_what_is_forgotten(now, out)

    def _fetch(self, now: Instant, out: Outcome) -> None:
        self._question += 1
        self._asked_after = self.replica.have()
        self._fetched_at = now.steady_ms
        self._expected = self.replica.lacks()
        out.send.append({"op": "fetch", "after": self._asked_after, "n": self._question})

    # -- reading -----------------------------------------------------------

    def read(self, message: Mapping[str, Any], here: Set[str], now: Instant, out: Outcome) -> None:
        """Take in a page of entries. ``here`` are the Macs that are connected."""

        starting_over = self._restarting is not None
        for raw in message["entries"]:
            restarting = self._restarting is not None
            try:
                entry = Entry.from_json(raw)
                news = self._restart(entry) if restarting else self.replica.read(entry)
            except OutOfTurn:
                continue
            except Forked as error:
                self._say_once(Trouble("relay differs", error.mac, "history"), out)
                continue
            except ValueError as error:
                author = raw.get("mac") if isinstance(raw, dict) else None
                self._say_once(Trouble("broken entry", str(author), str(error)[:200]), out)
                continue
            if news is not None:
                self._add(news, now, out, starts_here=restarting)
        if starting_over and self._restarting is None:
            # The summary is in. What came after it is still to be read.
            self._fetch(now, out)
        elif message["more"]:
            # If this Mac has read no further since it asked, the next page would be the same.
            if self.replica.have() != self._asked_after:
                self._fetch(now, out)
        elif message["n"] == self._question and self._restarting is None:
            self._judge(here, now, out)
        own = self.replica.tip(self.replica.mac).seq
        if self._catching_up_to and own >= self._catching_up_to:
            self._catching_up_to = 0
            self._go_on(out)
            self.tell(now, out)
        self._add_up()

    def _go_on(self, out: Outcome) -> None:
        """Its own log is read back. What this Mac wrote after that is still at hand."""

        mac = self.replica.mac
        while True:
            tip = self.replica.tip(mac)
            entry = self._log.get((mac, tip.seq + 1))
            if entry is None or entry.previous != tip.digest:
                return
            self.replica.add(self.replica.read_kept(entry))
            self._hand_in(entry, out)

    def _judge(self, here: Set[str], now: Instant, out: Outcome) -> None:
        """The relay has handed over all it has. Did another Mac read more than that?

        Perhaps the relay lost it in a power cut. Its author hands it in again
        as soon as it connects. So what is still missing a while after that is
        being kept back.
        """

        self._short = {
            mac: self._short.get(mac, now.steady_ms)
            for mac, seq in self._expected.items()
            if mac in here and self.replica.tip(mac).seq < seq
        }
        for mac, since in self._short.items():
            if now.steady_ms - since >= FETCH_AGAIN_MS:
                self._say_once(Trouble("kept back", mac), out)

    def _cannot_read(self, mac: str, parts: Iterable[str], out: Outcome) -> None:
        """That Mac has a newer Cortex."""

        self._say_once(Trouble("needs update", mac, ", ".join(sorted(parts))), out)

    def _say_once(self, trouble: Trouble, out: Outcome) -> None:
        """Once per connection is enough for something only a person can put right."""

        if (trouble.what, trouble.mac) not in self._told:
            self._told.add((trouble.what, trouble.mac))
            out.news.append(trouble)

    def _add(self, news: News, now: Instant, out: Outcome, *, starts_here: bool) -> None:
        entry, counts = news.entry, news.entry.covers is None or starts_here
        self._take_in(entry, out)
        self.replica.add(news, starts_here=starts_here)
        self._mark_what_is_forgotten(news, out, starts_here=starts_here)
        self._heed(news.change, out)
        if entry.mac == self.replica.mac:
            # It came from the relay, so the relay has it. And if it waits here
            # as well, that is because this Mac went back to a backup.
            self.kept(entry.seq, now, out)
            self._told_already(news.change, out)
        else:
            self._drop_what_is_forgotten(now, out)
        if counts and news.newer:
            self._unread[entry.mac, entry.seq] = sorted(news.newer)
            self._keep_unread(out)
            self._cannot_read(entry.mac, news.newer, out)
        if entry.covers is not None:
            # The relay may drop what this one contains once all have it.
            out.send.append({"op": "read", "upto": self.replica.have()})
        if counts:
            out.news.append(Changed(entry.mac, news.change))
        self._keep_clock(out)
        if news.change.forgets or self._since_snapshot >= self.snapshot_every:
            self._tidy_up(now, out)

    def _told_already(self, change: Shared, out: Outcome) -> None:
        for number, waiting in list(self._waiting.items()):
            rest = waiting.without(change)
            if rest != waiting:
                self._no_longer_waits(number, rest, out)

    def _read_what_was_unreadable(self, places: Iterable[Any]) -> None:
        """Perhaps Cortex was updated since, and knows these parts now.

        Only these parts. The rest of such an entry was read when it came, and
        some of it may have been removed and forgotten since.
        """

        for mac, seq, parts in places:
            entry = self._log.get((mac, seq))
            if entry is None:
                continue
            news = self.replica.read_kept(entry, only=parts)
            self.replica.state = self.replica.state.merge(news.change)
            if news.newer:
                self._unread[mac, seq] = sorted(news.newer)

    def start_over(self, by: str, seq: int) -> None:
        """Too much was tidied away to follow entry by entry. A summary comes next."""

        self._restarting = (by, seq)

    def _restart(self, entry: Entry) -> News | None:
        if (entry.mac, entry.seq) != self._restarting:
            return None
        news, own = self.replica.restart_from(entry), self.replica.mac
        mine, theirs = self.replica.tip(own), news.seen.get(own, Tip())
        since = [self._log.get((own, seq)) for seq in range(theirs.seq + 1, mine.seq + 1)]
        self._restarting = None
        self._unread.clear()
        self.confirmed = max(self.confirmed, theirs.seq)
        self.replica.tips = dict(news.seen)
        self.replica.state = Shared()
        if None in since:
            # This Mac has summed some of its own up and dropped them, but the summary it
            # starts from does not have them. The relay does, one by one.
            self._catching_up_to = self.confirmed
        elif since:
            self.replica.tips[own] = mine
            for written in since:
                if written is not None and written.covers is None:
                    change = self.replica.read_kept(written).change
                    self.replica.state = self.replica.state.merge(change)
        self._since_snapshot = self.snapshot_every
        return news

    # -- keeping -----------------------------------------------------------

    def _take_in(self, entry: Entry, out: Outcome) -> None:
        self._log[entry.mac, entry.seq] = entry
        out.keep[_key(entry)] = entry.to_json()
        self._since_snapshot += 1
        if entry.covers is not None and (
            self._summary is None or _size(entry.covers) > _size(self._summary.covers)
        ):
            self._summary = entry
            self._covered = max(self._covered, _size(entry.covers))

    def _mark_what_is_forgotten(
        self, news: News, out: Outcome, *, starts_here: bool = False
    ) -> None:
        """Remember which entries may still hold something that is forgotten.

        All there are when somebody asks for it. And later on whatever comes from
        a Mac that had not heard of it yet, a summary of its own included. A Mac
        that starts over cannot tell what it has missed, so all its old ones go,
        and what it has told since if that is about something forgotten.
        """

        entry, own = news.entry, self.replica.mac
        if starts_here:
            for mac, seq in (entry.covers or {}).items():
                self._to_forget[mac] = max(seq, self._to_forget.get(mac, 0))
            for (mac, seq), told in self._log.items():
                if mac == own and self._is_about_something_forgotten(self.replica.read_kept(told)):
                    self._to_forget[own] = max(seq, self._to_forget.get(own, 0))
        elif news.change.forgets and entry.covers is None:
            self._to_forget = self.replica.have()
        elif self._is_about_something_forgotten(news):
            self._to_forget[entry.mac] = entry.seq
        else:
            return
        out.keep["to forget"] = dict(self._to_forget)

    def _is_about_something_forgotten(self, news: News) -> bool:
        return news.change.heeding(self.replica.state) != news.change

    def _drop_what_is_forgotten(self, now: Instant, out: Outcome) -> None:
        """Once the relay has a summary, the entries that may hold what is forgotten can go.

        Of its own, a Mac otherwise keeps the last few hundred, in case the relay
        should lose some.
        """

        summary, mine = self._summary, self.replica.mac
        if not self._to_forget or summary is None:
            return
        if summary.mac == mine and summary.seq > self.confirmed:
            return
        covers = summary.covers or {}
        own_up_to = covers.get(mine, 0)
        rest = {mac: seq for mac, seq in self._to_forget.items() if covers.get(mac, 0) < seq}
        if rest != self._to_forget or any(m == mine and n <= own_up_to for m, n in self._log):
            self._to_forget = rest
            out.keep["to forget"] = dict(rest) or None
            self._tidy_up(now, out, own_up_to=own_up_to)

    def _tidy_up(self, now: Instant, out: Outcome, *, own_up_to: int = 0) -> None:
        """Write down what the logs add up to, and drop the entries that takes in."""

        self._since_snapshot = 0
        self._prune(now)
        self._keep_snapshot(out)
        own_up_to = max(own_up_to, self.confirmed - KEEP_SENT)
        for (mac, seq), entry in list(self._log.items()):
            end = own_up_to if mac == self.replica.mac else self.replica.tip(mac).seq
            if seq <= end and (mac, seq) not in self._unread:
                del self._log[mac, seq]
                out.keep[_key(entry)] = None

    def _prune(self, now: Instant) -> None:
        """Throw away what is old, but only by two clocks, and with nothing outstanding.

        One wrong minute on this Mac could otherwise cost it all its past.
        """

        if self._daytime.known() and not self.replica.lacks():
            self.replica.state = self.replica.state.prune(self._daytime.earliest(now))

    def _keep_snapshot(self, out: Outcome) -> None:
        state = self.replica.state
        for change in self._waiting.values():
            # Nobody else knows yet, but from this disk it goes at once.
            state = state.heeding(Shared(forgotten=change.forgotten))
        if self._gone_up_to:
            state = state.heeding(Shared(cleared={self.replica.mac: self._gone_up_to}))
        self._keep_unread(out)
        out.keep["snapshot"] = {
            "tips": {mac: [tip.seq, tip.digest] for mac, tip in self.replica.tips.items()},
            "places": {
                mac: [[seq, digest] for seq, digest in known.items()]
                for mac, known in self.replica.places.items()
            },
            "state": shared_json.to_json(state),
        }

    def _keep_unread(self, out: Outcome) -> None:
        out.keep["unread"] = [[mac, n, parts] for (mac, n), parts in self._unread.items()] or None

    def _keep_clock(self, out: Outcome) -> None:
        clock = self.replica.clock
        out.keep["clock"] = [clock.last.to_json(), clock.common.to_json()]

    def look_after(self, *, turn: int | None, now: Instant, out: Outcome) -> None:
        """Ask again for what is missing, and now and then sum everything up.

        A summary lets the relay drop what it contains. One of the connected
        Macs writes it for all: the first in line, whose ``turn`` is 0. Perhaps
        it cannot, or does not know that one is needed. Then the next in line
        does it a minute later, and so on. Should two do it at once, there are
        two, which is wasteful but not wrong. A Mac that could not read all of
        it writes none, because the rest would go with the entries it replaces.
        """

        lacks = self.replica.lacks()
        if lacks and now.steady_ms - self._fetched_at >= FETCH_AGAIN_MS:
            self._fetch(now, out)
        total = sum(self.replica.have().values())
        if total - self._covered < self.checkpoint_every and not self._must_sum_up():
            self._summary_due = None
            return
        if self._summary_due is None:
            self._summary_due = now.steady_ms
        if turn is None or now.steady_ms - self._summary_due < turn * STEP_IN_MS:
            return
        if not self._may_write() or self._were_apart or self._waiting or lacks or self._unread:
            return
        self._prune(now)
        try:
            entry = self.replica.checkpoint(self.replica.clock.stamp(now.wall_ms))
        except ValueError:
            # More than fits into one entry. The logs simply stay long.
            self._covered = total
            return
        self._add_own(entry, out)
        self._tidy_up(now, out)
        self._add_up()

    def _must_sum_up(self) -> bool:
        """Whether there are entries with something forgotten in them, and no summary yet."""

        covers = (self._summary.covers if self._summary else None) or {}
        return any(covers.get(mac, 0) < seq for mac, seq in self._to_forget.items())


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
    last, common = (Stamp.from_json(at) for at in kept.get("clock") or [[0, 0, identity.mac]] * 2)
    replica = Replica(
        space, identity, keyring, roster.known, ended=roster.ended,
        state=shared_json.from_json(snapshot["state"]),
        tips={mac: Tip(int(seq), str(digest)) for mac, (seq, digest) in snapshot["tips"].items()},
        places={mac: dict(known) for mac, known in snapshot["places"].items()},
        clock=HybridClock(identity.mac, last=last, common=common),
    )
    for entry in entries:
        # A gap means that this Mac was reading its own log back. It goes on with that.
        if entry.seq == replica.tip(entry.mac).seq + 1:
            replica.add(replica.read_kept(entry))
    return replica


# -- while nobody can get at the keys -----------------------------------------
#
# Then there are no books, because an entry cannot be opened. But what the logs add up to stands
# there in plain words, and so does what still waits.


def known_without_keys(kept: Mapping[str, Any]) -> Shared:
    """What this Mac goes by, without the latest entries."""

    state = shared_json.from_json((kept.get("snapshot") or {}).get("state") or {})
    for change in _what_waits(kept).values():
        state = state.merge(change)
    return state


def forget_everything_without_keys(
    kept: Mapping[str, Any], mac: str, now: Instant
) -> dict[str, Any]:
    """What to write down so that all of it is forgotten here at once, and on the other Macs as soon
    as there are books again: the same as if this had been asked of them while they were out of touch."""

    up_to = _latest_there_can_be(kept) + 1
    until = max(now.wall_ms + 1, up_to)
    # What waits was written before this, whatever its dates say.
    out = _asked_for(
        Shared(cleared={mac: until}), kept, mac, until, of_what_waits=Shared(cleared={mac: NEVER})
    )
    return {**out, "gone up to": up_to}


def forget_without_keys(
    kept: Mapping[str, Any], mac: str, first: int, until: int, now: Instant
) -> tuple[int, dict[str, Any]]:
    """The same for whatever began between two moments, as :meth:`Node.forget
    <cortex.link.node.Node.forget>` does it. Returns the second one, too."""

    so_far = max(now.wall_ms, _latest_there_can_be(kept)) + 1
    end = min(until, so_far)
    wish = Shared(forgotten={(first, end): now.wall_ms} if first < end else {})
    gone = Shared(forgotten={(first, until): 0})
    return end, _asked_for(wish, kept, mac, end if end == so_far else 0, of_what_waits=gone)


def _asked_for(
    wish: Shared, kept: Mapping[str, Any], mac: str, until: int, *, of_what_waits: Shared
) -> dict[str, Any]:
    """Write a wish down as if it had been asked while nobody could be reached, and heed it here."""

    snapshot, waiting = kept.get("snapshot"), _what_waits(kept)
    last, common = (Stamp.from_json(at) for at in kept.get("clock") or [[0, 0, mac]] * 2)
    out: dict[str, Any] = {
        _place(number): shared_json.to_json(change.heeding(of_what_waits)) or None
        for number, change in waiting.items()
    }
    out[_place(max(waiting, default=0) + 1)] = shared_json.to_json(wish) or None
    # What the person writes from here on comes after it.
    out["clock"] = [max(last, Stamp(until, 0, mac)).to_json(), common.to_json()]
    if snapshot:
        rest = shared_json.from_json(snapshot["state"]).heeding(wish)
        out["snapshot"] = {**snapshot, "state": shared_json.to_json(rest)}
    return out


def _latest_there_can_be(kept: Mapping[str, Any]) -> int:
    """When the latest thing happened that is written down here. Nothing in an entry is later than
    the entry itself."""

    known = shared_json.from_json((kept.get("snapshot") or {}).get("state") or {})
    written = [int(kept[key]["at"][0]) for key in kept if key.startswith("entry/")]
    return max(known.latest_record(), *written, int(kept.get("gone up to") or 0) - 1, 0)


def _what_waits(kept: Mapping[str, Any]) -> dict[int, Shared]:
    """In the order in which it was written."""

    names = sorted(key for key in kept if key.startswith("waiting/"))
    return {int(name[8:]): shared_json.from_json(kept[name]) for name in names}


def _place(number: int) -> str:
    return f"waiting/{number:010d}"


def _key(entry: Entry) -> str:
    return f"entry/{entry.mac}/{entry.seq:010d}"


def _size(covers: Mapping[str, int] | None) -> int:
    """How many entries a summary makes unnecessary."""

    return sum(covers.values()) if covers else 0


__all__ = [
    "Books",
    "forget_everything_without_keys",
    "forget_without_keys",
    "known_without_keys",
]
