"""Erasing everything, on this Mac or on all of them, or one day, in an order that can be cut off
anywhere.

The link goes first. What it has written down would bring all of it back, if Cortex ended before that
was erased as well. Of a day it is written down before that what is to go, for there may be no link, and
many owners erase their part of it one after the other. The next start brings it to an end.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.link.service import LinkService, Status
from cortex.services.keeping.forgetting import Forgetting
from cortex.services.keeping.record import Record
from cortex.services.presentation.words import listed
from cortex.services.sharing import Sharing
from cortex.storage.maintenance import Erased, StorageMaintenance

logger = logging.getLogger(__name__)


class Erasing:
    """``maintenance`` erases what is on the disk, and with it what its owners remember. ``forget``
    is for what was only remembered of the other Macs."""

    def __init__(
        self,
        maintenance: StorageMaintenance,
        link: LinkService,
        sharing: Sharing,
        programs: Forgetting,
        forget: Callable[[], None],
        store: Store,
        clock: Clock,
    ) -> None:
        self._maintenance = maintenance
        self._link = link
        self._sharing = sharing
        self._programs = programs
        self._forget = forget
        self._clock = clock
        self._record = Record(store, "days_to_erase", lambda: {"days": self._days})
        self._days: list[tuple[int, int]] = []
        """Somebody wants these gone, and some of it may still be there."""

    async def load(self) -> None:
        """Bring to an end what an earlier process had begun."""

        self._days = [(first, until) for first, until in (await self._record.read()).get("days", ())]
        for first, until in [*self._days]:
            try:
                await self._day(first, until)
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

    async def day(self, first: int, until: int) -> tuple[str, ...]:
        """What was between these two moments, which are the edges of a day: here, in the programs and
        on all Macs. Of a day that goes on it is what has happened so far. Says what may stay. Raises as
        :meth:`StorageMaintenance.erase` does while something is just being changed, and then nothing
        has gone. After any other error the next start sees to it."""

        await self._maintenance.nothing_is_being_made(first, until)
        now = self._clock.unix_ms()
        self._days.append((first, min(until, now + 1) if first <= now else until))
        await self._record.surely()
        return await self._day(first, until)

    async def _day(self, first: int, until: int) -> tuple[str, ...]:
        async with self._sharing.holds_still():
            end = await self._sharing.forget(first, until)
            # A page of a day that has not come is there after a clock was wrong. Nobody else has it.
            end = end if first < end else until
            stays = await self.between(first, end)
            await self._sharing.has_forgotten(first, end)
        self._days = [day for day in self._days if day[0] != first]
        await self._record.write()
        others = self._what_the_others_do(everywhere=True) if self._link.has_one else ()
        return (*stays, *others)

    async def between(self, first: int, until: int) -> tuple[str, ...]:
        """Only here and in the programs, because somebody had it erased on another of their Macs. If
        the first moment is 0, that was everything from before."""

        stays = await self._maintenance.erase_between(first, until)
        self._forget()
        if not first:
            return *stays, *await self._programs.everything(before=until)
        return *stays, *await self._programs.day(first, until)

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


def _when_they_erase_it(away: Sequence[str], status: Status) -> str:
    """Those that cannot be told now that everything is to go."""

    trouble = status.trouble[0] if status.trouble else ""
    if trouble in ("lost", "copied"):
        return "Your other Macs could not be told. Erase it there, too."
    who = f"{listed(away)} {'erases' if len(away) == 1 else 'erase'} it"
    if trouble == "keychain":
        return f"{who} once the keychain of this Mac is unlocked."
    if not status.connected:
        return f"{who} as soon as this Mac can reach {'it' if len(away) == 1 else 'them'}."
    return f"{who} as soon as {'it is' if len(away) == 1 else 'they are'} back."


__all__ = ["Erasing"]
