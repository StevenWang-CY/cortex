"""What became of the suggestions of each rule, counted for Diagnostics.

The numbers are read out of the journal once a suggestion is over. They show which
rules are worth an interruption, and decide nothing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any, Literal, Protocol, get_args

from countermand.coordinator import State

from cortex.libs.schemas.intervention_transaction import (
    InterventionLifecycleState,
    InterventionTransaction,
)

KEY = "suggestions_by_rule"

Outcome = Literal["kept", "undone", "failed", "turned_down", "run_out"]
"""``failed``: it was agreed to and did not work, so nothing of it is left."""
OUTCOMES: tuple[Outcome, ...] = get_args(Outcome)

_FAILED = InterventionLifecycleState.FAILED
_ABANDONED: dict[str, Outcome] = {"timed_out": "run_out", "turned_down": "turned_down"}
"""Why an offer was given up that nobody had agreed to. For any other reason, somebody
paused Cortex for example, nobody has decided about it."""
_WANTED = ("user_undo", "emergency_restore", "system_cancelled")
"""The undos that somebody wanted: they pressed Undo, or took their consent back."""


class Store(Protocol):
    async def get_json(self, key: str) -> dict[str, Any] | None: ...
    async def set_json(self, key: str, value: dict[str, Any]) -> None: ...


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


class Helpfulness:
    """Remembers which suggestion came from which rule until it is over, also across a
    restart. What somebody asked for comes from none. It is remembered too, and counts
    neither for nor against anybody."""

    def __init__(self, store: Store) -> None:
        self._store = store
        self._open: dict[str, str] = {}
        self._counts: dict[str, dict[str, int]] = {}

    async def load(self) -> None:
        kept = await self._store.get_json(KEY) or {}
        self._open = {str(name): str(rule) for name, rule in kept.get("open", {}).items()}
        self._counts = {
            str(rule): {str(what): int(number) for what, number in counts.items()}
            for rule, counts in kept.get("counts", {}).items()
        }

    @property
    def open(self) -> Mapping[str, str]:
        """The suggestions whose end has not been counted, each with its rule."""

        return self._open

    async def shown(self, suggestion: str, rule: str) -> None:
        """It has the place on the card. ``rule`` is empty if somebody asked for it."""

        self._open[suggestion] = rule
        self._add(rule, "shown")
        await self._keep()

    async def ended(self, suggestion: str, outcome: Outcome | None) -> None:
        """Count it once, however often it is said."""

        rule = self._open.pop(suggestion, None)
        if rule is None:
            return
        if outcome is not None:
            self._add(rule, outcome)
        await self._keep()

    def summary(self) -> dict[str, dict[str, int]]:
        """For each rule how many were shown and done, and what became of them."""

        return {
            rule: {
                "shown": counts.get("shown", 0),
                "done": counts.get("kept", 0) + counts.get("undone", 0),
                **{outcome: counts.get(outcome, 0) for outcome in OUTCOMES},
            }
            for rule, counts in sorted(self._counts.items())
        }

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Know nothing of them once everything else is erased."""

        yield
        self._open, self._counts = {}, {}

    def _add(self, rule: str, what: str) -> None:
        if not rule:
            return
        counts = self._counts.setdefault(rule, {})
        counts[what] = counts.get(what, 0) + 1

    async def _keep(self) -> None:
        await self._store.set_json(KEY, {"open": self._open, "counts": self._counts})
