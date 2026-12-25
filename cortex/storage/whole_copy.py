"""A copy of everything that is kept about somebody, in one file that they can read.

It has whatever "Erase everything" erases, and what was set besides. The only things that go
then and are not in here are copies themselves. There is no key in it: those are in the
Keychain, and the one with which browser and editor prove themselves is in a file of its own.
The store of versions up to 0.6 was taken over into the database, except for what nobody knew. As
that could be a key, it is left out here too.

The copy is made in Cortex's own folder. Whoever has asked for it is told its name, and moves it
to where the person wants it. One that nobody has fetched goes after an hour.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Collection, Iterable, Iterator, Mapping
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4

from cortex.application.clock import Clock
from cortex.libs.utils.atomic_write import atomic_write_pieces
from cortex.storage.database import SQLiteDatabase, StorageError
from cortex.storage.kept_files import kept_files
from cortex.storage.key_value_store import DIGESTS
from cortex.storage.leftovers import Leftovers

logger = logging.getLogger(__name__)

FOLDER = "exports"
"""In the folder where everything is stored."""
UNCLAIMED = 60 * 60
"""Seconds after which nobody comes for a copy any more."""

WHAT: Mapping[str, str] = MappingProxyType(
    {
        "key_values": "What you have set, your pauses, what was used of your limits, the line of"
        " each day, what you have allowed, what Cortex has said in four weeks and what became of"
        " it, which breaks it has offered, where you were last with each goal and where you wanted"
        " to begin, which browsers and editors have been here, when you had everything erased last,"
        " which files of that could not be removed yet, and when the clock of this Mac was believed"
        " last",
        "session_aggregates": "When each session began and ended. The rest of it is among the files",
        "intervention_transactions": "Every suggestion: what it wanted to do, when you agreed, what"
        " was done and what was taken back",
        "claude_requests": "What went to Claude in the last seven days, word for word, and what came"
        " back",
        "estimate_fives": "How undivided each five minutes were, in hundredths, and whether most of"
        " them went to something beside your work",
        "estimate_pieces": "From when to when you were at one thing. Only a digest says at which",
        "estimate_hard": "Stretches in which something would not work",
        "estimate_said": "What you have said about a stretch",
        "estimate_seen": "What the camera saw of you in each five minutes of work, if you have switched"
        " that on: for how much of them you were there and looked at a screen, in hundredths, your pulse"
        " and your breaths a minute, in tenths, for how much of them your eyes were closed, in"
        " thousandths, for how long at a time, in tenths of a second, and how far they were open",
        "policy_decisions": "What a study has drawn, or a version up to 0.6 has decided",
        "policy_deliveries": "Whether that was shown",
        "policy_outcomes": "What came of it",
        "policy_outcome_windows": "From when to when that was looked at",
        "policy_observations": "What was seen meanwhile",
        "policy_rewards": "How well it went, as a number",
        "policy_states": "What versions up to 0.6 had learned from it",
        "research_exports": "Which files were made for a study",
        "legacy_migrations": "Which files of versions up to 0.6 were taken over",
    }
)
"""Every table that is copied, and what is in it, in words for the person."""

LEFT_OUT: Mapping[str, str] = MappingProxyType(
    {
        "schema_migrations": "How the database was built. There is nothing about anybody in it",
        "link_kept": "What your Macs have told each other, most of it sealed for them. What it says"
        " is under linked_macs",
    }
)
"""Every other table, and why. Whoever adds one decides here where it belongs."""

_ABOUT = (
    "Everything that Cortex has kept about you on this Mac. Numbers that end in unix_ms are times,"
    " in milliseconds since the beginning of 1970. There are no keys in here. Your browser keeps for"
    " itself how far you have read and the day as it drew it last, and browser and editor keep what"
    " they need to take a change back."
)

_Rows = list[dict[str, object]]


class WholeCopy:
    """``storage_root`` is the folder where everything is stored, and ``settings_root`` the one for
    what was set."""

    def __init__(
        self, database: SQLiteDatabase, *, storage_root: Path, settings_root: Path, clock: Clock
    ) -> None:
        self._database = database
        self._storage = storage_root
        self._settings = settings_root
        self._clock = clock
        self._leftovers = Leftovers(
            database, storage_root=storage_root, settings_root=settings_root, clock=clock
        )
        self._first: list[Callable[[], Awaitable[object]]] = []
        self._also: dict[str, Callable[[], object]] = {}

    def also(self, name: str, tell: Callable[[], object]) -> None:
        """Have something in it as a document that the database has only in a form nobody can
        read. ``None`` if there is nothing to tell."""

        self._also[name] = tell

    def first(self, write: Callable[[], Awaitable[object]]) -> None:
        """Have somebody write down before each copy what would wait for a few minutes more."""

        self._first.append(write)

    async def make(self) -> Path:
        """Raises ``OSError`` if it cannot be written, for example on a full disk, and
        ``StorageError`` if nobody can read the database."""

        for write in self._first:
            await write()
        tables = await self._database.read(_all_tables)
        more = {name: said for name, tell in self._also.items() if (said := tell()) is not None}
        try:
            gone = await self._leftovers.there()
        except StorageError:
            # The table in which that stands is damaged, and the copy says so.
            gone = frozenset()
        now = self._clock.unix_ms()
        day = datetime.fromtimestamp(now / 1000).date().isoformat()
        path = self._storage / FOLDER / f"cortex-copy-{day}-{uuid4().hex[:8]}.json"
        await asyncio.to_thread(atomic_write_pieces, path, self._document(tables, more, gone, now))
        return path

    def tidy(self, now: float) -> None:
        """Remove the copies that nobody has fetched, and what is left of one half made."""

        for path in (self._storage / FOLDER).glob("cortex-copy-*"):
            try:
                if now - path.lstat().st_mtime > UNCLAIMED:
                    path.unlink()
            except OSError as error:
                logger.warning("A copy nobody has fetched is still there: %s", type(error).__name__)

    def _document(
        self, tables: Mapping[str, _Rows | None], more: Mapping[str, object],
        gone: Collection[Path], now: int,
    ) -> Iterator[str]:
        """The file, one piece after the other. The files that go into it can be large, so they
        are read when it is their turn. Those that were erased and are still there count as
        ``gone``."""

        there = kept_files(
            ("sessions", "derived", "policy", "consent"),
            storage_root=self._storage, settings_root=self._settings,
        )  # fmt: skip
        files = {name: path for name, path in there.items() if path not in gone}
        yield from _object(
            (
                ("about", [_text(_ABOUT)]),
                ("made_at_unix_ms", [_text(now)]),
                ("database", _object((name, _table(name, rows)) for name, rows in tables.items())),
                *((name, [_text(said)]) for name, said in more.items()),
                ("files", _object((name, [_text(_file(path))]) for name, path in files.items())),
            )
        )
        yield "\n"


# -- reading ----------------------------------------------------------------


def _all_tables(connection: sqlite3.Connection) -> dict[str, _Rows | None]:
    """What is in each table at this moment. ``None`` stands for one that is damaged."""

    there = {str(name) for (name,) in connection.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    return {name: _rows(connection, name) for name in WHAT if name in there}


def _rows(connection: sqlite3.Connection, table: str) -> _Rows | None:
    try:
        found = connection.execute(f"SELECT * FROM {table}")  # noqa: S608 - one of WHAT
        # There are no keys in the copy, and one lies among the records.
        return [row for row in map(dict, found) if table != "key_values" or row["key"] != DIGESTS]
    except sqlite3.DatabaseError as error:
        logger.error("%s is damaged and is not in the copy: %s", table, error)
        return None


def _file(path: Path) -> object:
    """What is in it: a document, or line after line."""

    if path.is_symlink() or not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return f"It cannot be read: {type(error).__name__}."
    return _unfolded(text) if path.suffix == ".json" else text.splitlines()


def _unfolded(text: object) -> object:
    """JSON as the document it is, or as mere text if somebody has damaged it."""

    try:
        return json.loads(str(text), parse_constant=str)
    except ValueError:
        return text


# -- writing ----------------------------------------------------------------


def _table(name: str, rows: _Rows | None) -> Iterator[str]:
    said: list[tuple[str, Iterable[str]]] = [("what", [_text(WHAT[name])])]
    if rows is None:
        said.append(("damaged", ["true"]))
    else:
        said.append(("rows", _array(_row(row) for row in rows)))
    yield from _object(said)


def _row(row: Mapping[str, object]) -> dict[str, object]:
    return {
        column: _unfolded(value) if column.endswith("_json") else value
        for column, value in row.items()
    }


def _object(parts: Iterable[tuple[str, Iterable[str]]]) -> Iterator[str]:
    before = "{\n"
    for name, value in parts:
        yield f"{before}{_text(name)}: "
        yield from value
        before = ",\n"
    yield "{}" if before == "{\n" else "\n}"


def _array(values: Iterable[object]) -> Iterator[str]:
    before = "[\n"
    for value in values:
        yield f"{before}{_text(value)}"
        before = ",\n"
    yield "[]" if before == "[\n" else "\n]"


def _text(value: object) -> str:
    """As JSON that a person can read. Half a character, left over where a title was cut, turns
    into a question mark."""

    written = json.dumps(value, ensure_ascii=False, default=bytes.hex)
    return written.encode("utf-8", "replace").decode("utf-8")


__all__ = ["FOLDER", "LEFT_OUT", "UNCLAIMED", "WHAT", "WholeCopy"]
