"""The days as a file: complete, by the clock on the wall, and never half of it."""

from __future__ import annotations

import csv
import errno
import io
import json
import os
import resource
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cortex.apps.desktop_shell.views.days import export
from cortex.apps.desktop_shell.views.days.export import (
    COLUMNS,
    Damaged,
    as_json,
    as_table,
    save,
    why_not,
)
from cortex.libs.schemas.session_report import BreakRecord, SessionReport, SuggestionRecord
from cortex.services.presentation.words import Calendar

BERLIN = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(BERLIN)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 21, hour, minute, tzinfo=BERLIN)


def session(goal: str = "写完第二章, \"finally\"", start: datetime | None = None, end: datetime | None = None) -> SessionReport:
    start, end = start or at(8, 32), end or at(10, 15)
    return SessionReport(
        session_id="a", start_time=start, end_time=end, duration_seconds=0, goal_title=goal,
        suggestions=[
            SuggestionRecord(id="s", at=at(8, 49), title="The same error for eight minutes", became="turned_down"),
            SuggestionRecord(id="t", at=at(9), title="Eight pages", became="kept", said="One tab opened."),
        ],
        interventions_triggered=2, interventions_accepted=1, breaks_taken=1,
        break_records=[BreakRecord(started_at=at(9, 30), duration_seconds=290, completed=False)],
    )


def rows(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


# -- what is in it ----------------------------------------------------------


def test_a_spreadsheet_gets_a_line_for_everything_that_happened() -> None:
    found = rows(as_table([session()], CALENDAR))
    assert [tuple(row.values()) for row in found] == [
        ("2026-12-21 08:32", "2026-12-21 10:15", "103", "session", "写完第二章, \"finally\"", "", ""),
        ("2026-12-21 08:49", "", "", "suggestion", "The same error for eight minutes", "turned down", ""),
        ("2026-12-21 09:00", "", "", "suggestion", "Eight pages", "kept", "One tab opened."),
        ("2026-12-21 09:30", "", "5", "break", "breathing", "ended early", ""),
    ]
    assert tuple(found[0]) == COLUMNS


def test_what_was_only_counted_can_be_counted_in_the_spreadsheet() -> None:
    """Versions up to 0.6 kept no more of it. The page says "Three suggestions. You took two."."""

    old = SessionReport(
        session_id="a", start_time=at(8), end_time=at(9), duration_seconds=0, goal_title="talk",
        interventions_triggered=3, interventions_accepted=2, breaks_taken=1,
    )
    found = rows(as_table([old, session("later")], CALENDAR))
    assert [(row["from"], row["what"], row["words"], row["became"]) for row in found[:6]] == [
        ("2026-12-21 08:00", "session", "talk", ""), ("", "suggestion", "", "taken"),
        ("", "suggestion", "", "taken"), ("", "suggestion", "", "not taken"), ("", "break", "", ""),
        ("2026-12-21 08:32", "session", "later", ""),
    ]
    assert len(found) == 5 + 4


@pytest.mark.parametrize("goal", ["=1+1", "- finish chapter two", "+ reviewers", "@anna: answer", "\tindented"])
def test_a_spreadsheet_takes_no_goal_for_a_formula(goal: str) -> None:
    found = rows(as_table([session(goal)], CALENDAR))
    assert found[0]["words"] == f"'{goal}"
    assert json.loads(as_json([session(goal)]))["sessions"][0]["goal_title"] == goal, "a program gets it as it is"


@pytest.mark.parametrize("goal", ["answer - at last", "2 = 1 + 1", "'tis done", "«=»"])
def test_other_words_stay_as_they_are(goal: str) -> None:
    assert rows(as_table([session(goal)], CALENDAR))[0]["words"] == goal


def test_the_words_of_a_suggestion_are_no_formula_either() -> None:
    risky = session().model_copy(update={"suggestions": [
        SuggestionRecord(id="s", at=at(9), title='=HYPERLINK("http://x.example","open")', said="=1"),
    ]})
    assert {row["words"][0] + row["said"][:1] for row in rows(as_table([risky], CALENDAR))[1:2]} == {"''"}


def test_times_are_those_of_this_mac() -> None:
    zoned = session(start=datetime(2026, 12, 21, 13, 14, tzinfo=UTC), end=datetime(2026, 12, 21, 13, 44, tzinfo=UTC))
    naive = session(start=datetime(2026, 12, 21, 13, 14), end=datetime(2026, 12, 21, 13, 44))
    for report in (zoned, naive):
        first = rows(as_table([report], CALENDAR))[0]
        assert (first["from"], first["to"], first["minutes"]) == ("2026-12-21 14:14", "2026-12-21 14:44", "30")


def test_minutes_are_those_that_passed_when_the_clocks_changed_meanwhile() -> None:
    start, end = datetime(2026, 3, 29, 0, 30, tzinfo=UTC), datetime(2026, 3, 29, 1, 30, tzinfo=UTC)
    first = rows(as_table([session(start=start, end=end)], CALENDAR))[0]
    assert (first["from"], first["to"], first["minutes"]) == ("2026-03-29 01:30", "2026-03-29 03:30", "60")


def test_a_program_gets_everything_and_can_read_it_back() -> None:
    kept = [session(), session("plain")]
    read = json.loads(as_json(kept))["sessions"]
    assert [SessionReport.model_validate(one) for one in read] == kept
    assert "写完第二章" in as_json(kept), "as it was typed"


def test_no_sessions_are_a_file_without_sessions() -> None:
    assert rows(as_table([], CALENDAR)) == [] and as_table([], CALENDAR).strip() == ",".join(COLUMNS)
    assert json.loads(as_json([])) == {"sessions": []}


# -- writing it -------------------------------------------------------------


def test_the_file_is_there_and_a_spreadsheet_reads_chinese(tmp_path: Path) -> None:
    table, data = tmp_path / "days.csv", tmp_path / "days.json"
    save(table, "csv", [session()], CALENDAR)
    save(data, "json", [session()], CALENDAR)
    assert table.read_bytes().startswith(b"\xef\xbb\xbf"), "without this mark Excel shows it as noise"
    assert table.read_text(encoding="utf-8-sig") == as_table([session()], CALENDAR).replace("\r\n", "\n")
    assert data.read_text(encoding="utf-8") == as_json([session()])
    assert sorted(path.name for path in tmp_path.iterdir()) == ["days.csv", "days.json"], "and nothing beside them"


def test_another_file_of_that_name_is_replaced_whole(tmp_path: Path) -> None:
    path = tmp_path / "days.json"
    path.write_text("x" * 100_000, encoding="utf-8")
    save(path, "json", [], CALENDAR)
    assert json.loads(path.read_text(encoding="utf-8")) == {"sessions": []}


def test_a_folder_that_is_gone_is_said(tmp_path: Path) -> None:
    path = tmp_path / "gone" / "days.csv"
    with pytest.raises(OSError) as failed:
        save(path, "csv", [session()], CALENDAR)
    assert why_not(failed.value) == "That folder is not there any more." and not path.parent.exists()


def test_a_file_that_may_not_be_written_stays_as_it_is(tmp_path: Path) -> None:
    path = tmp_path / "days.csv"
    path.write_text("somebody's own", encoding="utf-8")
    path.chmod(0o400)
    with pytest.raises(OSError) as failed:
        save(path, "csv", [session()], CALENDAR)
    assert why_not(failed.value) == "Cortex may not write there."
    assert path.read_text(encoding="utf-8") == "somebody's own"


@contextmanager
def room_for(many: int) -> Iterator[None]:
    """Files cannot grow beyond so many bytes. The kernel writes as much as it can, and then no
    more: just like a disk that is full."""

    before = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (many, before[1]))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, before)


