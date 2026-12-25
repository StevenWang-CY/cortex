"""One row for each session: when it was, and how much there was of everything.

The rest of it is in a file of its own, for people. The row is what Cortex searches.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import UTC, datetime

from cortex.libs.schemas.session_report import SessionReport


def write_session(connection: sqlite3.Connection, report: SessionReport) -> None:
    """Write the row of this session, in place of an earlier one."""

    began = _unix_ms(report.start_time)
    columns = {
        "session_id": report.session_id,
        "schema_version": report.schema_version,
        "started_at_unix_ms": began,
        "ended_at_unix_ms": max(began, _unix_ms(report.end_time)),
        "duration_seconds": max(0.0, report.duration_seconds),
        "flow_seconds": max(0.0, report.time_in_flow_seconds),
        "hyper_seconds": max(0.0, report.time_in_hyper_seconds),
        "hypo_seconds": max(0.0, report.time_in_hypo_seconds),
        "recovery_seconds": max(0.0, report.time_in_recovery_seconds),
        "interventions_triggered": max(0, report.interventions_triggered),
        "interventions_accepted": max(0, report.interventions_accepted),
        "breaks_taken": max(0, report.breaks_taken),
        "source_sha256": hashlib.sha256(report.model_dump_json().encode()).hexdigest(),
    }
    names, places = ", ".join(columns), ", ".join("?" for _ in columns)
    anew = ", ".join(f"{name}=excluded.{name}" for name in columns)
    connection.execute(
        f"INSERT INTO session_aggregates({names}) VALUES ({places}) "  # noqa: S608 - these names
        f"ON CONFLICT(session_id) DO UPDATE SET {anew}",
        tuple(columns.values()),
    )


def _unix_ms(moment: datetime) -> int:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0, round(moment.timestamp() * 1000))


__all__ = ["write_session"]
