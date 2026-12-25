"""Somebody comes from version 0.6. What they had is there, once, and nothing is asked twice."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from cortex.libs.config.settings import CortexConfig, StorageConfig
from cortex.libs.schemas.views import DaysView
from cortex.libs.utils.platform import get_config_dir
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import until

HOUR = timedelta(hours=1)


def _was_kept(folder: Path, name: str, start: datetime, hours: float) -> None:
    """A session as 0.6 wrote it: from the start of Cortex to its end, whoever was there."""

    (folder / "sessions").mkdir(parents=True, exist_ok=True)
    end = start + hours * HOUR
    (folder / "sessions" / f"session_{name}.json").write_text(
        json.dumps(
            {
                "schema_version": 1, "session_id": name, "start_time": start.isoformat(),
                "end_time": end.isoformat(), "duration_seconds": hours * 3600,
                "goal_title": "finish the parser", "mean_hr": 71.5, "golden_hour_start": 9,
                "interventions_triggered": 3, "interventions_accepted": 1, "breaks_taken": 1,
            }
        ),
        encoding="utf-8",
    )  # fmt: skip


@pytest.fixture
def mac(tmp_path: Path) -> Mac:
    mac = Mac(tmp_path)
    now = datetime.fromtimestamp(mac.clock.unix_ms() / 1000, UTC)
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    _was_kept(tmp_path, "aaaa1111", noon - timedelta(days=2), 3)
    _was_kept(tmp_path, "bbbb2222", noon - timedelta(days=1), 2)
    (tmp_path / "sessions" / "session_1899990000.jsonl").write_text("{}\n", encoding="utf-8")
    return mac


async def _days(mac: Mac) -> DaysView:
    before = len(mac.window.told("DAYS_VIEW"))
    mac.window.say("REQUEST_DAYS")
    await until(lambda: len(mac.window.told("DAYS_VIEW")) > before)
    return DaysView.model_validate(mac.window.told("DAYS_VIEW")[-1])


async def test_the_days_are_there_and_what_they_were_about(mac: Mac) -> None:
    await mac.begins()
    days = await _days(mac)
    assert [day.total for day in days.days] == ["2 h 00", "3 h 00"]
    mac.window.say("REQUEST_SESSIONS", day=days.days[0].date)
    kept = await mac.window.hears("SESSIONS")
    [session] = kept["sessions"]
    assert (session["goal_title"], session["interventions_triggered"]) == ("finish the parser", 3)
    assert kept["unreadable"] == 0
    await mac.ends()


async def test_the_goals_are_there_and_the_file_they_were_in_goes(tmp_path: Path) -> None:
    """A goal goes when newer ones take its place. In there it would stay for good."""

    get_config_dir().mkdir(parents=True, exist_ok=True)
    file = get_config_dir() / "goals.json"
    file.write_text(
        json.dumps({"goals": [{"title": "A thesis", "last_used_at": "2026-01-01T10:00:00+00:00"}]})
    )
    clock = None
    for _ in range(2):
        mac = Mac(tmp_path, clock=clock)
        await mac.begins()
        assert mac.window.day.recent_goals == ("A thesis",)
        assert not file.exists()
        await mac.ends()
        clock = mac.clock


async def test_whoever_comes_back_after_months_finds_their_days_too(tmp_path: Path) -> None:
    """A day is there for as long as its sessions are, and goes with them in the daily round."""

    async def is_there(mac: Mac) -> tuple[int, int]:
        read = mac.daemon.home.database.read
        [rows] = await read(lambda c: c.execute("SELECT count(*) FROM session_aggregates").fetchone())
        return len((await _days(mac)).days), rows

    mac = Mac(tmp_path)
    now = datetime.fromtimestamp(mac.clock.unix_ms() / 1000, UTC)
    for days in (100, 179, 181):
        _was_kept(tmp_path, f"{days:08}", now - timedelta(days=days), 2)
    await mac.begins()
    assert await is_there(mac) == (3, 3)
    await mac.daemon.home.maintenance.enforce_retention()
    assert await is_there(mac) == (2, 2)
    await mac.ends()
    again = Mac(tmp_path, clock=mac.clock)
    await again.begins()
    assert await is_there(again) == (2, 2)
    await again.ends()


async def test_what_is_erased_after_that_does_not_come_back(mac: Mac, tmp_path: Path) -> None:
    await mac.begins()
    assert len((await _days(mac)).days) == 2
    await mac.daemon.home.maintenance.erase(("derived",))
    assert (await _days(mac)).days == ()
    await mac.ends()
    again = Mac(tmp_path, clock=mac.clock)
    await again.begins()
    assert (await _days(again)).days == ()
    await again.ends()


async def test_a_file_that_nobody_can_read_costs_no_other_day(mac: Mac, tmp_path: Path) -> None:
    (tmp_path / "sessions" / "session_cccc3333.json").write_text("{", encoding="utf-8")
    await mac.begins()
    assert len((await _days(mac)).days) == 2
    await mac.ends()


def test_a_new_installation_begins_with_nothing(tmp_path: Path) -> None:
    CortexDaemon(CortexConfig(storage=StorageConfig(path=str(tmp_path / "data"))))
    assert not (tmp_path / "data").exists(), "to build it writes nothing"
