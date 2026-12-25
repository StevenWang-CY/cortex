"""The daemon's transactions in SQLite.

Each transaction is one row that holds the whole record as canonical JSON, with a digest of
that text. What Cortex searches for stands beside it in columns. A row that somebody has
edited, or that was written in part, is not believed. It is set aside and stays where it is,
and all the others go on.

What is compared is the text that was stored, not the text this version would write. So a
field that was added later with a default does no harm to older rows.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from collections.abc import Collection, Mapping
from types import MappingProxyType
from typing import Any

from pydantic import ValidationError

from cortex.libs.schemas.intervention_transaction import (
    InterventionTransaction,
    InterventionTransactionJournal,
)
from cortex.storage.database import SQLiteDatabase

logger = logging.getLogger(__name__)


class SQLiteInterventionTransactionStore:
    """``InterventionTransactionStore`` on the shared database."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._database = database

    async def load(self) -> InterventionTransactionJournal:
        await self._database.start()
        transactions, set_aside = await self._database.read(_read_all)
        return InterventionTransactionJournal(transactions=transactions, set_aside=set_aside)

    async def commit(
        self,
        changed: Collection[InterventionTransaction],
        forgotten: Collection[str] = (),
        *,
        firm: bool = False,
    ) -> None:
        # Spelled out before the database is asked to wait for it.
        rows = [_columns(item.model_dump(mode="json")) for item in changed]

        def write(connection: sqlite3.Connection) -> None:
            for row in rows:
                connection.execute(_WRITE, row)
            connection.executemany(
                "DELETE FROM intervention_transactions WHERE intervention_id=?",
                [(name,) for name in forgotten],
            )

        await self._database.transaction(write, firm=firm)


# -- one row ------------------------------------------------------------------


def _columns(stored: Mapping[str, Any]) -> dict[str, object]:
    """The row of a transaction as it is stored."""

    text = _canonical_json(stored)
    return {
        "intervention_id": stored["intervention_id"],
        "manifest_sha256": stored["manifest"]["manifest_sha256"],
        "lifecycle_state": stored["state"],
        "revision": stored["revision"],
        "created_at_unix_ms": stored["created_at_unix_ms"],
        "updated_at_unix_ms": stored["updated_at_unix_ms"],
        "aggregate_json": text,
        "aggregate_sha256": _sha256(text),
    }


_WRITE = """
INSERT INTO intervention_transactions(
    intervention_id, manifest_sha256, lifecycle_state, revision, created_at_unix_ms,
    updated_at_unix_ms, aggregate_json, aggregate_sha256
) VALUES (
    :intervention_id, :manifest_sha256, :lifecycle_state, :revision, :created_at_unix_ms,
    :updated_at_unix_ms, :aggregate_json, :aggregate_sha256
) ON CONFLICT(intervention_id) DO UPDATE SET
    manifest_sha256=excluded.manifest_sha256, lifecycle_state=excluded.lifecycle_state,
    revision=excluded.revision, created_at_unix_ms=excluded.created_at_unix_ms,
    updated_at_unix_ms=excluded.updated_at_unix_ms, aggregate_json=excluded.aggregate_json,
    aggregate_sha256=excluded.aggregate_sha256
"""

_IN_EVERY_VERSION: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "authorizations": frozenset({"authorization", "state", "consumed_at_unix_ms"}),
        "receipts": frozenset(
            {"receipt_id", "authorization_id", "action_id", "phase", "attempt"}
            | {"idempotency_key", "status", "verification", "ended_at_unix_ms"}
        ),
        "transitions": frozenset({"from_state", "to_state", "reason", "at_unix_ms"}),
        "dispatch_history": frozenset({"command_id", "bound_at_unix_ms"}),
        "restore_history": frozenset({"restore_id", "reason", "requested_at_unix_ms"}),
        "consent_evidence_receipt_ids": frozenset(),
    }
)
"""The parts of a record, and what every version has written of each. Some of it has a default,
so a record without it would pass for one in which nothing was done."""


# -- reading ------------------------------------------------------------------


def _read_all(connection: sqlite3.Connection) -> tuple[dict[str, InterventionTransaction], int]:
    """All transactions that can be believed, and how many cannot."""

    believed: dict[str, InterventionTransaction] = {}
    set_aside = 0
    for row in connection.execute(
        "SELECT * FROM intervention_transactions ORDER BY created_at_unix_ms, intervention_id"
    ):
        name = str(row["intervention_id"])
        try:
            believed[name] = _read(row)
        except (LookupError, TypeError, ValueError) as exc:
            set_aside += 1
            logger.error("A stored suggestion is set aside: %s: %s", name, exc)
    return believed, set_aside


def _read(row: sqlite3.Row) -> InterventionTransaction:
    """Read one row. Raises if it is not what was written.

    What stands beside the text is worked out again from the text and compared.
    """

    text = str(row["aggregate_json"])
    try:
        item = InterventionTransaction.model_validate_json(text)
    except ValidationError as exc:
        # What it says in full would put the person's own words into a log.
        raise ValueError(f"its record has {exc.error_count()} errors") from None
    stored = json.loads(text)
    if any(row[column] != value for column, value in _columns(stored).items()):
        raise ValueError("the row does not match its record")
    for part, names in _IN_EVERY_VERSION.items():
        if any(names and not names <= entry.keys() for entry in stored[part]):
            raise ValueError(f"something is missing in its {part}")
    return item


# -- small things -------------------------------------------------------------


def _canonical_json(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


__all__ = ["SQLiteInterventionTransactionStore"]
