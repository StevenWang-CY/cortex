"""Erasing everything, on this Mac or on all of them, in an order that can be cut off anywhere.

The link goes first. What it has written down would bring all of it back, if Cortex ended before that
was erased as well.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from cortex.link.service import LinkService, Status
from cortex.services.keeping.forgetting import Forgetting
from cortex.services.presentation.words import listed
from cortex.services.sharing import Sharing
from cortex.storage.maintenance import Erased, StorageMaintenance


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
    ) -> None:
        self._maintenance = maintenance
        self._link = link
        self._sharing = sharing
        self._programs = programs
        self._forget = forget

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

    async def before(self, moment: int) -> None:
        """Somebody had everything erased on all their Macs at that moment."""

        await self._maintenance.erase_before(moment)
        self._forget()
        await self._programs.everything(before=moment)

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
