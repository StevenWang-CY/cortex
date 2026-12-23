"""Where the coordinator keeps its transactions: in SQLite, or in memory."""

from __future__ import annotations

from collections.abc import Collection

from cortex.libs.schemas.intervention_transaction import (
    InterventionTransaction,
    InterventionTransactionJournal,
)
from cortex.storage.intervention_store import SQLiteInterventionTransactionStore


class InMemoryInterventionTransactionStore:
    """For tests, and for a daemon without a disk. It keeps text, as a disk does."""

    def __init__(self) -> None:
        self._rows: dict[str, str] = {}

    async def load(self) -> InterventionTransactionJournal:
        return InterventionTransactionJournal(
            transactions={
                name: InterventionTransaction.model_validate_json(text)
                for name, text in self._rows.items()
            }
        )

    async def commit(
        self,
        changed: Collection[InterventionTransaction],
        forgotten: Collection[str] = (),
        *,
        firm: bool = False,
    ) -> None:
        written = {item.intervention_id: item.model_dump_json() for item in changed}
        self._rows.update(written)
        for name in forgotten:
            self._rows.pop(name, None)


__all__ = ["InMemoryInterventionTransactionStore", "SQLiteInterventionTransactionStore"]
