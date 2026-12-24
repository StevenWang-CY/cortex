"""Erasing: what somebody wants gone, and what has been kept for long enough. And how the database
is doing."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Iterator,
    Mapping,
    Sequence,
)
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
    suppress,
)
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Any

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.schemas.storage import StorageDeleteScope, StorageHealthReport
from cortex.libs.utils.atomic_write import atomic_write_json
from cortex.storage.database import DEFAULT_SESSION_RETENTION_DAYS, SQLiteDatabase
from cortex.storage.estimate_store import TABLES as ESTIMATE_TABLES
from cortex.storage.kept_files import kept_files
from cortex.storage.key_value_store import CONSENT, DAYS, DIGESTS, GOALS, LEARNED, OLD_STORE
from cortex.storage.leftovers import Leftovers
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

_IN_OLD_STORE = frozenset({"consent", "derived"})
_IMPORTED_AS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "consent": frozenset({"key_value_json", "consent_overrides_json"}),
        "policy": frozenset({"legacy_amip_jsonl"}),
        "sessions": frozenset({"session_report_json"}),
        "derived": frozenset(
            {
                "key_value_json", "goals_json", "calibration_profile_json",
                "active_calibration_json",
            }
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
ForgetBefore = Callable[[int], Awaitable[object]]
"""For an owner who can tell what is older than a moment. It erases that by itself, on the disk
too, and raises if it cannot."""


@dataclass(frozen=True, slots=True)
class Erased:
    """What became of a request to erase something."""

    counts: dict[str, int]
    vacuumed: bool
    """Whether the file of the database was written anew, so that nothing is left in it."""
    may_stay: tuple[str, ...] = ()
    """What may be left outside, in sentences: "One tab in Chrome may stay open."."""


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
        self._leftovers = Leftovers(
            database, storage_root=self._storage, settings_root=settings_root, clock=self._clock
        )
        self._last_health_report: StorageHealthReport | None = None
        self._owners: dict[str, list[tuple[Forget, ForgetBefore | None]]] = {}
        self._before: dict[str, list[Callable[[], Awaitable[object]]]] = {}
        self._old: list[Callable[[], Awaitable[object]]] = []

    def when_erased(
        self, scope: StorageDeleteScope, forget: Forget, *, before: ForgetBefore | None = None
    ) -> None:
        """Let whoever remembers rows of this kind forget them together with the disk.

        Otherwise the next write would bring them back. ``before`` is for the case that only what
        is older than some moment is to go. Whoever has none forgets everything then.
        """

        self._owners.setdefault(scope, []).append((forget, before))

    def before_erasing(self, scope: StorageDeleteScope, act: Callable[[], Awaitable[object]]) -> None:
        """Do this while everything is still known."""

        self._before.setdefault(scope, []).append(act)

    def when_old(self, act: Callable[[], Awaitable[object]]) -> None:
        """Do this once a day. It is for whoever keeps something for a time only and has to see to
        that themselves. When it is called, the clock on the wall can be believed, and nobody
        erases anything because of its age at any other moment."""

        self._old.append(act)

    @asynccontextmanager
    async def _held(
        self, scopes: Collection[str], *, unless_they_can_tell: bool = False
    ) -> AsyncIterator[tuple[str, ...]]:
        """Everybody who remembers any of this holds still. Yields what they had to say. In the end
        each forgets on its own: one that cannot keeps nobody else from it."""

        said: list[str] = []
        async with AsyncExitStack() as held:
            for forget, before in self._who_remembers(scopes):
                if before is None or not unless_they_can_tell:
                    owner = forget()
                    said.extend(await owner.__aenter__() or ())
                    held.push_async_exit(partial(_on_its_own, owner))
            yield tuple(said)

    def _who_remembers(self, scopes: Collection[str]) -> list[tuple[Forget, ForgetBefore | None]]:
        """In the order in which they are asked."""

        return [
            owner for scope in _DELETE_SCOPES if scope in scopes for owner in self._owners.get(scope, ())
        ]

    @property
    def last_health_report(self) -> StorageHealthReport | None:
        """What the last question found, or ``None`` if nobody has asked yet.

        To look anew takes longer the more there is in the database, and everything else waits
        meanwhile. So whoever may be asked by anybody answers with this.
        """

        return self._last_health_report

    async def health(self) -> StorageHealthReport:
        raw = await self._database.health()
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
            counts = await self._erase_rows(selected)
        await self._clear_up(selected, counts)
        return Erased(counts, await self.write_anew(), may_stay)

    async def erase_before(self, moment: int) -> None:
        """Erase what was before a moment. Somebody had everything erased then, on another of their
        Macs, and what they did here since is theirs to keep.

        What may not be offered on this Mac stays as it is: nobody allows anything here from
        elsewhere. Raises as :meth:`erase` does. Then all of it is to be asked for again.
        """

        selected = {scope for scope in _DELETE_SCOPES if scope != "consent"}
        for act in [act for scope in selected for act in self._before.get(scope, ())]:
            await act()
        for _, before in self._who_remembers(selected):
            if before is not None:
                await before(moment)
        now = self._clock.unix_ms()

        def erase(connection: Any) -> None:
            if _something_is_being_made(connection, now):
                raise ActiveInterventionDataError("a change is just being made; try again in a moment")
            connection.execute(
                "DELETE FROM intervention_transactions WHERE created_at_unix_ms < ?", (moment,)
            )
            connection.execute("DELETE FROM policy_decisions WHERE occurred_at_unix_ms < ?", (moment,))
            for table in ("policy_states", "research_exports"):
                connection.execute(f"DELETE FROM {table}")
            # Days and goals are not among these: their owners have seen to them. And without the
            # key to the digests nobody would know what the rows of the estimate that stay are about.
            connection.execute(
                "DELETE FROM key_values WHERE namespace=? AND key NOT IN (?, ?, ?) "
                "AND substr(key, 1, ?) <> ?",
                (LEARNED, CONSENT, GOALS, DIGESTS, len(DAYS), DAYS),
            )

            self._leftovers.note(connection, self._older_files(selected, moment))

        async with self._held(selected, unless_they_can_tell=True):
            await self._database.transaction(erase, firm=True)
        await self._clear_up(selected, {})
        await self.write_anew()

    async def _erase_rows(self, selected: set[str]) -> dict[str, int]:
        """Returns how many went from where. With the rows goes the note that older files were taken
        over, and it is written down which files are to go."""

        imported_as = _imported_as(selected)
        now = self._clock.unix_ms()

        def erase(connection: Any) -> dict[str, int]:
            if "interventions" in selected and _something_is_being_made(connection, now):
                raise ActiveInterventionDataError(
                    "Something is just being changed. Try again in a moment."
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
            taken_over = f"legacy_migrations WHERE source_kind IN ({','.join('?' for _ in imported_as)})"
            names = connection.execute(f"SELECT backup_name FROM {taken_over}", imported_as)
            copies = [str(name) for (name,) in names]
            strange = [name for name in copies if Path(name).name != name]
            if strange:
                logger.warning("delete: a copy has a name that leads somewhere else")
                deleted["files_not_removed"] = len(strange)
            self._leftovers.note(connection, self._files(selected, set(copies).difference(strange)))
            execute("migration_ledger", f"DELETE FROM {taken_over}", imported_as)
            return {
                what: many for what, many in deleted.items() if many or what != "migration_ledger"
            }

        # The person is told that it is gone, so it must not come back with the power.
        return await self._database.transaction(erase, firm=True)

    def _files(self, selected: set[str], copies: Collection[str]) -> Iterator[Path]:
        """Everything outside the database in which some of it stands: the files from before it, and
        the copies that were made of them."""

        yield from kept_files(
            selected, storage_root=self._storage, settings_root=self._settings
        ).values()
        for name in copies:
            yield self._database.backup_dir / "legacy" / name
        if self._settings is not None and selected.intersection(_IN_OLD_STORE):
            yield self._settings / OLD_STORE
        if selected.issuperset(_DELETE_SCOPES):
            # Whoever wants everything gone means the copies that were made of it too.
            yield from self._copies()

    def _older_files(self, selected: set[str], moment: int) -> Iterator[Path]:
        """Those that nobody has written since, and every copy: it has something older in it."""

        for path in self._files(selected, ()):
            with suppress(OSError):
                if path.lstat().st_mtime * 1000 < moment:
                    yield path
        yield from self._copies()

    def _copies(self) -> Iterator[Path]:
        """Those that were made of everything: for the person, and before each migration."""

        yield from (self._storage / COPIES).glob("cortex-*.json*")
        yield from self._database.backup_dir.rglob("*")

    async def _clear_up(self, selected: set[str], counts: dict[str, int]) -> None:
        """Remove the files. The person has to hear that the rows are gone, whatever goes wrong in
        here. So this counts what stays, and raises nothing."""

        try:
            anew = await asyncio.to_thread(self._keep_the_other_part, selected)
            removed, stay = await self._leftovers.remove()
        except Exception:
            logger.exception("The rows are erased. The files are tried again at the next start")
            return
        if removed + anew:
            counts["projection_files"] = removed + anew
        if stay:
            counts["files_not_removed"] = counts.get("files_not_removed", 0) + stay

    def _keep_the_other_part(self, selected: set[str]) -> int:
        """Versions up to 0.6 had consent and what they learned in one file. If only one of them is
        to go, it is written anew with the other. If nobody can do that, all of it goes. Returns
        how many files were written."""

        if self._settings is None or len(selected.intersection(_IN_OLD_STORE)) != 1:
            return 0
        path = self._settings / OLD_STORE
        if not path.is_file() or path.is_symlink():
            return 0
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            for part in ("data", "expiry"):
                document[part] = {
                    name: value
                    for name, value in document[part].items()
                    if (name == f"{LEARNED}:{CONSENT}") is ("derived" in selected)
                }
            atomic_write_json(path, document)
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
            logger.warning("%s goes as a whole (%s)", path.name, type(error).__name__)
            return 0
        return 1

    async def write_anew(self) -> bool:
        """The file of the database. Until then there are traces in it of what was erased. Says
        whether that worked: on a full disk it does not."""

        try:
            await self._database.maintenance(lambda connection: connection.execute("VACUUM"))
        except Exception:
            logger.exception("The rows are erased, but the file was not written anew")
            return False
        return True

    async def finish_erasing(self) -> None:
        """Remove what could not be removed when it was erased. This is for the start, before
        anybody reads what is there."""

        await self._leftovers.remove()

    async def enforce_retention(self) -> dict[str, int]:
        """Delete what is older than its time, except what is still open. This goes by the clock on
        the wall, so ask first whether that can be believed."""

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

        first_day = datetime.fromtimestamp(now / 1000).date() - timedelta(days=session_days)

        def sweep(connection: Any) -> dict[str, int]:
            deleted: dict[str, int] = {}
            commands: dict[str, tuple[str, tuple[object, ...]]] = {
                "sessions": (
                    "DELETE FROM session_aggregates WHERE ended_at_unix_ms <= ?",
                    (now - session_days * 86_400_000,),
                ),
                "days": (
                    "DELETE FROM key_values WHERE namespace = ? AND key >= ? AND key < ?",
                    (LEARNED, DAYS, f"{DAYS}{first_day.isoformat()}"),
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
            deleted = await self._database.transaction(sweep)
        for act in self._old:
            try:
                await act()
            except Exception:
                logger.exception("Something whose time is over is still there")
        return deleted


async def _on_its_own(owner: AbstractAsyncContextManager[object], *error: Any) -> bool:
    """Leave this one, also if it stumbles."""

    try:
        return bool(await owner.__aexit__(*error))
    except Exception:
        logger.exception("Somebody could not forget all of what was erased")
        return False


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
