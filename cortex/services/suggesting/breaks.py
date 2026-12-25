"""When a break is offered, and whether it was taken.

The line of the day says how long somebody has worked. It ends with their last touch, goes on
from one of their Macs to the next, and is still there after a restart. What a break is,
:func:`~cortex.services.presentation.line.is_a_break` knows, for the line and for this.

Whoever has asked to be told every so many minutes is told just that. Everybody else is offered one
break a day: after ninety minutes without one. Whoever stays with one thing is left alone until
they look up from it, or for a hundred and fifty. Whoever says that it is hard going is offered one
after fifty, also if there was one before. And two hours after one that was taken there may be
another.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import astuple, dataclass, replace
from typing import Any, NamedTuple, Protocol

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.libs.schemas.settings import Chosen
from cortex.link.strokes import BREAK_MS
from cortex.services.keeping.quiet import TEN_MINUTES
from cortex.services.keeping.record import Record
from cortex.services.presentation.facts import Stay, Stretch
from cortex.services.presentation.line import is_a_break, total, without, without_breaks
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS
from cortex.storage.key_value_store import BREAKS

BREATHING = 5 * 60
"""Seconds for which the breathing screen is open."""
RESTED = 3 * 60.0
"""Seconds. Whoever has breathed along for so long has had a break."""
NOTED_EVERY_MS = 4 * MINUTE_MS
"""How often it is written down that somebody still sits in front of a film."""

LONG = 90 * MINUTE_MS
HARD = 50 * MINUTE_MS
"""After so much work one is offered to somebody for whom it is hard going."""
TOO_LONG = 150 * MINUTE_MS
"""And after so much to somebody who is deep in something and has said nothing of the kind."""
AGAIN = 2 * HOUR_MS
_KEPT = 10


class Line(Protocol):
    """Of the day, on all Macs of this person."""

    @property
    def began(self) -> int:
        """When the day began that they are at, in Unix milliseconds."""

    def stays(self) -> Sequence[Stay]:
        """The latest, at least those of the last day and night."""

    def spoke_elsewhere(self) -> Sequence[int]:
        """When Cortex has spoken at their other Macs lately, in Unix milliseconds."""


@dataclass(slots=True)
class Offer:
    """Times are Unix milliseconds."""

    at: int
    until: int = 0
    """Whoever gets up before then has taken it. ``0``: that is settled."""
    taken: bool = False


class Lately(NamedTuple):
    """Milliseconds."""

    worked: int
    """Since the last break. Nothing while they are on one."""
    rested: int
    """For so long that break went on. ``0`` if nobody knows of one."""


class Breaks:
    """Asked at every look whether one is due. What was offered is written down, and ``was_taken``
    hears of each that was taken. ``here`` is the name that this Mac has on the line, and ``hard``
    says when they have said last that it is hard going, if that still holds. ``looks_hard`` is what
    was learned from their answers, once it has proven itself. That is a guess and not their word: it
    has a break come sooner, and never one more."""

    def __init__(
        self,
        store: Store,
        clock: Clock,
        *,
        line: Line,
        here: str,
        chosen: Callable[[], Chosen],
        hard: Callable[[], int | None],
        looks_hard: Callable[[], bool],
        was_taken: Callable[[], Awaitable[None]],
    ) -> None:
        self._clock = clock
        self._line = line
        self._here = here
        self._chosen = chosen
        self._hard = hard
        self._looks_hard = looks_hard
        self._was_taken = was_taken
        self._record = Record(store, BREAKS, self._to_json)
        self._offers: list[Offer] = []
        self._rested = 0
        """Until when they have breathed along last, or have done nothing but watch a film. The line
        may not show that."""
        self._noted = 0
        """When something was written down about a film."""

    async def load(self) -> None:
        kept = await self._record.read()
        self._offers = [Offer(*offer) for offer in kept.get("offers", ())]
        self._rested = kept.get("rested", 0)

    # -- questions ---------------------------------------------------------

    @property
    def asked_for(self) -> bool:
        """They want to be told every so many minutes."""

        return self._chosen().offer_breaks == "every"

    def lately(self) -> Lately:
        """How long they have worked, and for how long they had rested before."""

        now, there = self._clock.unix_ms(), without_breaks(self._line.stays())
        if not there:
            return Lately(0, 0)
        if is_a_break(there[-1][-1], self._here, now):
            return Lately(0, now - there[-1][-1].end)
        before = there[-1][0].start - there[-2][-1].end if len(there) > 1 else 0
        if self._rested > there[-1][0].start:
            # They have rested since, and nobody knows for how long.
            before = 0
        return Lately(self._worked_since(self._rested), before)

    async def due(self, *, deep: bool) -> bool:
        """Whether one is to be offered now. It is, for as long as this says so."""

        await self._look_back()
        wish = self._chosen()
        if wish.offer_breaks == "every":
            since = max([self._rested, *(offer.at for offer in self._offers)])
            return self._worked_since(since) >= wish.break_after_minutes * MINUTE_MS
        if wish.offer_breaks == "never":
            return False
        # Somebody who is stuck is with one thing as well. Their own word says which it is.
        is_hard = self._hard() is not None or self._looks_hard()
        enough = HARD if is_hard else TOO_LONG if deep else LONG
        return self._worked_since(self._rested) >= enough and self._may_offer()

    # -- what becomes of it ------------------------------------------------

    async def offered(self) -> None:
        """One is about to be shown. Whoever gets up without a word has taken it too, also a little
        after the card has gone."""

        now = self._clock.unix_ms()
        offer = Offer(now, until=now + 2 * TEN_MINUTES * MINUTE_MS)
        self._offers = [*self._offers[1 - _KEPT :], offer]
        await self._record.write()

    async def agreed(self) -> None:
        """They take ten minutes. It was a break once their hands have rested for five of them."""

        await self._is_open_until(self._clock.unix_ms() + TEN_MINUTES * MINUTE_MS)

    async def turned_down(self) -> None:
        """They want none. If they get up all the same, it was not because of this."""

        await self._is_open_until(0)

    async def breathed(self, seconds: float) -> None:
        """The breathing screen was open for so long."""

        if seconds >= RESTED:
            self._rested, last = self._clock.unix_ms(), self._last_open
            if last is not None:
                await self._settle(last, taken=True)
            else:
                await self._record.write()

    async def watches(self) -> None:
        """For as long as a break takes they have done nothing but watch a film. The line goes on, and
        it is a break all the same. Comes at every look as long as that lasts."""

        self._rested, last = self._clock.unix_ms(), self._last_open
        if last is not None:
            await self._settle(last, taken=True)
        elif not 0 <= self._rested - self._noted < NOTED_EVERY_MS:
            self._noted = self._rested
            await self._record.write()

    async def begin_anew(self) -> None:
        """Forget what became of them. The days stay as they are."""

        self._offers.clear()
        self._rested = 0
        await self._record.write()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while everything is erased, and then know nothing of them."""

        async with self._record.held():
            yield
            self._offers.clear()
            self._rested = 0

    async def forget_between(self, first: int, until: int) -> None:
        """Know nothing of those between these two moments. Raises if the disk cannot be written."""

        self._offers = [offer for offer in self._offers if not first <= offer.at < until]
        self._rested = 0 if first <= self._rested < until else self._rested
        await self._record.surely()

    # -- inside ------------------------------------------------------------

    @property
    def _last_open(self) -> Offer | None:
        """The last one, if it is not settled yet whether it was taken."""

        return self._offers[-1] if self._offers and self._offers[-1].until else None

    def _worked_since(self, moment: int) -> int:
        """Milliseconds of work since then, or since their last break if that was later."""

        now, there = self._clock.unix_ms(), without_breaks(self._line.stays())
        if not there or is_a_break(there[-1][-1], self._here, now):
            return 0
        return _worked(there[-1], moment, now)

    async def _is_open_until(self, moment: int) -> None:
        if self._offers:
            self._offers[-1].until = moment
            await self._record.write()

    async def _look_back(self) -> None:
        """Whether the last one was taken in the meantime."""

        now, last = self._clock.unix_ms(), self._last_open
        if last is None:
            return
        if self._is_taken(last, now):
            await self._settle(last, taken=True)
        elif now > last.until + BREAK_MS:
            await self._settle(last, taken=False)

    async def _settle(self, offer: Offer, *, taken: bool) -> None:
        offer.until, offer.taken = 0, taken
        await self._record.write()
        if taken:
            await self._was_taken()

    def _may_offer(self) -> bool:
        """One a day, wherever they are. Two hours after one that was taken there may be another, and
        whenever they say that it is hard going."""

        now, hard = self._clock.unix_ms(), self._hard()
        offers = [*self._offers, *self._offered_elsewhere(now)]
        last = max(offers, key=lambda offer: offer.at, default=None)
        if last is None or last.at < self._line.began or (hard is not None and hard > last.at):
            return True
        return last.taken and now - last.at >= AGAIN

    def _offered_elsewhere(self, now: int) -> list[Offer]:
        """Another Mac tells when it spoke, and never what it said. After such long work it may well
        have been this, and nobody wants to hear it again at the next Mac."""

        spoken = [at for at in self._line.spoke_elsewhere() if at <= now]
        stays = self._line.stays() if spoken else ()
        offers = []
        for at in spoken:
            there = without_breaks(stay for stay in stays if stay.start < at)
            if there and _worked(there[-1], 0, at) >= LONG:
                offer = Offer(at, until=at + 2 * TEN_MINUTES * MINUTE_MS)
                offer.taken = self._is_taken(offer, now)
                offers.append(offer)
        return offers

    def _is_taken(self, offer: Offer, now: int) -> bool:
        """A break began while it was open. The last one goes on until now, for somebody is back at
        this Mac and asks."""

        there = without_breaks(self._line.stays())
        back = [*((later[0].mac, later[0].start) for later in there[1:]), (self._here, now)]
        return any(
            stays[-1].end <= offer.until and at - offer.at >= BREAK_MS
            and is_a_break(stays[-1], mac, at)
            for stays, (mac, at) in zip(there, back, strict=False)
        )  # fmt: skip

    def _to_json(self) -> dict[str, Any]:
        return {"offers": [astuple(offer) for offer in self._offers], "rested": self._rested}


def _worked(stays: Iterable[Stay], since: int, until: int) -> int:
    """Milliseconds within these stays between two moments."""

    before = [Stretch(0, since)] if since <= until else []
    stays = (replace(stay, end=min(stay.end, until)) for stay in stays)
    return total(without((stay for stay in stays if stay.end > stay.start), before))


__all__ = ["BREATHING", "TEN_MINUTES", "Breaks", "Lately", "Line", "Offer"]
