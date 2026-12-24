"""A session is one stay with one goal, and nothing of it is lost or counted twice."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from cortex.libs.schemas.session_report import BreakRecord, SessionReport
from cortex.services.keeping.session_files import Found, SessionFiles
from cortex.services.keeping.sessions import Ending, Sessions
from cortex.storage.database import SQLiteDatabase
from cortex.tests.support.shelf import Room
from cortex.tests.unit.keeping.conftest import HERE, Time, at

TODAY = date(2026, 12, 22)


class Drawer(Room):
    """Keeps sessions as the disk does: by name, the latest version of each."""

    def __init__(self) -> None:
        super().__init__()
        self.kept: dict[str, str] = {}
        self.writes = 0
        self.damaged: tuple[int, ...] = ()

    async def keep(self, report: SessionReport) -> None:
        if self.broken:
            raise OSError("the disk is full")
        self.writes += 1
        self.kept[report.session_id] = report.model_dump_json()

    async def erase_between(self, first: int, until: int) -> None:
        reports = {name: SessionReport.model_validate_json(kept) for name, kept in self.kept.items()}
        self.kept = {
            name: self.kept[name] for name, report in reports.items()
            if not (first <= _ms(report.start_time) < until and _ms(report.end_time) <= until)
        }  # fmt: skip

    async def between(self, start: int, end: int) -> Found:
        reports = [SessionReport.model_validate_json(kept) for kept in self.kept.values()]
        here = [r for r in reports if start <= r.start_time.timestamp() * 1000 < end]
        return Found(tuple(sorted(here, key=lambda r: r.start_time)), self.damaged)


class Life:
    """A person who comes, works on something, and goes."""

    def __init__(self, clock: Time, drawer: Drawer) -> None:
        self.clock = clock
        self.drawer = drawer
        self.stay: tuple[int, int] | None = None
        self.goal = ""
        self.sessions = self.begin()

    def begin(self) -> Sessions:
        return Sessions(
            self.drawer, self.clock, lambda: HERE, stay=lambda: self.stay, goal=lambda: self.goal
        )

    def comes(self) -> None:
        self.stay = (self.clock.unix_ms(), self.clock.unix_ms())
        self.sessions.look()

    def wants(self, goal: str) -> None:
        self.goal = goal
        self.sessions.look()

    async def works(self, minutes: int) -> None:
        for _ in range(minutes):
            self.clock.passes(1)
            assert self.stay is not None
            self.stay = (self.stay[0], self.clock.unix_ms())
            self.sessions.look()
        await self.sessions.keep()

    def goes(self) -> None:
        self.stay = None
        self.sessions.look()

    async def told(self) -> list[tuple[int, int, str | None]]:
        return [
            (_ms(report.start_time), _ms(report.end_time), report.goal_title)
            for report in (await self.sessions.of(TODAY)).reports
        ]


def _ms(moment: datetime) -> int:
    return round(moment.timestamp() * 1000)


@pytest.fixture
def drawer() -> Drawer:
    return Drawer()


@pytest.fixture
def life(clock: Time, drawer: Drawer) -> Life:
    return Life(clock, drawer)


async def test_a_stay_is_a_session(life: Life) -> None:
    life.goal = "Thesis"
    life.comes()
    await life.works(40)
    assert await life.told() == [(at(14), at(14, 40), "Thesis")]
    life.goes()
    life.clock.passes(60)
    life.comes()
    await life.works(10)
    assert await life.told() == [(at(14), at(14, 40), "Thesis"), (at(15, 40), at(15, 50), "Thesis")]


async def test_another_goal_is_another_session(life: Life) -> None:
    life.goal = "Thesis"
    life.comes()
    await life.works(40)
    life.wants("Taxes")
    await life.works(20)
    life.wants("")
    await life.works(5)
    assert await life.told() == [
        (at(14), at(14, 40), "Thesis"), (at(14, 40), at(15), "Taxes"), (at(15), at(15, 5), None),
    ]  # fmt: skip


async def test_the_same_goal_in_other_letters_is_the_same(life: Life) -> None:
    life.goal = "thesis"
    life.comes()
    await life.works(20)
    life.wants("Thesis")
    await life.works(20)
    assert await life.told() == [(at(14), at(14, 40), "Thesis")]


@pytest.mark.parametrize(("after", "sessions"), [(5, 1), (30, 2)])
async def test_whoever_says_early_what_they_came_for_has_come_for_it(
    life: Life, after: int, sessions: int
) -> None:
    life.comes()
    await life.works(after)
    life.wants("Thesis")
    await life.works(20)
    told = await life.told()
    assert (len(told), told[-1][2]) == (sessions, "Thesis")


async def test_somebody_who_only_passes_by_has_no_session(life: Life) -> None:
    life.comes()
    life.goes()
    assert (await life.told(), life.drawer.kept) == ([], {})


# -- what came of it --------------------------------------------------------


async def test_what_was_suggested_is_noted_with_what_became_of_it(life: Life) -> None:
    life.comes()
    await life.works(5)
    life.sessions.suggested("one", "The same error for eight minutes")
    life.sessions.suggested("two", "Three videos")
    life.sessions.became("one", Ending("undone", "Undone. Everything is back as it was."))
    [report] = (await life.sessions.of(TODAY)).reports
    assert [(s.title, s.became) for s in report.suggestions] == [
        ("The same error for eight minutes", "undone"), ("Three videos", None),
    ]  # fmt: skip
    assert (report.interventions_triggered, report.interventions_accepted) == (2, 1)


async def test_a_decision_after_the_session_still_belongs_to_it(life: Life) -> None:
    life.comes()
    await life.works(5)
    life.sessions.suggested("one", "The same error for eight minutes")
    life.goes()
    await life.sessions.keep()
    life.clock.passes(30)
    life.sessions.became("one", Ending("kept", "Done. One tab opened.", since=at(14, 5)))
    await life.sessions.keep()
    [kept] = (await life.drawer.between(at(0), at(23))).reports
    assert kept.suggestions[0].became == "kept"


async def test_an_end_that_comes_days_later_in_another_process_is_written_down_too(
    life: Life,
) -> None:
    """The editor that has to take it back was closed all the time."""

    life.comes()
    await life.works(5)
    suggested = life.clock.unix_ms()
    life.sessions.suggested("one", "The same error for eight minutes")
    life.sessions.became(
        "one", Ending("undone", "Taking it back. VS Code isn’t connected.", suggested, over=False)
    )
    await life.sessions.close()
    life.clock.passes(3 * 24 * 60)
    life.stay = None
    life.sessions = life.begin()
    await life.sessions.load()
    writes = life.drawer.writes
    last = Ending("undone", "Undone. Everything is back as it was.", suggested)
    life.sessions.became("one", last)
    life.sessions.became("nobody knows this one", last)
    await life.sessions.keep()
    [report] = (await life.sessions.of(TODAY)).reports
    assert report.suggestions[0].said == last.said
    assert (report.interventions_accepted, life.drawer.writes) == (1, writes + 1)
    await life.sessions.keep()
    assert life.drawer.writes == writes + 1


async def test_words_that_do_not_fit_are_cut(life: Life) -> None:
    life.comes()
    life.sessions.suggested("one", "The same error for eight minutes")
    life.sessions.became("one", Ending("failed", "It did not work. " * 40))
    [report] = (await life.sessions.of(TODAY)).reports
    assert len(report.suggestions[0].said) == 400 and report.suggestions[0].said.endswith("…")


async def test_a_break_is_noted(life: Life) -> None:
    life.comes()
    await life.works(50)
    life.sessions.break_offered()
    life.sessions.break_taken(
        BreakRecord(started_at=datetime.now(UTC), duration_seconds=120)
    )
    [report] = (await life.sessions.of(TODAY)).reports
    assert (report.breaks_recommended, report.breaks_taken) == (1, 1)
    assert report.break_records[0].duration_seconds == 120


# -- which day it belongs to --------------------------------------------------


async def test_whoever_works_past_four_in_the_morning_is_still_at_it(life: Life) -> None:
    """The line draws the whole stay on the day on which it began. So does the list below it."""

    life.clock.passes(round((at(3, day=23) - life.clock.unix_ms()) / 60_000))  # three in the morning
    life.goal = "Thesis"
    life.comes()
    await life.works(90)
    life.wants("Slides")
    await life.works(30)
    tomorrow = TODAY + timedelta(days=1)
    for _ in range(2):  # while it goes on, and once it is on the disk
        goals = [report.goal_title for report in (await life.sessions.of(TODAY)).reports]
        assert goals == ["Thesis", "Slides"]
        assert (await life.sessions.of(tomorrow)).reports == ()
        await life.sessions.close()
        life.sessions = life.begin()


async def test_what_was_kept_and_cannot_be_read_any_more_is_counted(life: Life) -> None:
    life.drawer.damaged = (at(9), at(4, day=23))
    assert (await life.sessions.of(TODAY)).unreadable == 1, "the other one is from tomorrow"


# -- on the disk ------------------------------------------------------------


async def test_a_quick_restart_goes_on_with_the_same_session(life: Life) -> None:
    life.goal = "Thesis"
    life.comes()
    await life.works(10)
    life.sessions.suggested("one", "The same error for eight minutes")
    await life.sessions.close()
    life.clock.passes(1)
    life.sessions = life.begin()
    await life.sessions.load()
    await life.works(10)
    life.sessions.became("one", Ending("kept", "Done. One tab opened."))
    [report] = (await life.sessions.of(TODAY)).reports
    assert (_ms(report.start_time), _ms(report.end_time)) == (at(14), at(14, 21))
    assert report.suggestions[0].became == "kept"


async def test_a_session_of_an_older_version_is_not_gone_on_with(life: Life) -> None:
    life.comes()
    await life.works(10)
    await life.sessions.close()
    [name] = life.drawer.kept
    older = {**json.loads(life.drawer.kept[name]), "schema_version": 1}
    del older["stay_since"]  # They knew no stays.
    life.drawer.kept[name] = json.dumps(older)
    life.sessions = life.begin()
    await life.sessions.load()
    await life.works(1)
    assert len(await life.told()) == 2


async def test_it_is_written_down_while_it_goes_on_and_not_again_without_news(
    life: Life, drawer: Drawer
) -> None:
    life.comes()
    writing = asyncio.create_task(life.sessions.run())
    for _ in range(20):
        life.clock.passes(1)
        assert life.stay is not None
        life.stay = (life.stay[0], life.clock.unix_ms())
        life.sessions.changed()
        await asyncio.sleep(0.001)
    assert 4 <= drawer.writes <= 5
    writes = drawer.writes
    await life.sessions.keep()
    await life.sessions.keep()
    assert drawer.writes == writes + 1
    writing.cancel()


async def test_a_full_disk_loses_nothing(life: Life, drawer: Drawer) -> None:
    drawer.broken = True
    life.comes()
    await life.works(5)
    assert (drawer.kept, len(drawer.waiting)) == ({}, 1)
    await drawer.works_again()
    assert len(drawer.kept) == 1, "nobody has to do anything for that"
    await life.sessions.close()
    assert len(drawer.kept) == 1


async def test_what_was_erased_does_not_come_back(life: Life, drawer: Drawer) -> None:
    life.comes()
    await life.works(30)
    async with life.sessions.forget():
        drawer.kept.clear()
    await life.sessions.keep()
    assert drawer.kept == {}
    await life.works(10)
    assert await life.told() == [(at(14, 30), at(14, 40), None)]


async def test_what_was_before_a_moment_can_be_erased_alone(life: Life, drawer: Drawer) -> None:
    """Of the session that went on then only what came later stays."""

    life.goal = "Thesis"
    life.comes()
    await life.works(20)
    life.wants("Taxes")
    await life.works(10)
    life.sessions.suggested("early", "One")
    life.sessions.break_taken(BreakRecord(started_at=datetime.fromtimestamp(at(14, 30) / 1000, UTC), duration_seconds=60))
    await life.works(30)
    life.sessions.suggested("late", "Two")
    await life.sessions.forget_between(0, at(14, 40))
    assert await life.told() == [(at(14, 40), at(15), "Taxes")]
    await life.works(5)
    assert await life.told() == [(at(14, 40), at(15, 5), "Taxes")] and len(drawer.kept) == 1
    [report] = (await life.sessions.of(TODAY)).reports
    assert ([one.id for one in report.suggestions], report.break_records) == (["late"], [])


async def test_one_day_can_be_erased_and_the_days_beside_it_stay_whole(
    life: Life, drawer: Drawer, clock: Time
) -> None:
    for goal in ("before", "private", "private, too", "after"):
        life.goal = goal
        life.comes()
        life.sessions.suggested(f"about {goal}", f"{goal}?")
        await life.works(30)
        life.goes()
        if goal != "private":
            clock.passes(24 * 60 - 30 * (3 if goal == "private, too" else 1))
        else:
            clock.passes(30)
    kept = dict(drawer.kept)
    await life.sessions.keep()
    first = at(4, 0, 23)
    await life.sessions.forget_between(first, at(4, 0, 24))
    assert len(kept) == 4 and "private" not in str(drawer.kept)
    assert len(drawer.kept) == 2 and drawer.kept.items() <= kept.items()
    # What became of something on that day has no session any more in which it could stand.
    life.sessions.became("about private", Ending("kept", "Opened", since=at(14, 10, 23)))
    await life.sessions.keep()
    assert "private" not in str(drawer.kept) and drawer.waiting == {}


async def test_of_a_night_that_went_on_after_it_the_rest_is_left(life: Life, drawer: Drawer, clock: Time) -> None:
    """On the disk alone, and also where it goes on now."""

    clock.passes(13 * 60 + 40)  # 3:40
    life.goal = "Thesis"
    life.comes()
    life.sessions.suggested("early", "One")
    await life.works(40)
    life.sessions.suggested("late", "Two")
    await life.sessions.keep()
    another = life.begin()
    for sessions in (another, life.sessions):
        await sessions.forget_between(at(4), at(4, 0, 23))
        [report] = (await life.sessions.of(date(2026, 12, 23))).reports
        assert (_ms(report.start_time), _ms(report.end_time)) == (at(4, 0, 23), at(4, 20, 23))
        assert _ms(report.stay_since or report.end_time) == at(4, 0, 23)
        assert [one.id for one in report.suggestions] == ["late"]


async def test_a_file_that_somebody_deletes_does_not_come_back(life: Life, drawer: Drawer) -> None:
    life.goal = "Thesis"
    life.comes()
    life.sessions.suggested("one", "?")
    await life.works(20)
    life.goes()
    await life.sessions.keep()
    drawer.kept.clear()
    assert await life.told() == []
    life.sessions.became("one", Ending("kept", "Opened", since=at(14)))
    await life.sessions.keep()
    assert drawer.kept == {} and await life.told() == []


# -- files ------------------------------------------------------------------


@pytest.fixture
async def files(tmp_path: Path) -> AsyncIterator[SessionFiles]:
    database = SQLiteDatabase(tmp_path / "cortex.sqlite3")
    yield SessionFiles(tmp_path / "sessions", database, most_mb=500)
    await database.close()


def report(name: str, hour: int, goal: str = "Thesis") -> SessionReport:
    start = datetime.fromtimestamp(at(hour) / 1000, UTC)
    return SessionReport(
        session_id=name, start_time=start, end_time=start, duration_seconds=0, goal_title=goal
    )


async def test_a_session_is_found_by_when_it_began(files: SessionFiles, tmp_path: Path) -> None:
    for name, hour in (("late", 16), ("early", 9), ("noon", 12)):
        await files.keep(report(name, hour))
    await files.keep(report("noon", 12, "Lunch"))
    assert [r.session_id for r in (await files.between(at(9), at(16))).reports] == ["early", "noon"]
    assert [r.goal_title for r in (await files.between(at(12), at(13))).reports] == ["Lunch"]
    assert sorted(path.name for path in (tmp_path / "sessions").iterdir()) == [
        "session_early.json", "session_late.json", "session_noon.json",
    ]  # fmt: skip


async def test_all_that_stands_for_a_session_goes_with_it(
    files: SessionFiles, tmp_path: Path
) -> None:
    for name, hour in (("one", 9), ("two", 12), ("three", 15)):
        await files.keep(report(name, hour))
    for ending in ("jsonl", "md"):
        (tmp_path / "sessions" / f"session_two.{ending}").write_text("something")
    await files.erase_between(at(12), at(15))
    assert sorted(path.name for path in (tmp_path / "sessions").iterdir()) == [
        "session_one.json", "session_three.json",
    ]  # fmt: skip
    assert [r.session_id for r in (await files.between(0, at(23))).reports] == ["one", "three"]


async def test_a_file_that_is_gone_or_damaged_costs_no_other(
    files: SessionFiles, tmp_path: Path
) -> None:
    for name in ("one", "two", "three"):
        await files.keep(report(name, 9))
    (tmp_path / "sessions" / "session_one.json").unlink()
    (tmp_path / "sessions" / "session_two.json").write_text("{")
    found = await files.between(at(9), at(10))
    assert [r.session_id for r in found.reports] == ["three"]
    assert found.damaged == (at(9),), "the one that is gone was deleted by somebody"


async def test_a_session_of_an_older_version_can_still_be_read(
    files: SessionFiles, tmp_path: Path
) -> None:
    await files.keep(report("old", 9))
    path = tmp_path / "sessions" / "session_old.json"
    old = {"schema_version": 1, "time_in_flow_seconds": 60, "golden_hour_start": 9, "mean_hr": 70}
    path.write_text(json.dumps({**json.loads(path.read_text()), **old}))
    [kept] = (await files.between(at(9), at(10))).reports
    assert (kept.schema_version, kept.time_in_flow_seconds, kept.suggestions) == (1, 60, [])


async def test_if_a_session_does_not_fit_any_more_the_oldest_go(tmp_path: Path) -> None:
    """A megabyte for all of them. Those of versions up to 0.6 are large, and count too."""

    folder = tmp_path / "sessions"
    folder.mkdir()
    for number, name in enumerate(("session_1.jsonl", "session_2.json", "session_3.json")):
        (folder / name).write_bytes(b"x" * 400_000)
        os.utime(folder / name, (number, number))
    (folder / "notes.txt").write_bytes(b"x" * 4_000_000)

    database = SQLiteDatabase(tmp_path / "data" / "cortex.sqlite3")
    async with asyncio.timeout(5):
        await SessionFiles(folder, database, most_mb=1).keep(report("new", 9))
    await database.close()
    left = {path.name for path in folder.iterdir()}
    assert left == {"session_2.json", "session_3.json", "session_new.json", "notes.txt"}
