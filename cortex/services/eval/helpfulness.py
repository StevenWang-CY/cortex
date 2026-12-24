"""What Cortex has said in the last four weeks, and what became of it.

Two things follow from that about what it says next. Nothing is said twice within four hours
about the same thing, also after a restart. And a reason that somebody lets pass again and again
falls silent, for longer each time, until they take it up once or want it back. For that, each
reason stands for itself. No reason is ever silent for any other cause.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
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
from cortex.services.presentation.request import Fate
from cortex.services.presentation.spoken import Silent, Spoken
from cortex.services.presentation.words import HOUR_MS
from cortex.storage.key_value_store import SAID

DAY_MS = 24 * HOUR_MS
KEPT_FOR = 28 * DAY_MS
ONCE = 4 * HOUR_MS
"""Whoever did not want help with something does not want it a little later either."""
FREE = 2
"""So many in a row somebody may let pass, and nothing follows from it."""
LONGEST = 32
"""Days. The first silence is of two, and each is twice as long as the one before."""

BREAK = "break"
"""The reason of a break. The rules have names of their own."""

Outcome = Literal["kept", "undone", "failed", "turned_down", "run_out"]
"""``failed``: it was agreed to and did not work, so nothing of it is left."""
Became = Outcome | Literal["taken_up"]
"""A break was ``taken_up`` by whoever has had one, with a press or without."""

_TAKEN_UP: frozenset[str | None] = frozenset({"kept", "undone", "failed", "taken_up"})
"""Somebody wanted it, whatever they think of it now."""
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
class _Remark:
    """Something that Cortex has said."""

    name: str
    """Empty if a study has drawn that it stays unsaid."""
    reason: str
    """Empty if somebody has opened something themselves."""
    at: int
    about: str
    """Only a digest. It is compared, and never read."""
    how: How
    asked_for: bool = False
    """They want to be told so after so many minutes. Nobody lets that pass, and it goes on."""
    asked: str = ""
    """The request to Claude about it, by its name in the list of what went."""
    by_claude: bool = False
    """What came of that was on the card. Otherwise the rule had written it."""
    became: str | None = None
    """``None`` as long as nobody has decided anything about it."""
    open: bool = True
    """It has not come to its end yet. What was done can still be taken back."""


class _Missed(NamedTuple):
    """So many in a row somebody has let pass, the last one then."""

    times: int
    last: int


class Helpfulness:
    """Remembers what was said until four weeks later, and what is open until it is over, also
    across a restart. ``digest`` makes a name of a path or a goal that tells nothing to anybody
    without the key."""

    def __init__(self, store: Store, clock: Clock, digest: Callable[[str], str]) -> None:
        self._clock = clock
        self._digest = digest
        self._record = Record(store, SAID, self._to_json)
        self._spoken: list[_Remark] = []
        self._missed: dict[str, _Missed] = {}

    async def load(self) -> None:
        kept = await self._record.read()
        self._spoken = [
            _Remark(**{**one, "how": How(**one["how"])}) for one in kept.get("said", ())
        ]
        self._missed = {why: _Missed(*missed) for why, missed in kept.get("missed", {}).items()}

    # -- questions ---------------------------------------------------------

    @property
    def open(self) -> Mapping[str, str]:
        """What is not over yet, each with its reason."""

        return {one.name: one.reason for one in self._spoken if one.open}

    def may_say(self, reason: str, about: str = "") -> bool:
        """Whether this reason is not silent, and nothing was said about just this a while ago."""

        if self._silent_until(reason) is not None:
            return False
        now, name = self._clock.unix_ms(), self._digest(about)
        return not about or not any(
            one.about == name and one.reason == reason and abs(now - one.at) < ONCE
            for one in self._spoken
        )

    def spoken(self) -> Spoken:
        """The sum of the last four weeks: as many as there are rings on the line at this Mac."""

        them = [one for one in self._spoken if one.name and one.reason and self._is_recent(one)]
        return Spoken(
            times=len(them), taken=sum(one.became in _TAKEN_UP for one in them),
            silent=tuple(
                Silent(reason, until)
                for reason in self._missed
                if (until := self._silent_until(reason)) is not None
            ),
        )  # fmt: skip

    def fate(self, request: str) -> Fate | None:
        """What became of the suggestion about which Claude was asked like this."""

        asked = (one for one in reversed(self._spoken) if one.asked == request)
        one = next(asked, None) if request else None
        return None if one is None else Fate(one.by_claude, one.became, one.open)

    # -- what happens ------------------------------------------------------

    async def shown(
        self,
        name: str,
        reason: str,
        *,
        about: str = "",
        how: How | None = None,
        asked_for: bool = False,
        asked: str = "",
        by_claude: bool = False,
    ) -> None:
        """It is about to have the place on the card."""

        self._spoken.append(
            _Remark(
                name, reason, self._clock.unix_ms(), self._digest(about) if about else "",
                how or How(), asked_for, asked, by_claude,
            )
        )
        await self._record.write()

    async def written_by_claude(self, name: str, request: str) -> None:
        """Somebody has asked Claude about it, and the answer has taken its place."""

        for one in self._spoken:
            if one.name == name:
                one.asked, one.by_claude = request, True
        await self._record.write()

    async def agreed(self, name: str) -> None:
        """They have pressed its button. That stays so, whatever comes of it later."""

        for one in self._spoken:
            if one.open and one.name == name:
                one.became = "kept"
        await self._record.write()

    async def left_unsaid(self, reason: str, about: str) -> None:
        """A study has drawn that nobody hears of it. The next one is as far away as if they had."""

        self._spoken.append(
            _Remark("", reason, self._clock.unix_ms(), self._digest(about), How(), open=False)
        )
        await self._record.write()

    async def ended(self, name: str, became: Became | None, *, seen: bool = True) -> None:
        """What became of it counts once, however often it is said. Nobody has let pass what
        they never saw."""

        one = next((one for one in self._spoken if one.open and one.name == name), None)
        if one is None:
            return
        one.open, one.became = False, became
        if one.reason and became in _TAKEN_UP:
            self._missed.pop(one.reason, None)
        elif one.reason and became is not None and not one.asked_for:
            if seen or became == "turned_down":
                times = self._missed.get(one.reason, _Missed(0, 0)).times + 1
                self._missed[one.reason] = _Missed(times, self._clock.unix_ms())
        await self._record.write()

    async def taken_up(self, reason: str) -> None:
        """They did what was said last about this, without a press."""

        one = next((one for one in reversed(self._spoken) if one.reason == reason), None)
        if one is not None:
            one.became = "taken_up"
        self._missed.pop(reason, None)
        await self._record.write()

    async def speak_again(self, reason: str) -> None:
        """Somebody wants to hear about this again, and it begins anew."""

        if self._missed.pop(reason, None) is not None:
            await self._record.write()

    async def begin_anew(self) -> None:
        """Nothing is silent any more, and nobody knows how it was for them when it was said."""

        self._missed.clear()
        for one in self._spoken:
            one.how = How(one.how.waited, one.how.moment)
        await self._record.write()

    async def tidy(self) -> None:
        """Let go of what was said too long ago to count. Comes once a day, when it is sure which
        day that is."""

        kept = [one for one in self._spoken if one.open or self._is_recent(one)]
        if len(kept) < len(self._spoken):
            self._spoken = kept
            await self._record.write()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while everything is erased, and then know nothing of them."""

        async with self._record.held():
            yield
            self._spoken, self._missed = [], {}

    async def forget_between(self, first: int, until: int) -> None:
        """Know nothing of what was said between these two moments, and of no silence that began
        then. Raises if the disk cannot be written."""

        self._spoken = [one for one in self._spoken if not first <= one.at < until]
        self._missed = {
            reason: missed for reason, missed in self._missed.items()
            if not first <= missed.last < until
        }  # fmt: skip
        await self._record.surely()

    # -- inside ------------------------------------------------------------

    def _is_recent(self, one: _Remark) -> bool:
        """It belongs to the last four weeks."""

        return abs(self._clock.unix_ms() - one.at) < KEPT_FOR

    def _silent_until(self, reason: str) -> int | None:
        missed = self._missed.get(reason)
        if missed is None or missed.times <= FREE:
            return None
        lasts = min(2 ** (missed.times - FREE), LONGEST) * DAY_MS
        # A clock that was set back since then makes no silence longer than it was to be.
        return missed.last + lasts if abs(self._clock.unix_ms() - missed.last) < lasts else None

    def _to_json(self) -> dict[str, Any]:
        return {
            "said": [asdict(one) for one in self._spoken],
            "missed": {reason: list(missed) for reason, missed in self._missed.items()},
        }


__all__ = ["BREAK", "Became", "Helpfulness", "How", "Outcome", "what_became_of"]
