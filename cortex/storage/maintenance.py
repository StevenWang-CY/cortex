"""Erasing: what somebody wants gone, and what has been kept for long enough. And how the database
is doing."""

from __future__ import annotations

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
)
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Any, TypeVar

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.schemas.storage import StorageDeleteScope, StorageHealthReport
from cortex.storage.database import DEFAULT_SESSION_RETENTION_DAYS, SQLiteDatabase
from cortex.storage.estimate_store import FOREVER
from cortex.storage.estimate_store import TABLES as ESTIMATE_TABLES
from cortex.storage.kept_files import kept_files
from cortex.storage.key_value_store import (
    ASKED,
    BREAKS,
    CONSENT,
    DAYS,
    DIGESTS,
    GOALS,
    LEARNED,
    OLD_STORE,
    ONWARD,
    SAID,
)
from cortex.storage.leftovers import Leftovers
from cortex.storage.seen_store import TABLE as SEEN_TABLE
from cortex.storage.went_store import remove as remove_what_went
from cortex.storage.went_store import sweep as sweep_what_went
from cortex.storage.whole_copy import FOLDER as COPIES

logger = logging.getLogger(__name__)

T = TypeVar("T")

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
            {
                "key_value_json", "goals_json", "calibration_profile_json",
                "active_calibration_json",
            }
        ),
    }
)
"""The kinds of file from before the database that hold any of this."""


_JUST_NOW = "Something is just being changed. Try again in a moment."
_DATED = (
    ("intervention_transactions", "created_at_unix_ms"), ("policy_decisions", "occurred_at_unix_ms"),
)
"""The tables without an owner who erases what was between two moments, and what says when it was."""
_OWNED = (CONSENT, GOALS, DIGESTS, SAID, BREAKS, ONWARD, ASKED)
"""The records among what was learned whose owners see to that by themselves, besides the days."""


class ActiveInterventionDataError(RuntimeError):
    """Something is being changed at this moment, and these rows say what."""


