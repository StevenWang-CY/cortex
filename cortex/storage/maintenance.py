"""Erasing: what somebody wants gone, and what has been kept for long enough. And how the database
is doing."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
    suppress,
)
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.schemas.storage import StorageDeleteScope, StorageHealthReport
from cortex.libs.utils.atomic_write import atomic_write_json
from cortex.storage.database import DEFAULT_SESSION_RETENTION_DAYS, SQLiteDatabase
from cortex.storage.estimate_store import TABLES as ESTIMATE_TABLES
from cortex.storage.kept_files import kept_files
from cortex.storage.key_value_store import CONSENT, LEARNED, OLD_STORE
from cortex.storage.whole_copy import FOLDER as COPIES

logger = logging.getLogger(__name__)

RESEARCH_POLICY_MODE = "research_randomized"
"""Decisions of a study are its data, so they outlive the time after which others are swept
out. Whoever erases them erases them all the same."""

_DELETE_SCOPES = (
    "interventions",
    "consent",
    "policy",
    "sessions",
    "derived",
)
"""Everything ``all`` stands for, in the order in which its owners are told to hold
still. The coordinator asks the consent ladder while it holds its own lock, so it
has to come first."""

_IMPORTED_AS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "consent": frozenset({"key_value_json", "consent_overrides_json"}),
        "policy": frozenset({"legacy_amip_jsonl"}),
        "sessions": frozenset({"session_report_json"}),
        "derived": frozenset(
            {"key_value_json", "calibration_profile_json", "active_calibration_json"}
        ),
    }
)
"""The kinds of file from before the database that hold any of this."""


class ActiveInterventionDataError(RuntimeError):
    """Something is being changed at this moment, and these rows say what."""


Forget = Callable[[], AbstractAsyncContextManager[Sequence[str] | None]]
"""Entered before the rows go and left when they are gone. In between its owner must not
write, and afterwards it must know nothing of what was erased. It may yield sentences for
the person about what stays behind although it is erased."""


@dataclass(frozen=True, slots=True)
class Erased:
    """What became of a request to erase something."""

    counts: dict[str, int]
    vacuumed: bool
    """Whether the file of the database was written anew, so that nothing is left in it."""
    may_stay: tuple[str, ...] = ()
    """What may be left outside, in sentences: "One tab in Chrome may stay open."."""


class _Files:
    """Removes files, one after the other, whatever becomes of each."""

    def __init__(self) -> None:
        self.removed = 0
        self.stay = 0
        """Files that are still there, although they were to go."""

    def remove(self, path: Path) -> None:
        """If it is there. Of a link only the link goes, and never what it leads to."""

        if not (path.is_symlink() or path.is_file()):
            return
        try:
            path.unlink()
            self.removed += 1
        except OSError as exc:
            self.stay += 1
            logger.warning("delete: could not remove %s (%s)", path.name, exc)


class StorageMaintenance:
    """``storage_root`` is the folder where everything is stored, and ``settings_root`` the one for
    what was set."""

    def __init__(
        self,
        database: SQLiteDatabase,
        *,
        storage_root: Path,
        settings_root: Path | None = None,
        clock: Clock | None = None,
        retention_days: dict[str, int] | None = None,
    ) -> None:
        self._database = database
        self._storage = storage_root.expanduser().resolve()
        self._settings = settings_root
        self._clock = clock or SYSTEM_CLOCK
        self.retention_days = dict(retention_days or {})
        self._last_health_report: StorageHealthReport | None = None
        self._owners: dict[str, list[Forget]] = {}
        self._before: dict[str, list[Callable[[], Awaitable[object]]]] = {}

    def when_erased(self, scope: StorageDeleteScope, forget: Forget) -> None:
        """Let whoever remembers rows of this kind forget them together with the disk.

        Otherwise the next write would bring them back.
        """

        self._owners.setdefault(scope, []).append(forget)

    def before_erasing(self, scope: StorageDeleteScope, act: Callable[[], Awaitable[object]]) -> None:
        """Do this while everything is still known."""

        self._before.setdefault(scope, []).append(act)

    @asynccontextmanager
    async def _held(self, scopes: Collection[str]) -> AsyncIterator[tuple[str, ...]]:
        """Everybody who remembers any of this holds still. Yields what they had to say."""

        said: list[str] = []
        async with AsyncExitStack() as held:
            for scope in (name for name in _DELETE_SCOPES if name in scopes):
                for forget in self._owners.get(scope, ()):
                    words: Sequence[str] | None = await held.enter_async_context(forget())
                    said.extend(words or ())
            yield tuple(said)

    @property
    def last_health_report(self) -> StorageHealthReport | None:
        """What the last question found, or ``None`` if nobody has asked yet.

        To look anew takes longer the more there is in the database, and everything else waits
        meanwhile. So whoever may be asked by anybody answers with this.
        """

        return self._last_health_report

    async def health(self, *, full_integrity_check: bool = False) -> StorageHealthReport:
        raw = await self._database.health(full_integrity_check=full_integrity_check)
        last_error = raw.pop("last_error", None)
        raw["error_code"] = "storage_unavailable" if last_error else None
        # ``health`` itself is the currently pending read operation; expose
        # only work queued behind/in addition to that probe.
        raw["pending_operations"] = max(0, int(raw["pending_operations"]) - 1)
        report = StorageHealthReport.model_validate(raw)
        self._last_health_report = report
        return report

    async def erase(self, scopes: Collection[StorageDeleteScope]) -> Erased:
        """Erase all of this, on the disk and in the memory of its owners.

        A change that was accepted is no obstacle: it stays, and can no longer be taken
        back with one press. An undo that waits for somebody is given up, and the answer
        says what may stay. Only while something is being made, which lasts seconds, is
        this refused, with ``ActiveInterventionDataError``.

        If this raises, ask again: the rows may be gone or not. Once they are, nothing that
        goes wrong is raised any more. It stands in the answer.
        """

        selected: set[str] = set(_DELETE_SCOPES) if "all" in scopes else set(scopes)
        for act in [act for scope in selected for act in self._before.get(scope, ())]:
            await act()
        async with self._held(selected) as may_stay:
            counts, backup_names = await self._erase_rows(selected)
        vacuumed = await self._clear_up(selected, backup_names, counts)
        return Erased(counts, vacuumed, may_stay)

    async def _erase_rows(self, selected: set[str]) -> tuple[dict[str, int], tuple[str, ...]]:
        """Returns how many went from where, and the names of the copies made of older files."""

        imported_as = _imported_as(selected)
        now = self._clock.unix_ms()

        def erase(connection: Any) -> tuple[dict[str, int], tuple[str, ...]]:
            if "interventions" in selected and _something_is_being_made(connection, now):
                raise ActiveInterventionDataError(
                    "a change is just being made; try again in a moment"
                )
            deleted: dict[str, int] = {}

            def execute(label: str, sql: str, parameters: tuple[Any, ...] = ()) -> None:
                cursor = connection.execute(sql, parameters)
                deleted[label] = deleted.get(label, 0) + max(0, int(cursor.rowcount))

            if "sessions" in selected:
                execute("sessions", "DELETE FROM session_aggregates")
            if "policy" in selected:
                # Child decision rows cascade; policy state is independent.
                execute("policy", "DELETE FROM policy_decisions")
                execute("policy_states", "DELETE FROM policy_states")
                execute("research_exports", "DELETE FROM research_exports")
            if "interventions" in selected:
                execute("interventions", "DELETE FROM intervention_transactions")
            if "consent" in selected:
                execute(
                    "consent",
                    "DELETE FROM key_values WHERE namespace=? AND key=?",
                    (LEARNED, CONSENT),
                )
            if "derived" in selected:
                execute(
                    "derived",
                    "DELETE FROM key_values WHERE namespace=? AND key <> ?",
                    (LEARNED, CONSENT),
                )
                # The days are among these, and what was estimated of them goes with them.
                for table in ESTIMATE_TABLES:
                    execute("estimate", f"DELETE FROM {table}")
            places = ",".join("?" for _ in imported_as)
            backup_names = connection.execute(
                f"SELECT backup_name FROM legacy_migrations WHERE source_kind IN ({places})",
                imported_as,
            )
            return deleted, tuple(str(row[0]) for row in backup_names)

        # The person is told that it is gone, so it must not come back with the power.
        return await self._database.transaction(erase, firm=True)

    async def _clear_up(
        self, selected: set[str], backup_names: tuple[str, ...], counts: dict[str, int]
    ) -> bool:
        """Remove what is left of it in files. Returns whether the database file is clean.

        The person has to hear that the rows are gone, and what may stay outside, whatever
        goes wrong in here. So this counts it, and raises nothing.
        """

        files = await asyncio.to_thread(self._remove_files, selected, backup_names)
        if files.removed:
            counts["projection_files"] = files.removed
        if files.stay:
            counts["files_not_removed"] = files.stay
        try:
            imported_as = _imported_as(selected)
            if imported_as and not files.stay:
                # As long as one of the files is there, the ledger has to say that it was
                # imported. Otherwise the next start would bring back what is in it.
                places = ",".join("?" for _ in imported_as)
                statement = f"DELETE FROM legacy_migrations WHERE source_kind IN ({places})"
                forgotten = await self._database.transaction(
                    lambda connection: int(connection.execute(statement, imported_as).rowcount)
                )
                if forgotten > 0:
                    counts["migration_ledger"] = forgotten
            await self._database.maintenance(lambda connection: connection.execute("VACUUM"))
        except Exception:
            logger.exception("The rows are erased, but the file was not written anew")
            return False
        return True

    def _remove_files(self, selected: set[str], backup_names: tuple[str, ...]) -> _Files:
        """The files from before the database, and the copies that were made of them."""

        files = _Files()
        for path in kept_files(
            selected, storage_root=self._storage, settings_root=self._settings
        ).values():
            files.remove(path)
        for name in backup_names:
            if Path(name).name != name:
                logger.warning("delete: a copy has a name that leads somewhere else")
                files.stay += 1
                continue
            files.remove(self._database.backup_dir / "legacy" / name)

        if self._settings is not None and selected.intersection({"consent", "derived"}):
            self._erase_in_old_store(self._settings / OLD_STORE, selected, files)

        if selected.issuperset(_DELETE_SCOPES):
            # Whoever wants everything gone means the copies that were made of it too: for
            # themselves, and before each migration.
            for path in sorted((self._storage / COPIES).glob("cortex-*.json*"), key=str):
                files.remove(path)
            for path in sorted(self._database.backup_dir.rglob("*"), key=str, reverse=True):
                files.remove(path)
                if path.is_dir():
                    with suppress(OSError):
                        path.rmdir()
        return files

    def _erase_in_old_store(self, path: Path, selected: set[str], files: _Files) -> None:
        """Versions up to 0.6 had consent and what they learned in one file. If only one of them is
        to go, the other stays, unless nobody can tell what is in it."""

        if not path.is_file() or path.is_symlink() or selected.issuperset({"consent", "derived"}):
            files.remove(path)
            return
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            for part in ("data", "expiry"):
                document[part] = {
                    name: value
                    for name, value in document[part].items()
                    if (name == f"{LEARNED}:{CONSENT}") is ("derived" in selected)
                }
        except (OSError, ValueError, LookupError, TypeError, AttributeError):
            files.remove(path)
            return
        try:
            atomic_write_json(path, document)
            files.removed += 1
        except OSError as exc:
            logger.warning("delete: could not write %s anew (%s)", path.name, exc)
            files.stay += 1

    async def enforce_retention(self) -> dict[str, int]:
        """Delete what is older than its time, except what is still open."""

        now = self._clock.unix_ms()
        session_days = max(
            0,
            int(self.retention_days.get("sessions", DEFAULT_SESSION_RETENTION_DAYS)),
        )
        policy_days = max(0, int(self.retention_days.get("policy", 90)))
        intervention_days = max(
            0,
            int(self.retention_days.get("interventions", 90)),
        )

        def sweep(connection: Any) -> dict[str, int]:
            deleted: dict[str, int] = {}
            commands = {
                "sessions": (
                    "DELETE FROM session_aggregates WHERE ended_at_unix_ms <= ?",
                    (now - session_days * 86_400_000,),
                ),
                "policy": (
                    "DELETE FROM policy_decisions WHERE occurred_at_unix_ms <= ? "
                    "AND policy_mode <> ?",
                    (now - policy_days * 86_400_000, RESEARCH_POLICY_MODE),
                ),
                "interventions": (
                    "DELETE FROM intervention_transactions "
                    "WHERE lifecycle_state IN "
                    "('restored', 'kept', 'abandoned', 'failed', 'restore_failed') "
                    "AND updated_at_unix_ms <= ?",
                    (now - intervention_days * 86_400_000,),
                ),
            }
            for label, (sql, parameters) in commands.items():
                cursor = connection.execute(sql, parameters)
                deleted[label] = max(0, int(cursor.rowcount))
            return deleted

        async with self._held({"interventions"}):
            return await self._database.transaction(sweep)


def _imported_as(scopes: Collection[str]) -> tuple[str, ...]:
    """The kinds of older file that hold any of this, in order."""

    return tuple(sorted({kind for scope in scopes for kind in _IMPORTED_AS.get(scope, ())}))


def _something_is_being_made(connection: Any, now: int) -> bool:
    """Whether somebody has a permission in hand that is still good.

    What is left from an earlier process, or cannot be believed any more, has none.
    """

    for (text,) in connection.execute(
        "SELECT aggregate_json FROM intervention_transactions WHERE lifecycle_state='applying'"
    ):
        try:
            permissions = [entry["authorization"] for entry in json.loads(text)["authorizations"]]
            if any(p["issued_at_unix_ms"] <= now < p["expires_at_unix_ms"] for p in permissions):
                return True
        except (LookupError, TypeError, ValueError):
            continue
    return False


__all__ = [
    "RESEARCH_POLICY_MODE",
    "ActiveInterventionDataError",
    "Erased",
    "StorageMaintenance",
]
