"""Erasing everything, on this Mac or on all of them, or one day, in an order that can be cut off
anywhere.

The link goes first. What it has written down would bring all of it back, if Cortex ended before that
was erased as well. Of a day it is written down before that what is to go, for there may be no link, and
many owners erase their part of it one after the other. The next start brings it to an end.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from datetime import date

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.link.service import Known, LinkService, Status
from cortex.services.keeping.forgetting import Forgetting
from cortex.services.keeping.goals import Goals
from cortex.services.keeping.record import Record
from cortex.services.presentation.erasing import about_a_day
from cortex.services.presentation.words import listed
from cortex.services.sharing import Sharing
from cortex.storage.database import StorageError
from cortex.storage.maintenance import Erased, StorageMaintenance

logger = logging.getLogger(__name__)


class StillThere(StorageError):
    """Some of a day that is to go. It is written down that it is, for the next start."""


class Erasing:
    """``maintenance`` erases what is on the disk, and with it what its owners remember. ``forget``
    is for what was only remembered of the other Macs. ``edges`` says between which moments the page
    of a day lies."""

    def __init__(
        self,
        maintenance: StorageMaintenance,
        link: LinkService,
        sharing: Sharing,
        programs: Forgetting,
        forget: Callable[[], None],
        store: Store,
        clock: Clock,
        *,
        edges: Callable[[date], Awaitable[tuple[int, int]]],
        goals: Goals,
    ) -> None:
        self._maintenance = maintenance
        self._link = link
        self._sharing = sharing
        self._programs = programs
        self._forget = forget
        self._clock = clock
        self._edges = edges
        self._goals = goals
        self._record = Record(store, "days_to_erase", lambda: {"days": self._days})
        self._days: list[tuple[int, int]] = []
        """Somebody wants these gone, and some of it may still be there."""

    async def load(self) -> None:
        """Bring to an end what an earlier process had begun."""

        self._days = [(first, until) for first, until in (await self._record.read()).get("days", ())]
        for first, until in [*self._days]:
            try:
                await self._stretch(first, until)
            except Exception:
                logger.exception("A day that is to go is still there. The next start tries it again")

    async def everything(self, everywhere: bool) -> Erased:
        """Here and in the programs, and on the other Macs too if that is wanted. Raises as
        :meth:`StorageMaintenance.erase` does, and then nobody else has been told anything."""

        await self._maintenance.nothing_is_being_made()
        was_linked = self._link.has_one
        async with self._sharing.holds_still():
            if everywhere:
                await self._sharing.erase_everywhere()
            else:
                # What they have told this Mac goes with the link. What it has told them stays there.
                await self._link.leave(forget=True)
            erased = await self._maintenance.erase({"all"})
            self._forget()
            await self._sharing.has_erased()
        whole = erased.vacuumed and await self._maintenance.write_anew()
        there = self._what_the_others_do(everywhere) if was_linked else ()
        stays = (*erased.may_stay, *there, *await self._programs.everything())
        return Erased(erased.counts, whole, stays)

    async def about(self, day: date) -> str:
        """What goes with this day, and where, for whoever is about to erase it."""

        (first, until), now = await self._edges(day), self._clock.unix_ms()
        then = self._what_the_others_do(everywhere=True) if self._link.has_one else ()
        return about_a_day(
            is_today=first <= now < until, goal_stays=first <= now < until and bool(self._goals.title),
            others=[mac.name for mac in self._told], copies=self._maintenance.has_copies_since(first),
            then=then,
        )  # fmt: skip

    async def day(self, day: date) -> Erased:
        """All that its page shows, here, in the programs and on all Macs. Of today it is what has
        happened so far.

        Raises as :meth:`StorageMaintenance.erase` does while something is just being changed, and
        ``StorageError`` if nothing can be written down. Then nothing has gone. If it cannot be brought
        to an end after that, it raises ``StillThere``."""

        first, until = await self._edges(day)
        await self._maintenance.nothing_is_being_made(first, until)
        now, before = self._clock.unix_ms(), self._days
        self._days = [*before, (first, min(until, now + 1) if first <= now else until)]
        try:
            await self._record.surely()
        except StorageError:
            self._days = before
            raise
        try:
            return await self._stretch(first, until)
        except Exception as error:
            raise StillThere("a day that is to go") from error

    async def _stretch(self, first: int, until: int) -> Erased:
        async with self._sharing.holds_still():
            end = await self._sharing.forget(first, until)
            # A page of a day that has not come is there after a clock was wrong. Nobody else has it.
            end = end if first < end else until
            erased = await self.between(first, end)
            await self._sharing.has_forgotten(first, end)
        self._days = [day for day in self._days if day[0] != first]
        await self._record.write()
        others = self._what_the_others_do(everywhere=True) if self._link.has_one else ()
        return replace(erased, may_stay=(*erased.may_stay, *others))

    async def between(self, first: int, until: int) -> Erased:
        """Only here and in the programs, because somebody had it erased on another of their Macs. If
        the first moment is 0, that was everything from before."""

        erased = await self._maintenance.erase_between(first, until)
        self._forget()
        if first:
            stays = await self._programs.day(first, until)
        else:
            stays = await self._programs.everything(before=until)
        return replace(erased, may_stay=(*erased.may_stay, *stays))

    @property
    def _told(self) -> Sequence[Known]:
        """The other Macs that hear of it, now or later."""

        status = self._link.status()
        return status.macs[1:] if self._link.belongs and not _is_cut_off(status) else ()

    def _what_the_others_do(self, everywhere: bool) -> tuple[str, ...]:
        """In words, once it is erased here."""

        if not everywhere:
            return ("This Mac is not linked any more. The others keep what they had from it.",)
        if not self._link.belongs:
            return (
                "Your other Macs hear of it only when linking is switched on again. Erase it there, too.",
            )
        status = self._link.status()
        away = [mac.name for mac in status.macs[1:] if not mac.connected]
        return (_when_they_erase_it(away, status),) if away else ()


def _is_cut_off(status: Status) -> bool:
    """This Mac has no key any more with which it could tell the others anything."""

    return status.trouble is not None and status.trouble[0] in ("lost", "copied")


def _when_they_erase_it(away: Sequence[str], status: Status) -> str:
    """Those that cannot be told now."""

    trouble = status.trouble[0] if status.trouble else ""
    if _is_cut_off(status):
        return "Your other Macs can’t be told. Erase it there, too."
    who = f"{listed(away)} {'erases' if len(away) == 1 else 'erase'} it"
    if trouble == "keychain":
        return f"{who} once the keychain of this Mac is unlocked."
    if not status.connected:
        return f"{who} as soon as this Mac can reach {'it' if len(away) == 1 else 'them'}."
    return f"{who} as soon as {'it is' if len(away) == 1 else 'they are'} back."


__all__ = ["Erasing", "StillThere"]
