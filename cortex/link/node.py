"""One Mac's end of the link, without any input or output.

A :class:`Node` is told what happened (a message came, time passed, the person
paused) and answers with an :class:`Outcome`: what to keep, what to send, and
what the rest of Cortex should know. Whoever drives it must keep first and send
second, and must throw the node away and build it again if keeping fails: the
node's memory is already ahead by then. Nothing here opens a socket or reads a
clock, so the simulator runs this very class through crashes, sleep and lost
connections.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, Literal

from cortex.link.books import Books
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
from cortex.link.floor import Floor, read_token
from cortex.link.membership import Membership
from cortex.link.outcome import (
    FloorMoved,
    Left,
    LeftOff,
    Outcome,
    Presence,
    Trouble,
)
from cortex.link.purse import NO_LIMIT, elapsed, two_purses
from cortex.link.relay import ACTIVE_MS, FLOOR_MS, HEAD_MS, LEAD_MS, PROTOCOL, greeting
from cortex.link.roster import Roster, Statement
from cortex.link.shared import (
    DAY_MS,
    HOUR_MS,
    INTERRUPTIONS,
    MONEY,
    Pause,
    Quiet,
    Shared,
    Written,
)
from cortex.link.stamps import LATEST_MS, MAX_APART_MS, Daytime, Instant, Stamp
from cortex.link.wire import Malformed

AT_HAND_MS = 60_000
"""A Mac touched this recently is worth asking the floor for. Out of touch with
the others it may speak only then: nobody types on two keyboards at once."""

READING_MS = 30 * 60_000
"""A Mac keeps the floor this long without a touch. The person may be reading.
Should they turn up at another Mac, that one asks and this one steps back."""

SHARE_AGAIN_MS = 60_000
FALLING_ASLEEP_MS = 60_000
"""After saying goodbye a Mac asks for nothing. If it then does not sleep after
all, and nobody says so, it takes part again after this long."""

Alone = Literal["quiet", "share"]
"""What a linked Mac does when it cannot reach the others: stay quiet, or use
the small share of the hourly limit it already holds. See :meth:`Node._lays_by`."""


@dataclass(frozen=True, slots=True)
class Verdict:
    """Whether Cortex may interrupt now, and in words why not."""

    may: bool
    why: Literal["", "silent", "paused", "elsewhere", "not here", "enough", "out of touch"] = ""


class Node:
    """One linked Mac."""

    def __init__(
        self,
        *,
        space: str,
        audience: str,
        identity: Identity,
        keyring: Keyring,
        kept: Mapping[str, Any],
        now: Instant,
        limits: Mapping[str, int | None],
        alone: Alone = "quiet",
        speaks: bool = True,
        request_ceiling: int = 250_000,
        boot: str = "",
    ) -> None:
        self.space = space
        self.audience = audience
        self.alone: Alone = alone
        self.speaks = speaks
        """Whether Cortex may interrupt on this Mac at all. One that never does
        still has the floor while the person is there, so that no other speaks."""
        self.daytime = Daytime()
        self._own_limits = dict(limits)
        roster, keyring = Roster().followed(kept["roster"], identity, keyring)
        self.books = Books(
            space, identity, keyring, roster, kept,
            daytime=self.daytime, fell_behind=self._count_all_as_used,
        )
        self.replica = self.books.replica
        self.membership = Membership(roster, self.replica, kept)
        self.floor = Floor(identity.mac)
        self.purses = two_purses(request_ceiling=request_ceiling)
        self._boot = boot
        """Which start of the computer this is. The clock that counts sleep began then."""
        self._clocks_were = now
        """Both clocks when the purses were last read or kept, to see that one was set."""
        self._kept_since_the_start = False
        """Whether what is on the disk goes by this start of the computer."""
        if "purses" in kept:
            record = kept["purses"]
            for name, purse in self.purses.items():
                purse.remember(record[name], elapsed(record, now, boot), now.steady_ms)
            if boot and record["boot"] == boot:
                self._clocks_were = Instant(int(record["wall"]), int(record["steady"]))
                self._kept_since_the_start = True
        purses = kept.get("purses", {"boot": boot})
        self._by_the_wall = purses["boot"] != boot or bool(purses.get("by the wall"))
        """Only the clock on the wall could say how long this Mac was off, and the
        relay has not confirmed yet that this clock is right."""
        self._asked_for: dict[str, tuple[int, int]] = {}
        self._asked_at: dict[str, int] = {}
        heard = kept.get("heard") or {"boot": "", "pauses": {}}
        self._heard_of: dict[str, tuple[int, int]] = {
            name: (int(first), int(over))
            for name, (first, over) in heard["pauses"].items()
            if boot and heard["boot"] == boot
        }
        """When this Mac first knew of each pause with an end, and when it ended by
        what the clocks showed then. Both in steady time: somebody may set a clock."""
        self._kept_heard = dict(self._heard_of)
        self.connection: Literal["down", "proving", "up"] = "down"
        self.here: frozenset[str] = frozenset()
        self.seen: dict[str, int] = {}
        self.head: LeftOff | None = None
        self.offers: Mapping[str, Any] | None = None
        """What the relay keeps of this Mac for the others to go on with. Its greeting says so, also
        to a new process. While there is no connection nobody knows."""
        self._offered_at = 0
        self._head_token = 0
        self._last_touch = now.steady_ms - AT_HAND_MS
        self._was_last = False
        """Nobody has been at another Mac since they were at this one."""
        self._dozing: int | None = None
        self._parting = False

    # -- reading -----------------------------------------------------------

    @property
    def mac(self) -> str:
        return self.replica.mac

    @property
    def state(self) -> Shared:
        return self.books.state

    @property
    def macs(self) -> set[str]:
        return set(self.membership.roster.cards)

    @property
    def roster(self) -> list[Statement]:
        """The chain, to be handed to a Mac that was just let in."""

        return list(self.membership.roster.statements)

    @property
    def keyring(self) -> Keyring:
        return self.replica.keyring

    @property
    def unlinking(self) -> set[str]:
        """Macs the person shut out here, but not yet for the others."""

        return set(self.membership.unlinking)

    @property
    def unsent(self) -> int:
        """How many of this Mac's own changes the relay does not have yet."""

        return self.books.unsent

    def stamp(self, now: Instant) -> Stamp:
        """The moment something is written, later than all that this Mac has seen."""

        return self.replica.clock.stamp(now.wall_ms)

    def limit(self, name: str) -> int | None:
        shared = self.state.limits.get(name)
        return self._own_limits.get(name) if shared is None else shared.value

    def pauses(self, now: Instant) -> dict[str, Pause]:
        """The pauses in force here.

        Each says when it ends by a clock on the wall, and not every clock is
        right. So it holds until both this Mac's and the relay's say that it is
        over, but never for longer than it was meant to last.
        """

        time = self.daytime.earliest(now)
        return {
            name: pause
            for name, pause in self.state.standing().items()
            if not self._has_lasted(name, pause, now)
            and (pause.covers(time) or now.steady_ms < self._heard_of[name][1])
        }

    def _has_lasted(self, name: str, pause: Pause, now: Instant) -> bool:
        """Whether a pause has been known here for as long as it was meant to last."""

        if pause.until is None:
            return False
        left = pause.until - self.daytime.earliest(now)
        heard, _ = self._heard_of.setdefault(name, (now.steady_ms, now.steady_ms + left))
        return now.steady_ms - heard >= pause.until - pause.since

    def _overdue(self, now: Instant) -> dict[str, int]:
        """Pauses that have lasted, although by the clocks they go on for long.

        They were made on a Mac whose clock was wrong. Every restart would begin
        them anew, so they are lifted, for all.
        """

        time = self.daytime.earliest(now) + MAX_APART_MS
        return {
            name: now.wall_ms
            for name, pause in self.state.standing().items()
            if pause.covers(time) and self._has_lasted(name, pause, now)
        }

    def quiet(self, now: Instant) -> Quiet | None:
        """What the pauses in force amount to, or ``None``. It is over at the hour that
        the clock on the wall of this Mac will show then, right or wrong."""

        held = self.pauses(now).items()
        return Quiet.of(self._by_this_wall(name, pause, now) for name, pause in held)

    def _is_paused(self, now: Instant) -> bool:
        """Then this Mac has no floor. While it is only to be quiet the person is at it as
        before. It says nothing, but keeps the floor, and tells what is open here."""

        quiet = self.quiet(now)
        return quiet is not None and quiet.is_a_pause

    def _by_this_wall(self, name: str, pause: Pause, now: Instant) -> Pause:
        """Whoever made it goes by another clock, or by this one before it was set."""

        left = self._left_of(name, pause, now)
        if left is None or pause.until is None:
            return pause
        minutes = round((now.wall_ms + left - pause.until) / 60_000)
        if abs(minutes) * 60_000 <= MAX_APART_MS:
            return pause
        return pause.beginning(pause.since + minutes * 60_000)

    def next_end(self, now: Instant) -> int | None:
        """In how many milliseconds the first of :meth:`pauses` is over, if one of them has an end."""

        ends = (self._left_of(name, pause, now) for name, pause in self.pauses(now).items())
        return min((left for left in ends if left is not None), default=None)

    def _left_of(self, name: str, pause: Pause, now: Instant) -> int | None:
        if pause.until is None:
            return None
        heard, over = self._heard_of[name]
        by_the_clocks = max(pause.until - self.daytime.earliest(now), over - now.steady_ms)
        by_its_length = heard + pause.until - pause.since - now.steady_ms
        return min(by_the_clocks, by_its_length)

    def _keep_what_was_heard(self, now: Instant, out: Outcome) -> None:
        """Another process on this Mac goes on counting from there, whatever the clock on
        the wall shows by then."""

        self.pauses(now)
        standing = self.state.standing()
        heard = {name: times for name, times in self._heard_of.items() if name in standing}
        if heard != self._kept_heard:
            self._kept_heard = heard
            pauses = {name: list(times) for name, times in heard.items()}
            out.keep["heard"] = {"boot": self._boot, "pauses": pauses} if pauses else None

    def offered(self, now: Instant) -> LeftOff | None:
        """Where the person left off elsewhere, while that is still today's news."""

        head = self.head
        if head is None or head.workspace is None or head.mac == self.mac:
            return None
        if self.state.after_what_is_forgotten(head.at_ms) != head.at_ms:
            return None
        return head if now.wall_ms - head.at_ms < HEAD_MS else None

    def may_speak(self, now: Instant) -> Verdict:
        """Whether this Mac may interrupt the person at this moment."""

        if not self.speaks:
            return Verdict(False, "silent")
        if self.quiet(now) is not None:
            return Verdict(False, "paused")
        if len(self.macs) > 1 and not self.floor.held(now.steady_ms):
            if self.connection == "up":
                return Verdict(False, "elsewhere")
            if self.alone == "quiet":
                return Verdict(False, "out of touch")
            if now.steady_ms - self._last_touch > AT_HAND_MS:
                return Verdict(False, "not here")
        if self.left(INTERRUPTIONS, now) < 1:
            return Verdict(False, "enough")
        return Verdict(True)

    def left(self, name: str, now: Instant) -> int:
        """How much of a limit this Mac may still use, as far as it can tell alone."""

        return self.purses[name].left(now.steady_ms, self._own(name))

    def _own(self, name: str) -> int | None:
        """How much of a limit is this Mac's alone. ``None``: only its share of it."""

        whole = self.limit(name)
        if whole is None:
            return NO_LIMIT
        return whole if len(self.macs) <= 1 else None

    # -- things the person or Cortex does ----------------------------------

    def speak(self, kind: str, now: Instant) -> tuple[Verdict, Outcome]:
        """Take one interruption from the share. Keep the outcome, then speak."""

        verdict = self.may_speak(now)
        out = Outcome()
        if verdict.may:
            self.purses[INTERRUPTIONS].spend(1, now.steady_ms, self._own(INTERRUPTIONS))
            self._keep_purses(now, out)
            self._look_after_shares(now, out)
            at = self.state.after_what_is_forgotten(now.wall_ms)
            out.then(self.share(Shared(marks={(self.mac, at): kind}), now))
        return verdict, out

    def reserve(self, micros: int, now: Instant) -> tuple[bool, Outcome]:
        """Set money aside before a paid request."""

        out = Outcome()
        granted = self.purses[MONEY].spend(max(1, micros), now.steady_ms, self._own(MONEY))
        if granted:
            self._keep_purses(now, out)
        return granted, out

    def settle(self, reserved: int, cost: int, now: Instant) -> Outcome:
        """Replace what was set aside with what it really cost."""

        out = Outcome()
        self.purses[MONEY].correct(max(1, reserved), cost, now.steady_ms)
        self._keep_purses(now, out)
        self._look_after_shares(now, out)
        if cost:
            hour = now.wall_ms // HOUR_MS
            so_far = self.state.spent.get((self.mac, hour), 0)
            out.then(self.share(Shared(spent={(self.mac, hour): so_far + cost}), now))
        return out

    def share(self, change: Shared, now: Instant) -> Outcome:
        """Write a change into this Mac's log and pass it on."""

        out = Outcome()
        self.books.write(change, now, out)
        return out

    def pause(
        self, name: str, pause: Pause, now: Instant, *, left: int | None = None
    ) -> Outcome:
        """Pause everywhere. Replaces whatever pause this Mac knows of.

        ``left`` is what is still to come of one that was made before this moment.
        One that is known already stays as it is, whoever has told of it, and also
        if somebody has lifted it since.
        """

        if name in self.state.pauses:
            return Outcome()
        lifted = dict.fromkeys(self.state.standing(), now.wall_ms)
        if pause.until is not None:
            # Made here, so no clock has a say in when it is over.
            length = pause.until - pause.since
            over = now.steady_ms + (length if left is None else left)
            self._heard_of[name] = over - length, over
        out = self.share(Shared(pauses={name: pause}, lifted=lifted), now)
        self._keep_what_was_heard(now, out)
        if self._is_paused(now):
            self._step_back(now, out)
        return out

    def resume(self, now: Instant) -> Outcome:
        """Lift the pauses this Mac knows of. One made elsewhere just now stands."""

        lifted = dict.fromkeys(self.state.standing(), now.wall_ms)
        self.floor.person_is_back()
        return self.share(Shared(lifted=lifted), now)

    def set_limits(self, limits: Mapping[str, int | None], now: Instant) -> Outcome:
        """Change limits for every Mac. Each one is written separately."""

        stamp = self.stamp(now)
        out = self.share(
            Shared(limits={name: Written(units, stamp) for name, units in limits.items()}), now
        )
        self._look_after_shares(now, out)
        return out

    def forget_everything(self, now: Instant) -> Outcome:
        """Erase the past on every Mac: sessions, days, goals, what was spent.

        Also what a Mac that is out of touch has not told the others yet. And
        whatever is known here, by the clock of another Mac a little later or by
        a clock of this Mac's that is behind.
        """

        until = self._so_far(now)
        # What the person writes from here on comes after it.
        self.replica.clock.stamp(until)
        out = self.share(Shared(cleared={self.mac: until}), now)
        self._take_back_offers(0, until, now, out)
        return out

    def forget(self, first: int, until: int, now: Instant) -> tuple[int, Outcome]:
        """Erase on every Mac whatever began between these two moments, one day for example. Of a
        day that goes on that is what has happened so far, and the second moment is this one.
        Returns which it is.

        Also what a Mac that is out of touch has not told the others yet. What waits here may bear
        a date that has not come, if the clock was wrong when it was written. It goes as well, and
        nobody else has to hear of that: a note about time to come would erase what happens then.
        """

        so_far, told, out = self._so_far(now), self.books.replica.state.latest_record() + 1, Outcome()
        end = min(until, so_far)
        self.books.forget_what_waits(first, until, out)
        if first < end:
            if end == so_far:
                # What the person writes from here on comes after it.
                self.replica.clock.stamp(end)
            # Up to what the others have told it is certain. The rest goes by a clock that may turn
            # out to be wrong, and then the end of it is put right.
            edges = [first, *([told] if first < told < end else ()), end]
            stretches = dict.fromkeys(pairwise(edges), self.daytime.there(now))
            out.then(self.share(Shared(forgotten=stretches), now))
            self._take_back_offers(first, end, now, out)
        return end, out

    def _so_far(self, now: Instant) -> int:
        """All that has happened until now bears a date before this one, whoever wrote it."""

        state = self.books.replica.state
        latest = max(self.daytime.latest(now), state.latest_record())
        return state.after_what_is_forgotten(latest) + 1

    def _take_back_offers(self, first: int, until: int, now: Instant, out: Outcome) -> None:
        """Where the person left off, here or elsewhere, if that was between these two moments."""

        if self.offers is not None and first <= self._offered_at < until:
            out.then(self.left_off(None, now))
        head = self.head
        if head is not None and head.workspace is not None and first <= head.at_ms < until:
            self._throw_away(head, out)

    def left_off(self, workspace: Mapping[str, Any] | None, now: Instant) -> Outcome:
        """Offer this Mac's workspace to the others, or take the offer back.

        Only the Mac with the floor may offer.
        """

        out = Outcome()
        if self.connection != "up" or len(self.macs) <= 1:
            return out
        keys = self.keyring
        head = {"mac": self.mac, "token": self.floor.token, "epoch": keys.epoch}
        if workspace is None:
            self.offers = None
            out.send.append({"op": "head", **head, "box": None, "sig": None})
        elif self.may_offer(now):
            self.offers = dict(workspace)
            self._offered_at = self.state.after_what_is_forgotten(now.wall_ms)
            bound = canonical({**head, "space": self.space})
            contents = {"at": self._offered_at, "workspace": dict(workspace)}
            box = seal(keys.for_head(keys.epoch), contents, bound)
            signature = self.replica.identity.sign("head", bound + box)
            out.send.append({"op": "head", **head, "box": encode(box), "sig": encode(signature)})
        return out

    def may_offer(self, now: Instant) -> bool:
        """Whether :meth:`left_off` would reach anybody at this moment."""

        connected = self.connection == "up" and len(self.macs) > 1
        return connected and self.floor.held(now.steady_ms) and not self.daytime.apart(now)

    # -- coming and going --------------------------------------------------

    def _look_at_the_wall(self, now: Instant, out: Outcome, ahead: bool = False) -> None:
        """Write down what the clock says as soon as somebody has set it.

        Switched off, this Mac will have nothing else to go by. If its clock was
        ahead when it started, it was off for less time than it thought, and what
        it had used still counts. That shows when the clock is set back, or when the
        relay says so.
        """

        moved = _set_by(self._clocks_were, now)
        if self._by_the_wall and (ahead or moved < 0):
            self._count_all_as_used(now, out)
        elif moved or not self._kept_since_the_start:
            self._keep_purses(now, out)

    def going_to_sleep(self, now: Instant) -> Outcome:
        """The lid is closing. Give back the floor and the shares at once.

        From here on nothing is asked for, although it may take macOS half a
        minute to really fall asleep.
        """

        out = Outcome()
        self._step_back(now, out)
        self._dozing = now.steady_ms
        for name in self.purses:
            self._ask_for_share(name, now, out)
        return out

    def woke(self) -> None:
        """The Mac is awake, or never slept after all."""

        self._dozing = None

    def disconnected(self) -> None:
        self.connection = "down"
        self.here = frozenset()
        self.offers = None
        self.floor.lost_touch()
        self.books.went_down()
        self.membership.went_down()
        self._asked_for.clear()
        self._asked_at.clear()

    def touched(self, now: Instant, idle_ms: int = 0) -> None:
        """The person used this Mac, ``idle_ms`` ago."""

        since = now.steady_ms - max(0, idle_ms)
        if since - self._last_touch > LEAD_MS:
            self.floor.person_is_back()
        self._last_touch = max(self._last_touch, since)

    def tick(self, now: Instant) -> Outcome:
        """Look after the floor, the shares and the log. Call every few seconds."""

        out = Outcome()
        if self.floor.ran_out(now.steady_ms):
            # Whatever this Mac still shows has to go.
            out.news.append(FloorMoved(None))
        out.then(self.share(Shared(lifted=self._overdue(now)), now))
        self._keep_what_was_heard(now, out)
        self._look_at_the_wall(now, out)
        if self.connection == "up" and self.books.should_greet_again(now):
            out.hang_up = True
            return out
        self.books.tell(now, out)
        if self._dozing is not None and now.steady_ms - self._dozing < FALLING_ASLEEP_MS:
            return out
        self._dozing = None
        if self.connection != "up" or len(self.macs) <= 1:
            return out
        if self._parting:
            self.books.look_after(turn=None, now=now, out=out)
            return out
        if self._is_paused(now):
            self._step_back(now, out)
        else:
            idle = now.steady_ms - self._last_touch
            here = idle < (READING_MS if self.floor.held(now.steady_ms) else AT_HAND_MS)
            if self.floor.wants_to_ask(here, now.steady_ms):
                out.send.append(self.floor.ask(idle, now.steady_ms))
        self._look_after_shares(now, out)
        turn = sorted(self.here).index(self.mac) if self.mac in self.here else None
        self.books.look_after(turn=turn, now=now, out=out)
        return out

    def _step_back(self, now: Instant, out: Outcome, token: int | None = None) -> None:
        given = self.floor.give_up(now.steady_ms, token)
        if given is not None:
            out.news.append(FloorMoved(None))
            if self.connection == "up":
                out.send.append(given)

    # -- messages ----------------------------------------------------------

    def receive(self, message: Mapping[str, Any], now: Instant) -> Outcome:
        """Take in one message from the relay.

        Raises :class:`Malformed` for one that no sound relay would write. Then
        this node is as good as after a failed write: throw it away, build it
        again, and hang up.
        """

        out = Outcome()
        handler = _HANDLERS.get(str(message.get("op")))
        if handler is not None:
            try:
                getattr(self, handler)(message, now, out)
            except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
                raise Malformed(f"{message['op']}: {error!r}"[:200]) from error
        return out

    def _on_prove(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        if message["v"] != PROTOCOL:
            out.news.append(Trouble("needs update", self.mac, f"relay speaks {message['v']}"))
            out.hang_up = True
            return
        if message["audience"] != self.audience:
            out.news.append(Trouble("relay differs", self.mac, str(message["audience"])[:200]))
            out.hang_up = True
            return
        self.connection = "proving"
        self.daytime.ask(now)
        proof = self.replica.identity.sign(
            "hello", greeting(self.space, str(message["nonce"]), self.audience)
        )
        hello: dict[str, Any] = {"op": "hello", "mac": self.mac}
        if len(self.roster) == 1:
            hello = {"op": "found", "statement": self.roster[0]}
        out.send.append({**hello, "proof": encode(proof), "token": self.floor.token})

    def _on_welcome(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self.daytime.answer(_moment(message["now"]), now)
        apart = self.daytime.apart(now)
        if apart:
            out.news.append(Trouble("clocks disagree", self.mac, str(apart)))
        self._look_at_the_wall(now, out, ahead=apart > 0)
        self._by_the_wall = False
        if not self.membership.follow(message["roster"], out):
            out.hang_up = True
            return
        self.connection = "up"
        self.membership.online = True
        self._who_belongs_changed(out)
        self._on_presence(message, now, out)
        self._hear_floor({**message["floor"], "n": None}, now, out)
        self.books.came_up(message["tips"], now, out)
        if message["head"] is not None:
            self._on_head(message["head"], now, out)
        self.membership.speak_up(out)
        if self._parting and len(self.macs) == 1:
            out.send.append({"op": "end"})
        out.then(self.tick(now))

    def _on_kept(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self.books.kept(int(message["seq"]), now, out)
        if self._parting and not self.unsent:
            out.news.append(Left())

    def _on_refused(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        if message.get("to") == "append":
            # No honest relay does this. The next greeting compares both logs.
            out.hang_up = True
        elif message.get("to") == "share" and message["why"] == "old":
            # The relay knows of requests that this Mac does not remember. It went
            # back to a backup, and does not remember what it used since either.
            for name, purse in self.purses.items():
                if self._label(name) == message["purse"]:
                    purse.catch_up(int(message["n"]))
                    self._asked_for.pop(name, None)
            self._count_all_as_used(now, out)
            self._look_after_shares(now, out)
        elif message.get("to") == "head":
            # Somebody else has the floor by now, and this Mac did not know.
            self.offers = None
        elif message.get("to") == "roster":
            self.membership.refused(message, out)
        elif message.get("to") in ("hello", "found"):
            if message["why"] == "not linked":
                # The relay may say so, but only the signed roster can prove it.
                self.membership.follow(message["roster"], out)
            else:
                out.news.append(Trouble("relay differs", self.mac, str(message["why"])[:200]))

    # -- the logs ----------------------------------------------------------

    def _on_entries(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        was_paused = self._is_paused(now)
        self.books.read(message, self.here, now, out)
        self._keep_what_was_heard(now, out)
        paused = self._is_paused(now)
        if paused and not was_paused:
            self._step_back(now, out)
        elif was_paused and not paused:
            self.floor.person_is_back()
        # A limit may have changed, or somebody may have said goodbye.
        self._look_after_shares(now, out)
        self.membership.speak_up(out)

    def _on_start_over(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self.books.start_over(str(message["by"]), int(message["seq"]))

    # -- floor, presence, head ---------------------------------------------

    def _on_floor(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        if self._hear_floor(message, now, out):
            self._look_after_shares(now, out)
        # React to the announcement, never to this Mac's own idea of the floor:
        # one announcement then causes at most one request from each Mac.
        announced_free = message["holder"] is None and message.get("n") is None
        idle = now.steady_ms - self._last_touch
        if (
            announced_free
            and idle < ACTIVE_MS
            and self._dozing is None
            and not self._parting
            and not self._is_paused(now)
            and self.floor.may_take_free_floor(now.steady_ms)
        ):
            out.send.append(self.floor.ask(idle, now.steady_ms))

    def _hear_floor(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> bool:
        """Learn who has the floor. What this Mac still shows has to go if it is another."""

        before = self.floor.holder
        lasts = min(int(message["lasts_ms"]), FLOOR_MS)
        self.floor.hear({**message, "lasts_ms": lasts}, now.steady_ms)
        if self.floor.holder is not None:
            self._was_last = self.floor.holder == self.mac
        if self.floor.holder != before:
            out.news.append(FloorMoved(self.floor.holder))
        return self.floor.holder != before

    def _on_please_yield(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        """The person is at another Mac. Step back, unless they are here after all."""

        token, idle = read_token(message["token"]), now.steady_ms - self._last_touch
        if token >= self.floor.token and idle >= LEAD_MS:
            self._step_back(now, out, token)

    def _on_presence(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        self.here = frozenset(message["here"]) & self.macs
        self.seen = {mac: _moment(at) for mac, at in message["seen"].items() if mac in self.macs}
        out.news.append(Presence(self.here, dict(self.seen)))

    def _on_head(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        mac, token, epoch = str(message["mac"]), int(message["token"]), int(message["epoch"])
        if mac not in self.macs:
            return
        if message["box"] is None:
            if mac == self.mac:
                self.offers = None
            if self.head is not None and self.head.mac == mac:
                self.head = LeftOff(mac, self.head.at_ms, None)
                out.news.append(self.head)
            return
        if token < self._head_token:
            return
        bound = canonical({"mac": mac, "token": token, "epoch": epoch, "space": self.space})
        try:
            box = decode(message["box"])
            self.membership.roster.cards[mac].verify("head", bound + box, decode(message["sig"]))
            opened = unseal(self.keyring.for_head(epoch), box, bound)
        except SealBroken as error:
            out.news.append(Trouble("broken entry", mac, str(error)[:200]))
            return
        at, before = int(opened["at"]), self.head
        if token == self._head_token and before is not None and at < before.at_ms:
            return
        if self.state.after_what_is_forgotten(at) != at:
            self._throw_away(LeftOff(mac, at, None), out)
            return
        # The relay keeps only the latest. What this Mac has heard of before is no news any more,
        # and it is still there for whoever has not gone on with it.
        self._head_token = token
        self.offers, self._offered_at = (dict(opened["workspace"]) if mac == self.mac else None), at
        if mac == self.mac:
            return
        self.head = LeftOff(mac, at, dict(opened["workspace"]))
        if self.offered(now) is not None:
            out.news.append(self.head)

    def _throw_away(self, head: LeftOff, out: Outcome) -> None:
        """It is from a time that was to be forgotten, and whoever wrote it may be away for good. If
        nobody can be told now, it is thrown away when it is heard of again."""

        self.head = LeftOff(head.mac, head.at_ms, None)
        out.news.append(self.head)
        if self.connection == "up":
            gone = {"mac": head.mac, "token": self.floor.token, "epoch": self.keyring.epoch}
            out.send.append({"op": "head", **gone, "box": None, "sig": None})

    # -- shares ------------------------------------------------------------

    def _look_after_shares(self, now: Instant, out: Outcome) -> None:
        """Hold what was used and, while the person works here, one step more."""

        if self.connection != "up" or len(self.macs) <= 1 or self._dozing is not None:
            return
        for name, purse in self.purses.items():
            whole = self.limit(name)
            if whole is None:
                continue
            want = self._wanted(name, whole, now)
            changed = self._asked_for.get(name) != (want, whole)
            running_out = purse.good_until - now.steady_ms < self._hold_ms(name, now) // 2
            short = purse.units < want or (want > 0 and running_out)
            due = now.steady_ms - self._asked_at.get(name, -SHARE_AGAIN_MS) >= SHARE_AGAIN_MS
            if changed or (short and due):
                self._ask_for_share(name, now, out)

    def _wanted(self, name: str, whole: int, now: Instant) -> int:
        """The share this Mac should hold of a limit. Nothing, unless it may use it."""

        purse = self.purses[name]
        if self._parting or (name == INTERRUPTIONS and not self.speaks):
            return 0
        if self.floor.holder == self.mac:
            return purse.wanted(whole, now.steady_ms)
        # Elsewhere one step will do. To keep all that was used here would leave
        # the Mac the person is at now without any.
        return min(whole, purse.step) if self._lays_by(now) else 0

    def _lays_by(self, now: Instant) -> bool:
        """Whether this Mac keeps something in hand for the time out of touch.

        What it keeps is not there for the others. If each of them kept something,
        there might be nothing left for the one that the person is at, although it
        can reach them all. So only the Mac does that where they were last, and the
        others if there is enough for everybody. None does that nobody has touched
        for a day.
        """

        if self.alone == "quiet" or now.steady_ms - self._last_touch > DAY_MS:
            return False
        if self.connection != "up" or self._was_last:
            return True
        everybody = len(self.macs)
        return all(
            (whole := self.limit(name)) is None or whole >= everybody * purse.step
            for name, purse in self.purses.items()
        )

    def _ask_for_share(self, name: str, now: Instant, out: Outcome) -> None:
        """Ask the relay. A lowered share must be kept before the relay hears of it."""

        whole, purse = self.limit(name), self.purses[name]
        if whole is None:
            return
        want = self._wanted(name, whole, now)
        request = purse.ask(want, whole, self._hold_ms(name, now), now.steady_ms)
        self._keep_purses(now, out)
        self._asked_for[name] = (want, whole)
        self._asked_at[name] = now.steady_ms
        if self.connection == "up" and len(self.macs) > 1:
            shared = self.state.limits.get(name)
            since = [0, 0, "-"] if shared is None else shared.at.to_json()
            if self.daytime.apart(now):
                # It may be under a date that has not come, and would outrank
                # every later change until then. The relay goes by what it knows.
                since = [0, 0, "-"]
            out.send.append({**request, "purse": self._label(name), "since": since})

    def _hold_ms(self, name: str, now: Instant) -> int:
        """How long a share stays good without the relay.

        Money must last through a day out of touch. A Mac that stays quiet out
        of touch needs its interruptions no longer than it has the floor.
        """

        return 2 * FLOOR_MS if name == INTERRUPTIONS and not self._lays_by(now) else DAY_MS

    def _on_share(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        for name, purse in self.purses.items():
            if self._label(name) == message["purse"] and purse.hear(message):
                self._keep_purses(now, out)

    def _label(self, name: str) -> str:
        return self.keyring.label(f"purse/{name}")

    def _count_all_as_used(self, now: Instant, out: Outcome) -> None:
        """This Mac was restored from a backup, and forgot what it used since."""

        for name, purse in self.purses.items():
            purse.forget_everything(self.limit(name) or 0, now.steady_ms)
        self._keep_purses(now, out)

    def _keep_purses(self, now: Instant, out: Outcome) -> None:
        self._clocks_were, self._kept_since_the_start = now, True
        out.keep["purses"] = {
            "boot": self._boot,
            "wall": now.wall_ms,
            "steady": now.steady_ms,
            "by the wall": self._by_the_wall,
            **{name: purse.to_json(now.steady_ms) for name, purse in self.purses.items()},
        }

    # -- who belongs -------------------------------------------------------

    def link(self, card: Card) -> Outcome:
        """Let another Mac in. It belongs once :class:`Belonging` says so.

        The wish ends with the connection. The other Mac is waiting at the
        meeting place now, and will not be there tomorrow.
        """

        out = Outcome()
        self.membership.let_in(card, out)
        return out

    def unlink(self, mac: str) -> Outcome:
        """Shut a Mac out, now or as soon as the relay can be reached."""

        out = Outcome()
        self.membership.shut_out(mac, out)
        return out

    def leave(self, now: Instant) -> Outcome:
        """Stop taking part. Wait for :class:`Left`, then forget the keys.

        A Mac cannot shut itself out, for it would know the key it leaves
        behind. It says goodbye, and the first of the others to read that does
        it. The last one of all asks the relay to forget the link.
        """

        self._parting = True
        out = self.going_to_sleep(now)
        if len(self.macs) > 1:
            out.then(self.share(Shared(left={self.mac: now.wall_ms}), now))
        elif self.connection == "up":
            out.send.append({"op": "end"})
        return out

    def _on_ended(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        out.news.append(Left())

    def _on_roster(self, message: Mapping[str, Any], now: Instant, out: Outcome) -> None:
        if self.membership.hear(message["statement"], out):
            self._who_belongs_changed(out)
            self._look_after_shares(now, out)
            self.membership.speak_up(out)

    def _who_belongs_changed(self, out: Outcome) -> None:
        """Forget what came from a Mac that no longer belongs."""

        self.here &= self.macs
        self.seen = {mac: at for mac, at in self.seen.items() if mac in self.macs}
        if self.head is not None and self.head.mac not in self.macs:
            out.news.append(LeftOff(self.head.mac, self.head.at_ms, None))
            self.head = None


_HANDLERS = {
    "prove": "_on_prove",
    "welcome": "_on_welcome",
    "refused": "_on_refused",
    "kept": "_on_kept",
    "entries": "_on_entries",
    "start over": "_on_start_over",
    "floor": "_on_floor",
    "please yield": "_on_please_yield",
    "presence": "_on_presence",
    "head": "_on_head",
    "share": "_on_share",
    "roster": "_on_roster",
    "ended": "_on_ended",
}


def _moment(value: Any) -> int:
    """A date, as the relay says it."""

    at = int(value)
    if not 0 <= at <= LATEST_MS:
        raise Malformed("no such time")
    return at


def _set_by(then: Instant, now: Instant) -> int:
    """How far somebody has set the clock on the wall since then. Zero if nobody has."""

    by_steady = now.steady_ms - then.steady_ms
    moved = now.wall_ms - then.wall_ms - by_steady
    return moved if abs(moved) > 5_000 + by_steady // 100 else 0


__all__ = ["AT_HAND_MS", "READING_MS", "Alone", "Node", "Verdict"]