Forget = Callable[[], AbstractAsyncContextManager[object]]
"""Entered before the rows go and left when they are gone. In between its owner must not
write, and afterwards it must know nothing of what was erased."""
ForgetBetween = Callable[[int, int], Awaitable[object]]
"""Erases what was between two moments by itself, on the disk too, and raises if it cannot."""
HoldStill = Callable[[int, int], AbstractAsyncContextManager[Sequence[str] | None]]
"""The same as :data:`Forget` for whoever has no rows of their own, about the time between two
moments. It may yield sentences for the person about what stays behind although it is erased."""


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
        self._owners: dict[str, list[tuple[Forget, ForgetBetween | None]]] = {}
        self._others: dict[str, list[HoldStill]] = {}
        self._before: dict[str, list[Callable[[], Awaitable[object]]]] = {}
        self._old: list[Callable[[], Awaitable[object]]] = []

    def when_erased(
        self, scope: StorageDeleteScope, forget: Forget, *, between: ForgetBetween | None = None
    ) -> None:
        """Let whoever remembers rows of this kind forget them together with the disk.

        Otherwise the next write would bring them back. ``between`` is for the case that only one
        day is to go, or what was before some moment. What somebody has allowed goes with everything
        and never like that, so its owner has none.
        """

        self._owners.setdefault(scope, []).append((forget, between))

    def while_erased(self, scope: StorageDeleteScope, hold: HoldStill) -> None:
        """Let whoever remembers something of rows that are erased here hold still meanwhile."""

        self._others.setdefault(scope, []).append(hold)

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
        self, scopes: Collection[str], first: int = 0, until: int = FOREVER, *, owners: bool = True
    ) -> AsyncIterator[tuple[str, ...]]:
        """Everybody who remembers any of this holds still. Yields what they had to say. In the end
        each forgets on its own: one that cannot keeps nobody else from it."""

        said: list[str] = []
        async with AsyncExitStack() as held:
            for scope in (scope for scope in _DELETE_SCOPES if scope in scopes):
                for forget, _ in self._owners.get(scope, ()) if owners else ():
                    await _enter(forget(), held)
                for hold in self._others.get(scope, ()):
                    told = await _enter(hold(first, until), held)
                    said.extend(told or ())
            yield tuple(said)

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

    async def nothing_is_being_made(self, first: int = 0, until: int = FOREVER) -> None:
        """Otherwise :meth:`erase` would refuse, and this raises what it would raise. For whoever has
        to do something first that cannot be taken back."""

        look = partial(_something_is_being_made, now=self._clock.unix_ms(), first=first, until=until)
        if await self._database.read(look):
            raise ActiveInterventionDataError(_JUST_NOW)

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

    async def erase_between(self, first: int, until: int) -> Erased:
        """Erase what was between these two moments: one day, or everything from before the second if
        the first is 0. Then somebody had everything erased on another of their Macs, and what they
        did here since is theirs to keep.

        What may not be offered on this Mac stays as it is: nobody allows anything here from
        elsewhere. Raises as :meth:`erase` does. Then all of it is to be asked for again.
        """

        selected = {scope for scope in _DELETE_SCOPES if scope != "consent"}
        for scope in (scope for scope in _DELETE_SCOPES if scope in selected):
            for _, between in self._owners.get(scope, ()):
                assert between is not None, f"nobody has said what of {scope} is from when"
                await between(first, until)
        now = self._clock.unix_ms()

        def erase(connection: Any) -> None:
            if _something_is_being_made(connection, now, first, until):
                raise ActiveInterventionDataError(_JUST_NOW)
            for table, when in _DATED:
                connection.execute(f"DELETE FROM {table} WHERE {when} >= ? AND {when} < ?", (first, until))
            if not first:
                for table in ("policy_states", "research_exports"):
                    connection.execute(f"DELETE FROM {table}")
            # What nobody owns any more is from versions up to 0.6. There is no telling what of it is
            # from when, so it goes if it was written since.
            connection.execute(
                f"DELETE FROM key_values WHERE namespace=? AND key NOT IN ({','.join('?' for _ in _OWNED)})"
                " AND substr(key, 1, ?) <> ? AND updated_at_unix_ms >= ?",
                (LEARNED, *_OWNED, len(DAYS), DAYS, first),
            )
            self._leftovers.note(connection, self._files_between(selected, first, until))

        async with self._held(selected, first, until, owners=False) as may_stay:
            await self._database.transaction(erase, firm=True)
        counts: dict[str, int] = {}
        await self._clear_up(selected, counts)
        return Erased(counts, await self.write_anew(), may_stay)

    def has_copies_since(self, moment: int) -> bool:
        """Some that were made of everything before an update, and what was then is in them, too."""

        return any(_written(path) >= moment for path in self._database.backup_dir.rglob("*") if path.is_file())

    async def _erase_rows(self, selected: set[str]) -> dict[str, int]:
        """Returns how many went from where. With the rows goes the note that older files were taken
        over, and it is written down which files are to go."""

        imported_as = _imported_as(selected)
        now = self._clock.unix_ms()

        def erase(connection: Any) -> dict[str, int]:
            if "interventions" in selected and _something_is_being_made(connection, now):
                raise ActiveInterventionDataError(_JUST_NOW)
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
                for table in (*ESTIMATE_TABLES, SEEN_TABLE):
                    execute("estimate", f"DELETE FROM {table}")
                deleted["claude"] = remove_what_went(connection, "1")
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
        if self._settings is not None and selected.intersection({"consent", "derived"}):
            # Both were in it, and it is only there if somebody has locked it.
            yield self._settings / OLD_STORE
        if selected.issuperset(_DELETE_SCOPES):
            # Whoever wants everything gone means the copies that were made of it too.
            yield from self._copies()

    def _files_between(self, selected: set[str], first: int, until: int) -> Iterator[Path]:
        """Those that may have something in them that was between these two moments. Nobody can take
        it out of a file, so they go whole: every copy that was made since, and what versions up to
        0.6 have written since. A file that is called after a day is about that one. Those of sessions
        have an owner. If the first moment is 0, whatever was written after the second one stays."""

        for path in self._copies():
            if _written(path) >= first:
                yield path
        for path in self._files(selected, ()):
            if not first:
                goes = _written(path) < until
            elif (day := _day_in(path)) is not None:
                goes = first <= day < until
            else:
                goes = _written(path) >= first and path.parent.name != "sessions"
            if goes:
                yield path

    def _copies(self) -> Iterator[Path]:
        """Those that were made of everything: for the person, and before each migration."""

        yield from (self._storage / COPIES).glob("cortex-*.json*")
        yield from self._database.backup_dir.rglob("*")

    async def _clear_up(self, selected: set[str], counts: dict[str, int]) -> None:
        """Remove the files. The person has to hear that the rows are gone, whatever goes wrong in
        here. So this counts what stays, and raises nothing."""

        try:
            removed, stay = await self._leftovers.remove()
        except Exception:
            logger.exception("The rows are erased. The files are tried again at the next start")
            return
        if removed:
            counts["projection_files"] = removed
        if stay:
            counts["files_not_removed"] = counts.get("files_not_removed", 0) + stay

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
            deleted["claude"] = sweep_what_went(connection, now)
            return deleted

        async with self._held({"interventions"}):
            deleted = await self._database.transaction(sweep)
        for act in self._old:
            try:
                await act()
            except Exception:
                logger.exception("Something whose time is over is still there")
        return deleted


async def _enter(owner: AbstractAsyncContextManager[T], held: AsyncExitStack[Any]) -> T:
    said = await owner.__aenter__()
    held.push_async_exit(partial(_on_its_own, owner))
    return said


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


def _written(path: Path) -> float:
    """When somebody wrote it last, in Unix milliseconds. Never, if it is not there any more."""

    try:
        return path.lstat().st_mtime * 1000
    except OSError:
        return -1.0


def _day_in(path: Path) -> int | None:
    """Noon of the day after which this file is called, in Unix milliseconds."""

    try:
        day = datetime.fromisoformat(path.stem)
    except ValueError:
        return None
    return round(day.replace(hour=12).timestamp() * 1000)


def _something_is_being_made(
    connection: Any, now: int, first: int = 0, until: int = FOREVER
) -> bool:
    """Whether somebody has a permission in hand that is still good, about something that was offered
    between these two moments.

    What is left from an earlier process, or cannot be believed any more, has none.
    """

    for (text,) in connection.execute(
        "SELECT aggregate_json FROM intervention_transactions WHERE lifecycle_state='applying'"
        " AND created_at_unix_ms >= ? AND created_at_unix_ms < ?", (first, until)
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
