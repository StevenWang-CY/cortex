"""What Cortex has said in the last four weeks, and what became of it.

Two things follow from that about what it says next. Nothing is said twice within four hours
about the same thing, also after a restart. And a reason that somebody lets pass again and again
falls silent, for longer each time, until they take it up once or want it back. For that, each
reason stands for itself.
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from typing import Any, Literal, NamedTuple

from countermand.coordinator import State

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.libs.schemas.intervention_transaction import (
    InterventionLifecycleState,
    InterventionTransaction,
)
from cortex.services.keeping.record import Record
from cortex.services.presentation.spoken import Silent, Spoken
from cortex.services.presentation.words import HOUR_MS

DAY_MS = 24 * HOUR_MS
KEPT_FOR = 28 * DAY_MS
ONCE = 4 * HOUR_MS
"""Whoever did not want help with something does not want it a little later either."""
FREE = 2
"""So many in a row somebody may let pass, and nothing follows from it."""
LONGEST = 32
"""Days. The first silence is of two, and each is twice as long as the one before."""

BREAK = "break"
"""The reason of a break that nobody had asked for. The rules have names of their own."""

Outcome = Literal["kept", "undone", "failed", "turned_down", "run_out"]
"""``failed``: it was agreed to and did not work, so nothing of it is left."""
Became = Outcome | Literal["taken_up"]
"""A break was ``taken_up`` by whoever pressed to have one."""

_FAILED = InterventionLifecycleState.FAILED
_ABANDONED: dict[str, Outcome] = {"timed_out": "run_out", "turned_down": "turned_down"}
"""Why an offer was given up that nobody had agreed to. For any other reason, somebody
paused Cortex for example, nobody has decided about it."""
_WANTED = ("user_undo", "emergency_restore", "system_cancelled")
"""The undos that somebody wanted: they pressed Undo, or took their consent back."""


def what_became_of(transaction: InterventionTransaction) -> Outcome | None:
    """How it ended, or ``None`` if it has not, or if nobody decided anything.

    Somebody who has pressed Undo has decided, however long it takes until the change
    is taken back.
    """

    match transaction.stage:
        case State.KEPT:
            return "kept"
        case State.RESTORED | State.RESTORING | State.RESTORE_FAILED:
            undo = transaction.restore_history[-1] if transaction.restore_history else None
            return "undone" if undo is not None and undo.reason in _WANTED else "failed"
        case State.FAILED:
            return "failed"
        case State.ABANDONED:
            if any(step.to_state == _FAILED for step in transaction.transitions):
                return "failed"
            return _ABANDONED.get(transaction.transitions[-1].reason)
        case _:
            return None


@dataclass(frozen=True, slots=True)
class How:
    """How it was when something was said."""

    waited: int = 0
    """Seconds, for a good moment."""
    moment: str = ""
    """What made it a good one. Empty if nobody waited for that."""
    deep: bool = False
    hard: bool = False


@dataclass(slots=True)
class _Said:
    name: str
    """Empty if a study has drawn that it stays unsaid."""
    reason: str
    """Empty if somebody asked for it."""
    at: int
    about: str
    """Only a digest. It is compared, and never read."""
    how: How
    became: str | None = None
    open: bool = True


class _Missed(NamedTuple):
    """So many in a row somebody has let pass, the last one then."""

    times: int
    last: int


class Helpfulness:
    """Remembers what was said until four weeks later, and what is open until it is over, also
    across a restart. What somebody asked for is remembered too, and counts neither for nor
    against anybody."""

    def __init__(self, store: Store, clock: Clock) -> None:
        self._clock = clock
        self._record = Record(store, "what_was_said", self._to_json)
        self._said: list[_Said] = []
        self._missed: dict[str, _Missed] = {}

    async def load(self) -> None:
        kept = await self._record.read()
        self._said = [
            _Said(**{**said, "how": How(**said["how"])}) for said in kept.get("said", ())
        ]
        self._missed = {why: _Missed(*missed) for why, missed in kept.get("missed", {}).items()}

    # -- questions ---------------------------------------------------------

    @property
    def open(self) -> Mapping[str, str]:
        """What is not over yet, each with its reason."""

        return {said.name: said.reason for said in self._said if said.open}

    def may_say(self, reason: str, about: str = "") -> bool:
        """Whether this reason is not silent, and nothing was said about just this a while ago."""

        if self._silent_until(reason) is not None:
            return False
        now, name = self._clock.unix_ms(), _digest(about)
        return not about or not any(
            said.about == name and said.reason == reason and abs(now - said.at) < ONCE
            for said in self._said
        )

    def spoken(self) -> Spoken:
        """The sum of the last four weeks. A break is not among them."""

        them = [
            said for said in self._said
            if said.name and said.reason not in ("", BREAK) and self._is_recent(said)
        ]
        return Spoken(
            times=len(them),
            taken=sum(said.became in ("kept", "undone", "failed") for said in them),
            silent=tuple(
                Silent(reason, until, missed.times)
                for reason, missed in self._missed.items()
                if (until := self._silent_until(reason)) is not None
            ),
        )

    # -- what happens ------------------------------------------------------

    async def shown(
        self, name: str, reason: str, *, about: str = "", how: How | None = None
    ) -> None:
        """It has the place on the card. ``reason`` is empty if somebody asked for it."""

        self._said.append(
            _Said(name, reason, self._clock.unix_ms(), _digest(about), how or How())
        )
        await self._record.write()

    async def left_unsaid(self, reason: str, about: str) -> None:
        """A study has drawn that nobody hears of it. The next one is as far away as if they had."""

        self._said.append(
            _Said("", reason, self._clock.unix_ms(), _digest(about), How(), open=False)
        )
        await self._record.write()

    async def ended(self, name: str, became: Became | None, *, seen: bool = True) -> None:
        """What became of it counts once, however often it is said. Nobody has let pass what
        they never saw."""

        said = next((said for said in self._said if said.open and said.name == name), None)
        if said is None:
            return
        said.open, said.became = False, became
        if said.reason and became is not None:
            if became not in ("turned_down", "run_out"):
                self._missed.pop(said.reason, None)
            elif seen or became == "turned_down":
                times = self._missed.get(said.reason, _Missed(0, 0)).times + 1
                self._missed[said.reason] = _Missed(times, self._clock.unix_ms())
        await self._record.write()

    async def speak_again(self, reason: str) -> None:
        """Somebody wants to hear about this again, and it begins anew."""

        if self._missed.pop(reason, None) is not None:
            await self._record.write()

    async def begin_anew(self) -> None:
        """Nothing is silent any more, and nobody knows how it was for them when it was said."""

        self._missed.clear()
        for said in self._said:
            said.how = How(said.how.waited, said.how.moment)
        await self._record.write()

    async def tidy(self) -> None:
        """Let go of what was said too long ago to count. Comes once a day, when it is sure which
        day that is."""

        kept = [said for said in self._said if said.open or self._is_recent(said)]
        if len(kept) < len(self._said):
            self._said = kept
            await self._record.write()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while everything is erased, and then know nothing of them."""

        async with self._record.held():
            yield
            self._said, self._missed = [], {}

    # -- inside ------------------------------------------------------------

    def _is_recent(self, said: _Said) -> bool:
        """It belongs to the last four weeks."""

        return abs(self._clock.unix_ms() - said.at) < KEPT_FOR

    def _silent_until(self, reason: str) -> int | None:
        missed = self._missed.get(reason)
        if missed is None or missed.times <= FREE:
            return None
        lasts = min(2 ** (missed.times - FREE), LONGEST) * DAY_MS
        # A clock that was set back since then makes no silence longer than it was to be.
        return missed.last + lasts if abs(self._clock.unix_ms() - missed.last) < lasts else None

    def _to_json(self) -> dict[str, Any]:
        return {
            "said": [asdict(said) for said in self._said],
            "missed": {reason: list(missed) for reason, missed in self._missed.items()},
        }


def _digest(about: str) -> str:
    return hashlib.sha256(about.encode()).hexdigest()[:16] if about else ""


__all__ = ["BREAK", "Became", "Helpfulness", "How", "Outcome", "what_became_of"]
