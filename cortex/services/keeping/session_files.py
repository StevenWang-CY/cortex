"""Sessions on the disk: one file for each, and a row that says when it was.

The files are for people. They can be read, copied and deleted like any other. The rows
are what Cortex searches and exports.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.utils.atomic_write import atomic_write_text
from cortex.storage.database import SQLiteDatabase
from cortex.storage.session_rows import write_session

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Found:
    """The sessions of some time, the first one first."""

    reports: tuple[SessionReport, ...] = ()
    damaged: tuple[int, ...] = ()
    """When those began that nobody can read any more."""


class SessionFiles:
    """Keeps them in ``folder``, and their rows in the database.

    ``most_mb`` is what all of them together may take on the disk. The oldest go first.
    """

    def __init__(self, folder: Path, database: SQLiteDatabase, *, most_mb: int) -> None:
        self._folder = folder
        self._database = database
        self._most_mb = most_mb

    async def keep(self, report: SessionReport) -> None:
        await asyncio.to_thread(self._write, report)
        await self._database.transaction(partial(write_session, report=report))

    def again(self, write: Callable[[], Awaitable[object]], why: Exception) -> None:
        self._database.unwritten.add(write, why)

    async def between(self, start: int, end: int) -> Found:
        rows = await self._database.read(
            lambda connection: [
                (str(name), int(began))
                for name, began in connection.execute(
                    "SELECT session_id, started_at_unix_ms FROM session_aggregates "
                    "WHERE started_at_unix_ms >= ? AND started_at_unix_ms < ? "
                    "ORDER BY started_at_unix_ms",
                    (start, end),
                )
            ]
        )
        return await asyncio.to_thread(self._read_all, rows)

    async def erase_between(self, first: int, until: int) -> None:
        """Those that began between these two moments and were over by the second. Raises if one of
        them cannot be erased."""

        names = await self._database.read(
            lambda connection: [
                str(name)
                for (name,) in connection.execute(
                    "SELECT session_id FROM session_aggregates "
                    "WHERE started_at_unix_ms >= ? AND started_at_unix_ms < ? AND ended_at_unix_ms <= ?",
                    (first, until, until),
                )
            ]
        )
        await asyncio.to_thread(self._remove, names)
        await self._database.transaction(
            lambda connection: connection.executemany(
                "DELETE FROM session_aggregates WHERE session_id = ?", [(name,) for name in names]
            ),
            firm=True,
        )

    def _remove(self, names: list[str]) -> None:
        for name in names:
            # Versions up to 0.6 wrote two more for each.
            for ending in ("", "l"):
                self._path(name).with_suffix(f".json{ending}").unlink(missing_ok=True)
            self._path(name).with_suffix(".md").unlink(missing_ok=True)

    async def before_the_line(self) -> list[tuple[int, int]]:
        """From when to when each session went in versions up to 0.6. They drew no days, so
        this is all that is left of those."""

        return await self._database.read(
            lambda connection: [
                (int(began), int(ended))
                for began, ended in connection.execute(
                    "SELECT started_at_unix_ms, ended_at_unix_ms FROM session_aggregates "
                    "WHERE schema_version = 1 ORDER BY started_at_unix_ms"
                )
            ]
        )

    def _path(self, name: str) -> Path:
        # A name comes from a file that somebody else may have written.
        return self._folder / f"session_{name.replace('/', '_')}.json"

    def _write(self, report: SessionReport) -> None:
        text = json.dumps(report.model_dump(mode="json"), indent=2)
        self._make_room(len(text.encode()))
        atomic_write_text(self._path(report.session_id), text)

    def _make_room(self, needed: int) -> None:
        """The oldest go first. Among them are the large ones that versions up to 0.6 wrote."""

        files = [
            (state.st_mtime, state.st_size, path)
            for path in self._folder.glob("session_*.json*")
            if (state := path.stat())
        ]
        too_much = needed + sum(size for _, size, _ in files) - self._most_mb * 1024 * 1024
        for _, size, path in sorted(files):
            if too_much <= 0:
                return
            path.unlink(missing_ok=True)
            too_much -= size

    def _read_all(self, rows: list[tuple[str, int]]) -> Found:
        reports, damaged = [], []
        for name, began in rows:
            try:
                kept = self._path(name).read_text(encoding="utf-8")
                reports.append(SessionReport.model_validate_json(kept))
            except FileNotFoundError:
                pass  # The person has deleted it, or it was the oldest.
            except (OSError, ValueError) as error:
                logger.warning("The session %s cannot be read: %s", name, type(error).__name__)
                damaged.append(began)
        return Found(tuple(reports), tuple(damaged))


__all__ = ["Found", "SessionFiles"]
