"""The page "Your Macs": how it stands with the link, and what is pressed there.

Letting another Mac in takes a while and two people's worth of presses: a code is on the screen,
somebody comes with it, and a yes or a no follows. All of that lives here for as long as it goes
on, and nowhere else. If Cortex ends in the middle of it, there is no code any more, and nothing
has changed. Only the yes changes something, and :class:`~cortex.link.service.LinkService` sees to
it that it can be cut off anywhere.

A press that comes to nothing says why, in a sentence for the person. Where the way was clear but
the end was not, the page itself says so.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
from collections.abc import AsyncIterator, Callable, Coroutine, Mapping
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Final, cast

from cortex.application.clock import Clock
from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.settings import Chosen
from cortex.libs.schemas.views import InvitationView, MacsView, Quieted
from cortex.libs.utils.secrets import KeychainSilent
from cortex.link.connection import Unreached
from cortex.link.driver import Shut
from cortex.link.letting_in import NotLetIn
from cortex.link.service import LinkService, Status
from cortex.link.shared import DAY_MS, INTERRUPTIONS, MONEY
from cortex.link.vault import Keys
from cortex.services.keeping.today import HERE, Elsewhere
from cortex.services.presentation.facts import MacLane, Stay
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour
from cortex.services.presentation.macs import (
    LinkFacts,
    Mac,
    What,
    compose_macs,
    tell_arrival,
    tell_changed,
)
from cortex.services.presentation.quieted import tell_apart, tell_locked
from cortex.services.presentation.words import MINUTE_MS, Calendar, count, duration
from cortex.services.sharing import Sharing, Switch
from cortex.storage.database import StorageError

if TYPE_CHECKING:
    # Whoever meets seals letters. What that takes is loaded when two Macs meet, and few do.
    from cortex.services.pairing import Invitation, Visit

logger = logging.getLogger(__name__)

MOST: Final = 8
"""Macs in one link."""
LONGEST_NAME: Final = 40
_SAY_SO_AFTER: Final = 2 * MINUTE_MS
"""A connection comes and goes. That nothing is suggested without it is worth a word after so long."""
_NOBODY_KNOWS_YET: Final = DAY_MS
"""What lies further ahead than this was written while a clock was wrong. The clocks of two Macs differ
by minutes, and what cannot be written on a page would cost the whole of it."""
_ABOUT_THEN: Final = 5_000
"""Milliseconds. This Mac's clock and the relay's do not end the ten minutes of a code at once."""

_NOT_WRITTEN: Final = "It couldn’t be saved on this Mac. Nothing has changed."
_NO_KEYCHAIN: Final = "The keychain did not answer. Unlock it and try once more."
_NOBODY: Final = "Nobody is at the door any more."
_SWITCHED_OFF: Final = "Linking is switched off in the configuration of Cortex on this Mac."
_NOT_THERE: Final = "The relay can’t be reached. Is the address right, and is the relay running?"
_NO_WAY: Final[Mapping[str, str]] = {
    "no network": "This Mac has no network.",
    "proxy": "This network’s proxy is in the way. Cortex can’t use a SOCKS proxy yet.",
    "not trusted": "The relay can’t prove that it is the one with this name, so nothing was sent.",
    "no relay": "There is no relay at this address.",
    "no room": "The relay takes nobody in now. Has it a door key? If so, try again in a minute.",
    "door key": "The relay does not take this door key.",
    "nobody there": "No Mac waits with this code. It works once, for ten minutes.",
    "taken": "Somebody has come with this code already. Show a new one on the other Mac.",
    "over": "This code is worth nothing any more. Show a new one on the other Mac.",
}
"""Why a code could not be shown, or did not lead anywhere."""
_NOT_LET_IN: Final[Mapping[str, What]] = {"full": "full", "gone": "gone"}
_TROUBLES: Final[Mapping[str, What]] = {"door key": "refused"}
"""What the page calls otherwise than the link does."""


class Refused(Exception):
    """A press has come to nothing. The words are for the person."""


class Macs:
    """``say`` hands the document to the desktop. ``spawn`` runs something beside everything else."""

    def __init__(
        self,
        link: LinkService,
        sharing: Sharing,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        settings: Callable[[], Chosen],
        say: Callable[[MacsView], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
        tls: ssl.SSLContext | None = None,
    ) -> None:
        self._link = link
        self._sharing = sharing
        self._clock = clock
        self._calendar = calendar
        self._settings = settings
        self._say = say
        self._spawn = spawn
        self._tls = tls

        self._relay, self._door = "", ""
        """Where the last code was shown, for whoever wants another one there."""
        self._invitation: Invitation | None = None
        self._visit: Visit | None = None
        self._follows: asyncio.Task[object] | None = None
        """Waits for somebody at the meeting."""
        self._trouble: What | None = None
        """What came of the last meeting, until something else is pressed."""
        self._turn = asyncio.Lock()
        self._rev = 0
        self._last: MacsView | None = None
        self._due = False

    # -- the document ----------------------------------------------------------

    def view(self) -> MacsView:
        # The desktop ignores what is older than what it has, also after a restart of Cortex.
        self._rev = max(self._rev + 1, self._clock.unix_ms())
        return compose_macs(self._facts(), self._calendar(), rev=self._rev)

    def greet(self) -> MacsView:
        """For a desktop that has just come. From now on somebody may read what this Mac is called."""

        if not self._link.has_a_name:
            self._spawn(self._link.find_out_its_name(), "cortex-its-name")
        return self.view()

    def changed(self) -> None:
        """Something may be another now. Several changes at once are told together."""

        if not self._due:
            self._due = True
            asyncio.get_running_loop().call_soon(self._tell)

    def _tell(self) -> None:
        self._due, view = False, self.view()
        if self._last is None or view != self._last.model_copy(update={"rev": view.rev}):
            self._last = view
            self._say(view)

    def _facts(self) -> LinkFacts:
        status = self._link.status()
        shown, there = self._invitation, self._invitation and self._invitation.arrival
        return LinkFacts(
            now=self._clock.unix_ms(),
            macs=[
                Mac(one.id, one.name, one.here, one.speaks, one.connected, one.seen, one.unlinking)
                for one in status.macs
            ],
            relay=self._relay if shown or self._visit else status.relay,
            connected=status.connected, connecting=status.connecting,
            invitation=InvitationView(code=shown.code, until=shown.until) if shown else None,
            arrival=tell_arrival(there.info.name, there.info.model) if there else None,
            joining=self._visit is not None,
            trouble=self._in_the_way(status),
            shares_day=self._sharing.shares("day"), shares_goals=self._sharing.shares("goals"),
            shares_workspace=self._sharing.shares("workspace"),
            speaks_apart=self._sharing.speaks_apart,
        )  # fmt: skip

    def _in_the_way(self, status: Status) -> tuple[What, str] | None:
        if self._trouble is not None:
            return self._trouble, ""
        if status.trouble is None:
            if status.connected and self._sharing.waits_in_vain:
                return "told nothing", ""
            return ("changed", self._what_has_changed()) if self._sharing.changed_here else None
        what, mac, detail = status.trouble
        if what == "needs update" and not mac:
            return "other version", ""
        if what == "clocks disagree":
            return "clocks disagree", _how_far(abs(int(detail)))
        return cast(What, _TROUBLES.get(what, what)), mac

    def _what_has_changed(self) -> str:
        """Linking has replaced something that somebody had chosen here."""

        changed, now = self._sharing.changed_here, self._settings()
        limits = {mac for name, mac in changed.items() if name != "week"}
        return tell_changed(
            an_hour=now.suggestions_an_hour if INTERRUPTIONS in changed else None,
            dollars=now.dollars_a_day if MONEY in changed else None,
            limits_of=self._called(*limits) if len(limits) == 1 else "your other Macs",
            week_of=self._called(changed["week"]) if "week" in changed else "",
        )

    # -- the day of the other Macs ---------------------------------------------

    def elsewhere(self, since: int) -> Elsewhere:
        """What they have to do with the days from a moment on."""

        link, status, now = self._link, self._link.status(), self._clock.unix_ms()
        own = status.macs[0].name
        lanes = {own: MacLane(HERE.id, own, here=True)}
        for mac in status.macs[1:]:
            lanes[mac.name] = MacLane(mac.id, mac.name)

        def lane(mac: str) -> str:
            # One that was linked anew has another name in the logs, and the same for the person.
            name = self._called(mac)
            return lanes.setdefault(name, MacLane(mac, name, gone=True)).id

        known, until = link.known(), now + _NOBODY_KNOWS_YET
        stays = [
            Stay(lane(mac), start, end) for (mac, start), end in known.stretches.items()
            if mac != link.mac and since <= end <= until
        ]  # fmt: skip
        marks = [
            (lane(mac), at) for mac, at in known.marks if mac != link.mac and since <= at <= until
        ]  # fmt: skip
        here = lanes.pop(own) if len(lanes) > 1 else HERE
        others = [one for one in lanes.values() if not one.here]
        return Elsewhere(here, others, stays, marks, self._apart(status, now))

    def goals_of(self, day: date) -> list[GoalElsewhere]:
        """What somebody worked toward at their other Macs on one day, as far as those tell it."""

        calendar, found = self._calendar(), []
        begins, ends = (
            at_hour(each, NIGHT_ENDS, calendar) for each in (day, day + timedelta(days=1))
        )
        for name, session in self._link.known().sessions.items():
            mac, goal = name.partition("-")[0], session.get("goal")
            start, end = session.get("started_at"), session.get("ended_at")
            if mac == self._link.mac or not (isinstance(goal, str) and goal.strip()):
                continue
            if not (isinstance(start, int) and isinstance(end, int)):
                continue
            if start < ends and begins < end <= self._clock.unix_ms() + _NOBODY_KNOWS_YET:
                found.append(GoalElsewhere(mac=self._called(mac), start=start, end=end, goal=goal))
        return sorted(found, key=lambda one: one.start)

    def _called(self, mac: str) -> str:
        return self._link.called(mac) or "Another Mac"

    def _apart(self, status: Status, now: int) -> Quieted | None:
        if status.since is None or now - status.since < _SAY_SO_AFTER:
            return None
        if self._link.limits.may_speak().why != "out of touch" or not self._settings().suggestions:
            return None
        if self._is_locked:
            return tell_locked()
        names = [mac.name for mac in status.macs[1:]]
        return tell_apart(names, status.since, now, self._calendar())

    # -- letting another Mac in --------------------------------------------------

    async def show_code(self, relay: str = "", door_key: str = "") -> None:
        """Without a relay it is the one that these Macs have already."""

        from cortex.services.pairing import Invitation

        async with self._in_place_of_the_last():
            if not relay:
                if self._is_locked:
                    raise Refused(_NO_KEYCHAIN)
                relay, door_key = self._link.relay, self._link.door
            if not relay or not door_key:
                raise Refused("Which relay? Its address and its door key are needed.")
            if self._link.is_known_at(relay) and len(self._link.status().macs) >= MOST:
                raise Refused("Eight Macs are linked. Unlink one to link another.")
            try:
                invitation = await Invitation.open(
                    relay, door_key, self._clock.unix_ms(), tls=self._tls
                )
            except Unreached as error:
                raise Refused(_NO_WAY.get(error.why, _NOT_THERE)) from error
            self._relay, self._door, self._invitation = relay, door_key, invitation
            self._forget_the_trouble()
            self._follows = self._spawn(self._wait_for_somebody(invitation), "cortex-invitation")

    async def _wait_for_somebody(self, invitation: Invitation) -> None:
        if await invitation.somebody_comes():
            self.changed()
            await invitation.is_over()
        # Nobody has pressed anything until now, or this would not be waited for any more.
        over = self._clock.unix_ms() >= invitation.until - _ABOUT_THEN
        self._invitation = None
        self._trouble = "code over" if over else "code lost"
        await invitation.end()
        self.changed()

    async def hide_code(self) -> None:
        async with self._turn:
            await self._end_the_meeting()
            self._forget_the_trouble()
            self.changed()

    async def answer(self, yes: bool) -> None:
        """To the Mac at the door."""

        async with self._turn:
            invitation = self._invitation
            if invitation is None or invitation.arrival is None:
                raise Refused(_NOBODY)
            await self._stop_waiting()
            if self._invitation is None:
                raise Refused(_NOBODY)
            try:
                if yes:
                    await self._let_in(invitation)
                else:
                    await invitation.end(declined=True)
            finally:
                await invitation.end()
                self._invitation = None
                self.changed()

    async def _let_in(self, invitation: Invitation) -> None:
        arrival = invitation.arrival
        assert arrival is not None
        try:
            await self._link.let_in(arrival, self._relay, self._door, invitation.admit)
        except NotLetIn as error:
            self._trouble = _NOT_LET_IN.get(error.why, "not let in")
        except KeychainSilent as error:
            raise Refused(_NO_KEYCHAIN) from error
        except (Shut, StorageError) as error:
            raise Refused(_NOT_WRITTEN) from error

    # -- coming in ---------------------------------------------------------------

    async def join(self, relay: str, code: str) -> None:
        """This Mac has the code of another one."""

        from cortex.services.pairing import Visit

        async with self._in_place_of_the_last():
            info = await self._link.find_out_its_name()
            try:
                visit = await Visit.begin(relay, code, info, tls=self._tls)
            except ValueError as error:
                raise Refused("A code has sixteen letters and digits.") from error
            except Unreached as error:
                raise Refused(_NO_WAY.get(error.why, _NOT_THERE)) from error
            self._relay, self._visit = relay, visit
            self._forget_the_trouble()
            self._follows = self._spawn(self._wait_for_a_yes(visit), "cortex-visit")

    async def _wait_for_a_yes(self, visit: Visit) -> None:
        from cortex.link.meeting import Declined

        try:
            admission = await visit.answer()
        except (Declined, Unreached) as error:
            self._visit = None
            self._trouble = "declined" if isinstance(error, Declined) else "no answer there"
            self.changed()
            return
        async with self._turn:
            # Nobody can stop it from here on: the other Mac counts on this one.
            self._follows = None
            try:
                await self._link.join(admission, Keys(visit.identity, admission.keyring))
            except (KeychainSilent, StorageError) as error:
                logger.warning("This Mac was let in, and cannot keep it: %s", type(error).__name__)
                self._trouble = "key not kept"
            self._visit = None
            self.changed()

    async def stop_joining(self) -> None:
        async with self._turn:
            await self._end_the_meeting()
            self.changed()

    @asynccontextmanager
    async def _in_place_of_the_last(self) -> AsyncIterator[None]:
        """There is one meeting at a time. The code of the last one is worth nothing from here on, also
        if nothing comes of this one, and so it goes from the page in any case."""

        async with self._turn:
            if not self._link.enabled:
                raise Refused(_SWITCHED_OFF)
            await self._end_the_meeting()
            try:
                yield
            finally:
                self.changed()

    async def _end_the_meeting(self) -> None:
        """Whatever is going on with another Mac. It is told nothing: a code that nobody answers any
        more is over."""

        await self._stop_waiting()
        invitation, self._invitation = self._invitation, None
        visit, self._visit = self._visit, None
        for meeting in (invitation, visit):
            if meeting is not None:
                await meeting.end()

    async def _stop_waiting(self) -> None:
        follows, self._follows = self._follows, None
        if follows is not None:
            follows.cancel()
            await asyncio.wait({follows})

    def _forget_the_trouble(self) -> None:
        self._trouble = None
        self._link.put_the_word_away()

    # -- the rest of the page ------------------------------------------------------

    async def rename(self, label: str) -> None:
        name = " ".join(label.split())[:LONGEST_NAME].rstrip()
        if not name:
            raise Refused("A Mac needs a name.")
        others = [mac.name for mac in self._link.status().macs[1:]]
        if name.casefold() in {other.casefold() for other in others}:
            raise Refused("Another of your Macs has this name.")
        await self._written(self._link.rename(name))

    async def unlink(self, mac: str) -> None:
        if mac not in {other.id for other in self._link.status().macs[1:]}:
            raise Refused("This Mac is not linked any more.")
        await self._written(self._link.unlink(mac))
        self.changed()

    async def leave(self) -> None:
        self._forget_the_trouble()
        await self._written(self._link.leave())
        self.changed()

    @property
    def _is_locked(self) -> bool:
        trouble = self._link.status().trouble
        return trouble is not None and trouble[0] == "keychain"

    async def _written(self, change: Coroutine[Any, Any, object]) -> None:
        try:
            await change
        except (Shut, StorageError) as error:
            raise Refused(_NO_KEYCHAIN if self._is_locked else _NOT_WRITTEN) from error

    async def share(self, what: Switch, on: bool) -> None:
        await self._sharing.choose(what, on)
        self.changed()

    async def speak_apart(self, on: bool) -> None:
        await self._sharing.speak_apart(on)
        self.changed()

    async def use_door_key(self, key: str) -> None:
        try:
            await self._link.use_door_key(key)
        except KeychainSilent as error:
            raise Refused(_NO_KEYCHAIN) from error

    async def retry(self) -> None:
        """What the page has offered against the trouble that it shows."""

        what, _ = self._in_the_way(self._link.status()) or ("", "")
        if what == "changed":
            await self._sharing.has_read()
        elif what in ("not let in", "gone", "code over", "code lost") and self._relay:
            await self.show_code(self._relay, self._door)
        else:
            self._link.try_again()

    async def close(self) -> None:
        """Cortex ends, and with it whatever was going on with another Mac."""

        await self._end_the_meeting()


def _how_far(milliseconds: int) -> str:
    """Two clocks are apart: "one hour", "forty days". Nobody counts a year in hours."""

    days = round(milliseconds / DAY_MS)
    return count(days, "day") if days > 1 else duration(milliseconds + MINUTE_MS // 2)


__all__ = ["Macs", "Refused"]
