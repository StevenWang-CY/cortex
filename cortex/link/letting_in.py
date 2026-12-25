"""How another Mac comes into a link, as the one that lets it in goes about it.

The person has said yes to it, and :mod:`cortex.link.meeting` has a way to hand it something. First it is
put on the list of those who belong, then it gets its keys, and only a Mac that has them on its own disk
counts. If it is gone by then, it goes from the list again: it does not know that it belongs, and would
never come.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Any, Final

from cortex.application.clock import Clock
from cortex.link.connection import Patience
from cortex.link.driver import Driver, Shut, Surroundings
from cortex.link.shared import Shared
from cortex.link.stamps import Instant
from cortex.link.vault import Keys
from cortex.storage.database import StorageError

if TYPE_CHECKING:
    from cortex.link.meeting import Admission, Arrival
    from cortex.link.node import Node

LETTING_IN_WITHIN: Final = 12.0
"""Seconds. Whoever has pressed something waits for twenty, so the reason has to come before."""
_TAKEN_BACK_WITHIN: Final = 5.0

HandOver = Callable[["Admission"], Awaitable[bool]]


class NotLetIn(Exception):
    """The other Mac does not belong now, and nothing has changed. ``why`` is a word of the relay,
    or of the way there, or nothing. ``gone``: it has not waited for its keys."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


async def let_into(
    driver: Driver, arrival: Arrival, relay: str, door: str, hand_over: HandOver,
    *, tell_its_name: Callable[[], Awaitable[object]],
) -> None:  # fmt: skip
    """One more in the link that there is. Raises :class:`NotLetIn`."""

    mac = arrival.card.mac
    admission = await _add(driver, arrival, relay, door)
    await tell_its_name()
    if not await _has_it(driver, mac, hand_over(admission)):
        driver.need_not_be_told.add(mac)
        await driver.do(lambda node, _: node.unlink(mac))
        raise NotLetIn("gone")


async def found(
    arrival: Arrival, relay: str, door: str, hand_over: HandOver,
    *, clock: Clock, now: Callable[[], Instant], patience: Callable[[], Patience],
) -> tuple[str, Keys, Admission]:  # fmt: skip
    """Begin a link of two. Returns what it is called, and what this Mac needs to take part in it.

    Until the other Mac has its keys the new link is known to the relay and to this process, and stands
    on no disk. So if it is gone by then, nothing has changed here, and :class:`NotLetIn` is raised. If
    this process ends in the moment after that, the other Mac waits for nobody, and is let in once more.
    """

    from cortex.link.envelope import Identity, Keyring, new_id
    from cortex.link.node import Node
    from cortex.link.roster import found as founded_by

    keys, space = Keys(Identity.create(), Keyring.create()), new_id()
    shelf = _InMemory({"roster": [founded_by(keys.identity)]})

    async def build() -> Node:
        return Node(
            space=space, audience=relay, identity=keys.identity, keyring=keys.keyring,
            kept=shelf.records, now=now(), limits={}, speaks=False,
        )  # fmt: skip

    async def nobody_listens() -> None: ...

    driver = Driver(
        relay, space, shelf, clock,
        # For this link nobody is at this Mac yet. So it asks for nothing.
        Surroundings(
            idle=lambda: None, paused=lambda: False, door=lambda: door, build=build,
            speaks=lambda: (False, False),
        ),
        state=Shared(), turn=asyncio.Lock(), tell=lambda news: None, told=nobody_listens,
        changed=lambda: None, patience=patience,
    )  # fmt: skip
    goes_on = asyncio.create_task(driver.run(), name="cortex-link-founds")
    try:
        admission = await _add(driver, arrival, relay, door)
        if not await _has_it(driver, arrival.card.mac, hand_over(admission)):
            await _take_back(driver, arrival.card.mac)
            raise NotLetIn("gone")
    finally:
        driver.stop()
        await goes_on
    return space, keys, admission


def another_name(name: str, taken: set[str]) -> str:
    """So that nobody has two Macs of one name: ``Mac Studio 2``."""

    known = {other.casefold() for other in taken}
    names = [name, *(f"{name} {number}" for number in range(2, len(taken) + 3))]
    return next(each for each in names if each.casefold() not in known)


class _InMemory:
    """Where the records of a link stand that is not certain yet."""

    def __init__(self, records: Mapping[str, Any]) -> None:
        self.records = dict(records)

    async def keep(self, records: Mapping[str, Any]) -> None:
        self.records |= records
        self.records = {name: record for name, record in self.records.items() if record is not None}


async def _add(driver: Driver, arrival: Arrival, relay: str, door: str) -> Admission:
    """Put another Mac on the list of those who belong. Raises :class:`NotLetIn`."""

    from cortex.link.meeting import Admission

    card = arrival.card
    driver.refused.pop(card.mac, None)
    driver.unreached = ""
    try:
        async with asyncio.timeout(LETTING_IN_WITHIN):
            driver.dial_now()
            await driver.until(lambda node: driver.is_up or bool(driver.unreached))
            if not driver.is_up:
                raise NotLetIn(driver.unreached)
            await driver.do(lambda node, _: node.link(card))
            await driver.until(
                lambda node: card.mac in node.macs or card.mac in driver.refused or not driver.is_up
            )
    except (TimeoutError, Shut, StorageError) as error:
        raise NotLetIn(driver.unreached) from error
    node = driver.node
    if node is None or card.mac not in node.macs:
        raise NotLetIn(driver.refused.get(card.mac, driver.unreached))
    return Admission(node.space, relay, door, node.keyring, node.roster)


async def _has_it(driver: Driver, mac: str, handing: Awaitable[bool]) -> bool:
    """Whether the other Mac got what it needs. The relay says only if it did not, so to be certain of
    that takes a moment. But a Mac that comes into the link has its keys on its disk."""

    handed = asyncio.ensure_future(handing)
    comes = asyncio.ensure_future(driver.until(lambda node: mac in node.here))
    try:
        await asyncio.wait({handed, comes}, return_when=asyncio.FIRST_COMPLETED)
        return (comes.done() and comes.exception() is None) or await handed
    finally:
        for waiting in (handed, comes):
            waiting.cancel()
        await asyncio.gather(handed, comes, return_exceptions=True)


async def _take_back(driver: Driver, mac: str) -> None:
    """Nothing comes of this link. The relay may forget it, and if it cannot be reached now it keeps
    two statements that mean nothing to anybody."""

    with contextlib.suppress(Shut, StorageError, TimeoutError):
        async with asyncio.timeout(_TAKEN_BACK_WITHIN):
            await driver.do(lambda node, _: node.unlink(mac))
            await driver.until(lambda node: len(node.macs) == 1)
            await driver.do(lambda node, now: node.leave(now))
            await driver.has_left.wait()


__all__ = ["LETTING_IN_WITHIN", "HandOver", "NotLetIn", "another_name", "found", "let_into"]