def test_half_a_file_is_no_file(tmp_path: Path) -> None:
    path = tmp_path / "days.json"
    with room_for(200), pytest.raises(OSError):
        save(path, "json", [session()], CALENDAR)
    assert not list(tmp_path.iterdir())


def test_the_file_of_last_week_is_still_there_if_the_new_one_finds_no_room(tmp_path: Path) -> None:
    path = tmp_path / "days.json"
    path.write_text("last week's export", encoding="utf-8")
    with room_for(200), pytest.raises(OSError) as failed:
        save(path, "json", [session()], CALENDAR)
    assert path.read_text(encoding="utf-8") == "last week's export"
    assert not isinstance(failed.value, Damaged) and "damaged" not in why_not(failed.value)


@pytest.mark.parametrize("many", [1, 1_000], ids=["shorter", "longer"])
def test_a_file_that_never_reached_the_disk_leaves_the_old_one_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, many: int
) -> None:
    """Some disks say only at the end that there was no room."""

    path, words, sync, failures = tmp_path / "days.json", "last week's export. " * many, os.fsync, [errno.ENOSPC]

    def late(file: int) -> None:
        if failures:
            raise OSError(failures.pop(), "No space left on device")
        sync(file)

    path.write_text(words, encoding="utf-8")
    monkeypatch.setattr(os, "fsync", late)
    with pytest.raises(OSError) as failed:
        save(path, "json", [session()], CALENDAR)
    assert why_not(failed.value) == "There is no room left on the disk."
    assert path.read_text(encoding="utf-8") == words


def test_that_the_old_file_could_not_be_put_back_is_said(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The disk was pulled out in the middle of it."""

    def write(file: io.FileIO, data: bytes) -> None:
        file.write(data[:7])
        raise OSError(errno.ENOSPC, "No space left on device")

    path = tmp_path / "days.json"
    path.write_text("last week's export", encoding="utf-8")
    monkeypatch.setattr(export, "_write", write)
    with pytest.raises(OSError) as failed:
        save(path, "json", [session()], CALENDAR)
    assert why_not(failed.value) == "There is no room left on the disk. The one that was there is damaged."


@pytest.mark.parametrize("error", [ValueError("?"), OSError("?"), OSError(errno.EIO, "?")])
def test_what_nobody_can_explain_is_not_explained(error: Exception) -> None:
    assert why_not(error) == "The file could not be written."


def test_every_reason_is_a_sentence() -> None:
    assert all(why.endswith(".") and why[0].isupper() for why in export._REASONS.values())
