"""What this Mac has kept of all days, as a file: for a spreadsheet, or for a program. No Qt.

The page asks where the file goes and says so with ``export_wanted``. Whoever has the
reports calls :func:`save`, and tells the page how it went: with :func:`why_not`, if it failed.
"""

from __future__ import annotations

import csv
import errno
import io
import json
import os
from collections.abc import Iterable, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from cortex.apps.desktop_shell.views.days.story import only_counted
from cortex.libs.schemas.session_report import SessionReport
from cortex.services.presentation.words import Calendar

Kind = Literal["csv", "json"]

COLUMNS: Final = ("from", "to", "minutes", "what", "words", "became", "said")

_NO_ROOM: Final = "There is no room left on the disk."
_NOT_ALLOWED: Final = "Cortex may not write there."
_GONE: Final = "That folder is not there any more."
_REASONS: Final = {
    errno.ENOSPC: _NO_ROOM, errno.EDQUOT: _NO_ROOM, errno.ENOENT: _GONE, errno.ENOTDIR: _GONE,
    errno.EACCES: _NOT_ALLOWED, errno.EPERM: _NOT_ALLOWED, errno.EROFS: _NOT_ALLOWED,
}


class Damaged(OSError):
    """Neither could the file be written, nor the one that was there be put back."""


def save(path: Path, kind: Kind, reports: Sequence[SessionReport], calendar: Calendar) -> None:
    """Write the file, as :func:`put` does."""

    # At the beginning of a table this mark tells a spreadsheet that the text may be Chinese.
    text = "\ufeff" + as_table(reports, calendar) if kind == "csv" else as_json(reports)
    put(path, text.encode())


def put(path: Path, data: bytes) -> None:
    """Write a file. Raises ``OSError`` if that fails, and then all is as it was before: no half
    of it is there, and a file of that name has its old words.

    It is written where the person said and nowhere else, not even for a moment: macOS lets
    Cortex into a folder only for the very file that was chosen there.
    """

    if path.exists():
        _write_over(path, data)
        return
    with path.open("wb", buffering=0) as file:
        try:
            _write(file, data)
        except OSError:
            with suppress(OSError):
                path.unlink()
            raise


def _write_over(path: Path, data: bytes) -> None:
    """The old file is not emptied first: whatever fails, it can be put back."""

    with path.open("rb") as before:
        old, size = before.read(len(data)), path.stat().st_size
    with path.open("r+b", buffering=0) as file:
        try:
            _write(file, data)
        except OSError as error:
            try:
                _write(file, old)
                file.truncate(size)
            except OSError:
                raise Damaged(error.errno, "The old file is damaged") from error
            raise
        file.truncate(len(data))


def _write(file: io.FileIO, data: bytes) -> None:
    """These bytes at the beginning of the file, and really on the disk."""

    left = memoryview(data)
    file.seek(0)
    while left:
        left = left[file.write(left) :]
    os.fsync(file.fileno())


def why_not(error: Exception) -> str:
    """The reason in one sentence, for the person."""

    why = _REASONS.get(getattr(error, "errno", None) or 0, "The file could not be written.")
    return f"{why} The one that was there is damaged." if isinstance(error, Damaged) else why


def as_json(reports: Iterable[SessionReport]) -> str:
    """Everything, as it is kept."""

    kept = [report.model_dump(mode="json") for report in reports]
    return json.dumps({"sessions": kept}, ensure_ascii=False, indent=2) + "\n"


def as_table(reports: Iterable[SessionReport], calendar: Calendar) -> str:
    """A line for each session, and one for everything that happened during it."""

    written = io.StringIO()
    table = csv.writer(written)
    table.writerow(COLUMNS)
    for report in reports:
        start, end = report.start_time, report.end_time
        table.writerow((
            _time(start, calendar), _time(end, calendar), _minutes((end - start).total_seconds()),
            "session", _words(report.goal_title), "", "",
        ))
        for one in report.suggestions:
            became = (one.became or "").replace("_", " ")
            table.writerow((
                _time(one.at, calendar), "", "", "suggestion", _words(one.title), became, _words(one.said),
            ))
        for rest in report.break_records:
            table.writerow((
                _time(rest.started_at, calendar), "", _minutes(rest.duration_seconds),
                "break", "breathing", "" if rest.completed else "ended early", "",
            ))
        table.writerows(_only_counted(report))
    return written.getvalue()


def _only_counted(report: SessionReport) -> Iterable[tuple[str, ...]]:
    """Of these nobody has kept when they were, but they have to be there if somebody counts."""

    counted = only_counted(report)
    for index in range(counted.suggestions):
        taken = "taken" if index < counted.taken else "not taken"
        yield "", "", "", "suggestion", "", taken, ""
    for _ in range(counted.breaks):
        yield "", "", "", "break", "", "", ""


def _words(text: str | None) -> str:
    """A spreadsheet takes some first letters for a formula, and an apostrophe for "this is text"."""

    return f"'{text}" if text and text[0] in "=+-@\t\r" else text or ""


def _time(moment: datetime, calendar: Calendar) -> str:
    """What the clock on the wall showed, in a form that every spreadsheet takes for a time."""

    aware = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return aware.astimezone(calendar.zone).strftime("%Y-%m-%d %H:%M")


def _minutes(seconds: float) -> int:
    """How long it really was, whatever the clocks did meanwhile."""

    return round(max(0.0, seconds) / 60)


__all__ = ["COLUMNS", "Damaged", "Kind", "as_json", "as_table", "put", "save", "why_not"]
