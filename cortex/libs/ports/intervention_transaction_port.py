"""Where the daemon keeps its transactions."""

from __future__ import annotations

from collections.abc import Collection
from typing import Protocol, runtime_checkable

from cortex.libs.schemas.intervention_transaction import (
    InterventionTransaction,
    InterventionTransactionJournal,
)


@runtime_checkable
class InterventionTransactionStore(Protocol):
    """Keeps every transaction until it is told to forget it."""

    async def load(self) -> InterventionTransactionJournal:
        """Everything there is, as objects that belong to the caller.

        What is not what was written is left out and counted, and is no reason to raise.
        """
        ...

    async def commit(
        self,
        changed: Collection[InterventionTransaction],
        forgotten: Collection[str] = (),
        *,
        firm: bool = False,
    ) -> None:
        """Write these and then forget those, all of it or nothing.

        ``firm`` is for what must survive a power cut in the very next moment,
        because the caller is about to do something outside that no rollback
        would undo. After an exception nobody knows whether it was written, and
        the caller has to load again.
        """
        ...


__all__ = ["InterventionTransactionStore"]
