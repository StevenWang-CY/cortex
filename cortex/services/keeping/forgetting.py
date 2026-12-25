"""That browsers and editors forget too, once somebody has had everything erased, or one day.

They keep for themselves how far somebody has read, and what they need to take a change back.
Those that are there are asked at once, and any other as soon as it is. So it is written down
when everything was erased last and which days since, which programs have been here, and what each
of them has still to do.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable, Coroutine, Iterator, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.ports.clients import BROWSERS, EDITORS, Client, Clients, Kind, called
from cortex.libs.ports.store import Store
from cortex.libs.schemas.ws_message import ForgetDays
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.link.strokes import joined
from cortex.services.keeping.record import Record
from cortex.services.presentation.words import listed, sentence

_DAY_MS = 24 * 3_600_000
KEEPS_MS = 90 * _DAY_MS
"""A browser keeps for so long how far somebody has read, and nothing for longer. After that
there is nothing left to ask it for."""
WITHIN = 5.0
"""Seconds. Erasing a few files is quick, and somebody waits to hear what became of it."""
_AT_THE_LATEST = 60.0
"""Seconds in which an answer still counts."""

Span = tuple[int, int]
"""From when until when, in Unix milliseconds."""


@dataclass(slots=True)
class _Known:
    """A browser profile or an editor window that has been here."""

    kind: Kind
    program: str
    seen: int
    """When it came last, to the day. Unix milliseconds."""
    done: bool = False
    """Nothing is kept there any more from before everything was erased."""
    days: list[Span] = field(default_factory=list)
    """Of these it has still to forget what was then."""

    @property
    def name(self) -> str:
        return called(self.kind, self.program)


class Forgetting:
    """``spawn`` runs something beside everything else, and ``note`` is told what has happened."""

    def __init__(
        self,
        store: Store,
        clock: Clock,
        clients: Clients,
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
        note: Callable[[str], None],
    ) -> None:
        self._clock = clock
        self._clients = clients
        self._spawn = spawn
        self._note = note
        self._record = Record(store, "programs", self._to_json)
        self._erased: int | None = None
        """When somebody had everything erased last. Unix milliseconds."""
        self._days: list[Span] = []
        """What they had erased by itself since then. A program that comes for the first time may
        have something of it as well."""
        self._programs: dict[str, _Known] = {}
        self._asked: dict[str, Client] = {}
        """On which of its connections each of them was asked last."""

    @property
    def since(self) -> int:
        """Whatever was before this moment is erased, whoever still tells of it. Unix ms."""

        return self._erased or 0

    async def load(self) -> None:
        kept = await self._record.read()
        self._erased = kept.get("erased")
        self._days = joined((first, until) for first, until in kept.get("days", ()))
        self._programs = {name: _Known(**known) for name, known in kept.get("programs", {}).items()}
        for known in self._programs.values():
            known.days = joined((first, until) for first, until in known.days)

    async def came(self, client: Client) -> None:
        """It has said who it is, for the first time or again. If something is still to be
        forgotten there, it is asked, and not twice while it stays."""

        news = self._meet(client)
        if self._owes(self._programs[client.id]) and self._asked.get(client.id) is not client:
            self._ask(client)
        if news:
            await self._record.write()

    async def everything(self, *, before: int | None = None) -> tuple[str, ...]:
        """Everything has just been erased here, or everything from ``before`` a moment. Have the
        programs do the same, and say in sentences which of them have not done it yet. They keep
        too little to tell what of it is older, so all of it goes there."""

        self._erased, self._days = self._clock.unix_ms() if before is None else before, []
        there = self._meet_all()
        for known in self._programs.values():
            known.done = False
        return await self._have_it_done(there, "everything")

    async def day(self, first: int, until: int) -> tuple[str, ...]:
        """The same for what was between these two moments."""

        there = self._meet_all()
        for days in (self._days, *(known.days for known in self._programs.values())):
            days[:] = joined([*days, (first, until)])
        return await self._have_it_done(there, "that day")

    async def _have_it_done(self, there: Sequence[Client], what: str) -> tuple[str, ...]:
        written = await self._record.write()
        if asked := [self._ask(client) for client in there]:
            await asyncio.wait(asked, timeout=WITHIN)
        return (*self._silent(there, what), *self._away(there, what, written=written))

    # -- asking ------------------------------------------------------------

    def _owes(self, known: _Known) -> bool:
        return bool(known.days) or (self._erased is not None and not known.done)

    def _ask(self, client: Client) -> asyncio.Task[object]:
        self._asked[client.id], known = client, self._programs[client.id]
        days = None if self._erased is not None and not known.done else tuple(known.days)
        return self._spawn(self._hear(client, self._erased, days), "cortex-forget")

    async def _hear(self, client: Client, erased: int | None, days: tuple[Span, ...] | None) -> None:
        """Ask for everything, or for these days, and write down that it was done. Only an answer that
        says so counts, and only for what it was asked."""

        if days is None:
            answer = await client.ask(MessageType.FORGET_EVERYTHING.value, within=_AT_THE_LATEST)
        else:
            asked = ForgetDays(between=days).model_dump(mode="json")
            answer = await client.ask(MessageType.FORGET_DAYS.value, asked, within=_AT_THE_LATEST)
        if answer.get("forgotten") is not True or erased != self._erased:
            return
        known = self._programs[client.id]
        known.done, known.days = known.done or days is None, [
            day for day in known.days if days is not None and day not in days
        ]
        self._note(f"{known.name} has erased {'what it had kept' if days is None else 'that day, too'}.")
        await self._record.write()

    # -- who has been here -------------------------------------------------

    def _meet_all(self) -> Sequence[Client]:
        there = self._clients.connected(*BROWSERS, *EDITORS)
        for client in there:
            self._meet(client)
        return there

    def _meet(self, client: Client) -> bool:
        """It is there. Says whether that has to be written down, which is once a day."""

        known, now = self._programs.get(client.id), self._clock.unix_ms()
        if known is not None and now - known.seen < _DAY_MS:
            return False
        done, days = (False, self._days) if known is None else (known.done, known.days)
        self._programs[client.id] = _Known(client.kind, client.program, now, done, [*days])
        return True

    async def tidy(self) -> None:
        """Let go of whatever is too long ago to matter."""

        since, before = self._clock.unix_ms() - KEEPS_MS, self._to_json()
        if self._erased is not None and self._erased < since:
            self._erased = None
        self._programs = {name: known for name, known in self._programs.items() if known.seen >= since}
        for days in (self._days, *(known.days for known in self._programs.values())):
            days[:] = [day for day in days if day[1] >= since]
        if self._to_json() != before:
            await self._record.write()

    def _to_json(self) -> dict[str, Any]:
        return {
            "erased": self._erased, "days": self._days,
            "programs": {name: asdict(known) for name, known in self._programs.items()},
        }

    # -- in words ----------------------------------------------------------

    def _silent(self, there: Sequence[Client], what: str) -> Iterator[str]:
        """Those that are there and have not said that they have done it."""

        known = [self._programs[client.id] for client in there]
        names = sorted({program.name for program in known if self._owes(program)})
        if len(names) == 1:
            yield f"{names[0]} has not said that it has erased {what}. Cortex asks it again."
        elif names:
            yield f"{listed(names)} have not said that they have erased {what}. Cortex asks them again."

    def _away(self, there: Sequence[Client], what: str, *, written: bool) -> Iterator[str]:
        """Those that have been here, and are not there to be asked."""

        here = {client.id for client in there}
        present = {self._programs[name].name for name in here}
        away = Counter(
            (known.name, known.kind)
            for name, known in self._programs.items()
            if name not in here and self._owes(known)
        )
        names: list[str] = []
        for (name, kind), several in away.items():
            if name not in present:
                names.append(name)
            elif kind in BROWSERS:
                # No profile reaches another. A window of an editor erases for closed ones as well.
                names.append(f"{'another profile' if several == 1 else 'other profiles'} of {name}")
        if not names:
            return
        one = len(names) == 1 and not names[0].startswith("other")
        yield sentence(f"{listed(sorted(names))} {'was' if one else 'were'} not open")
        if written:
            yield f"{'It follows' if one else 'They follow'} as soon as {'it is' if one else 'they are'}."
        else:
            # Cortex knows nothing of it any more after its next start.
            yield f"Erase {what} once more when {'it is' if one else 'they are'}."


__all__ = ["KEEPS_MS", "WITHIN", "Forgetting"]
