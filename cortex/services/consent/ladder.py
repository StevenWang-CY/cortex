"""What a person lets Cortex do on this Mac, and what they have taken back.

A press is consent to exactly what the button says. Kept in here is what goes beyond one
press: which kinds of change may be offered at all, and when consent was withdrawn, for
one kind or for everything.

The revision counts what has changed here, and every permission says under which one it
was given. A withdrawal with a higher number voids it, wherever it is. Whoever withdraws
need tell nobody. The coordinator reads the withdrawals by itself, and takes back what was
changed without consent and could still be undone at that moment.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol

from countermand.coordinator import LET_GO_AFTER_MS

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.services.consent.policy import KINDS, ConsentPolicy
from cortex.storage.database import StorageCorruptionError, StorageError

logger = logging.getLogger(__name__)

EVERYTHING = "*"
"""The scope of a withdrawal that spares nothing."""

_KEY = "consent_ladder_state"
_DAMAGED = (StorageCorruptionError, AttributeError, LookupError, TypeError, ValueError)
"""What reading it raises if it is not what was written, or if no version up to this one
could have written it."""


class ConsentStore(Protocol):
    """Where consent is kept."""

    async def get_json(self, key: str) -> dict[str, Any] | None: ...

    async def set_json(self, key: str, value: dict[str, Any]) -> None: ...


@dataclass(frozen=True, slots=True)
class Withdrawal:
    """Consent was taken back, for one kind of change or for ``EVERYTHING``."""

    scope: str
    revision: int
    at: int
    """When it was made here, or heard of, in milliseconds on a clock that nobody can set
    and that goes on while the Mac sleeps."""
    name: str = ""
    """What it is called on the Mac it comes from. Empty if that is this one."""


@dataclass(frozen=True, slots=True)
class Withdrawals:
    """What there is no consent for at one moment."""

    switched_off: frozenset[str] = frozenset()
    """The kinds of change that may not be offered here."""
    made: tuple[Withdrawal, ...] = ()
    now: int = 0
    """The moment, on the clock of the withdrawals."""

    @property
    def minimum(self) -> int:
        """No permission given under an earlier revision is good any more."""

        return max((one.revision for one in self.made), default=0)

    def since(self, kind: str, revision: int, *, ago: int = 0) -> bool:
        """Whether consent for this kind of change was withdrawn after ``revision``, and at
        least so many milliseconds ago."""

        return any(
            one.scope in (kind, EVERYTHING)
            and one.revision > revision
            and max(0, self.now - one.at) >= ago
            for one in self.made
        )


class ConsentLadder:
    """Keeps consent, one question at a time.

    ``policy`` is shared with whoever writes suggestions, so that nobody offers what is
    switched off.
    """

    def __init__(
        self,
        policy: ConsentPolicy | None = None,
        store: ConsentStore | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._policy = policy or ConsentPolicy()
        self._store = store
        self._clock = clock or SYSTEM_CLOCK
        self._lock = asyncio.Lock()
        self._loaded = False
        self._unsaved = False
        """Something has changed that is not stored yet."""
        self._revision = 0
        self._withdrawn: dict[int, Withdrawal] = {}
        """By revision. Every withdrawal has one of its own."""
        self._erased = 0
        """What is not newer than this revision was erased, and is never stored again."""

    # -- questions ---------------------------------------------------------

    async def kinds(self) -> dict[str, bool]:
        """Every kind of change there is, and whether it may be offered here."""

        async with self._ready():
            return {kind: self._policy.allows(kind) for kind in KINDS}

    async def revision(self) -> int:
        async with self._ready():
            return self._revision

    async def withdrawals(self) -> Withdrawals:
        async with self._ready():
            return Withdrawals(
                self._policy.switched_off, tuple(self._withdrawn.values()), self._now()
            )

    async def minimum_consent_revision(self) -> int:
        """What participants are told, so that they refuse older permissions."""

        return (await self.withdrawals()).minimum

    @asynccontextmanager
    async def held(self) -> AsyncIterator[tuple[ConsentPolicy, int]]:
        """What is allowed, under which revision, and nothing of it changes meanwhile.

        Whoever writes a permission down does it in here. Consent can then be withdrawn
        before the decision or after the permission is on the disk, never in between.
        """

        async with self._ready():
            yield self._policy, self._revision

    # -- changes -----------------------------------------------------------

    async def switch(self, kind: str, *, on: bool) -> None:
        """Say whether this kind of change may be offered here. ``off`` also withdraws.

        Like every change in here it holds at once. An error says that it is not stored
        yet. Whoever asks next, for whatever reason, has it stored first.
        """

        if kind not in KINDS:
            raise ValueError(f"there is no such kind of change: {kind}")
        async with self._ready():
            if (kind not in self._policy.switched_off) is not on:
                if on:
                    self._policy.switched_off -= {kind}
                    self._count()
                else:
                    self._policy.switched_off |= {kind}
                    self._withdraw(kind)
            await self._save()

    async def withdraw(self, scope: str = EVERYTHING) -> None:
        """Take back what was agreed to so far, for one kind of change or for all."""

        async with self._ready():
            self._withdraw(scope)
            await self._save()

    async def apply_remote_revocation(self, scope: str, name: str) -> bool:
        """Withdraw consent because the person did so on another Mac.

        ``scope`` is a kind of change, or ``EVERYTHING``. Such news comes late, twice and
        in any order, and no clock says which is the older one. So every withdrawal has a
        name, and counts once. Returns whether it was news here. After an error it has to
        be brought again, because this process may end before it is stored.
        """

        async with self._ready():
            known = {(one.scope, one.name) for one in self._withdrawn.values()}
            if (scope, name) not in known:
                self._withdraw(scope, name)
            await self._save()
            return (scope, name) not in known

    async def go_on_from(self, revision: int) -> None:
        """A permission is known that was given under this revision.

        If the numbers here are lower, they were lost with what was erased or damaged.
        What is withdrawn from now on has to come after that permission.
        """

        async with self._ready():
            self._revision = max(self._revision, revision)

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while somebody erases what is stored.

        However that ends, afterwards the disk is read again. If nothing is there any more,
        this Mac has what a new user has. Forgotten consent is not withdrawn consent, and
        what was withdrawn a moment ago is still known here, because it may still have to
        be taken back. But nothing of it is ever stored again.
        """

        async with self._ready():
            await self._save()
            self._loaded = False
            yield

    # -- inside the lock ---------------------------------------------------

    @asynccontextmanager
    async def _ready(self) -> AsyncIterator[None]:
        """One at a time, never before what is stored has been read, and not before what
        could not be stored earlier has been tried again.

        If it cannot be read now, the question fails instead of being answered with what a
        new user would get. If it is damaged, nobody will ever know what was switched off.
        So everything is, until the person says otherwise.
        """

        async with self._lock:
            if not self._loaded:
                try:
                    self._take_up(None if self._store is None else await self._store.get_json(_KEY))
                except _DAMAGED as error:
                    logger.error(
                        "Consent is not believed, so nothing is offered: %s", type(error).__name__
                    )
                    self._policy.switched_off = frozenset(KINDS)
                self._loaded = True
            try:
                await self._save()
            except (OSError, StorageError) as error:
                logger.warning("Consent is still not stored: %s", error)
            yield

    def _take_up(self, stored: Mapping[str, Any] | None) -> None:
        if stored is None:
            self._policy.switched_off, self._erased = frozenset(), self._revision
            return
        now, wall = self._now(), self._clock.unix_ms()
        # How long ago that was, only the wall clock can tell. A date that lies in the
        # future was written while it was wrong, and counts as long past.
        withdrawn = {
            revision: Withdrawal(scope, revision, now - abs(wall - date), name)
            for scope, name, revision, date in stored.get("withdrawn", ())
        }
        off = frozenset(stored["switched_off"] if "switched_off" in stored else _out_of_reach(stored))
        self._revision = max(self._revision, stored.get("revision", 0), *withdrawn)
        self._withdrawn = withdrawn | self._withdrawn
        self._policy.switched_off = off

    def _count(self) -> int:
        """From here on there is a newer consent."""

        self._revision += 1
        self._unsaved = True
        return self._revision

    def _withdraw(self, scope: str, name: str = "") -> None:
        now, revision = self._now(), self._count()
        # A name may come again at any time. One without is forgotten when participants
        # could not take anything back any more because of it.
        self._withdrawn = {
            number: one
            for number, one in self._withdrawn.items()
            if one.name or now - one.at <= LET_GO_AFTER_MS
        }
        self._withdrawn[revision] = Withdrawal(scope, revision, now, name)

    async def _save(self) -> None:
        """Store what has changed, if anything has. After an error it is still to be done."""

        if self._unsaved and self._store is not None:
            began = self._clock.unix_ms() - self._now()
            await self._store.set_json(
                _KEY,
                {
                    "switched_off": sorted(self._policy.switched_off),
                    "revision": self._revision,
                    "withdrawn": [
                        [one.scope, one.name, one.revision, began + one.at]
                        for one in self._withdrawn.values()
                        if one.revision > self._erased
                    ],
                },
            )
        self._unsaved = False

    def _now(self) -> int:
        return self._clock.continuous_ns() // 1_000_000


def _out_of_reach(stored: Mapping[str, Any]) -> frozenset[str]:
    """What nobody could agree to in versions up to 0.6.

    They had a level for every kind of change, and a limit for all of them. An update is
    no reason to allow more.
    """

    policy = stored.get("policy", stored)
    needed, limit = {**KINDS, **policy.get("levels", {})}, policy.get("global_max", 3)
    return frozenset(kind for kind in KINDS if needed[kind] > limit)


__all__ = ["EVERYTHING", "ConsentLadder", "ConsentStore", "Withdrawal", "Withdrawals"]
