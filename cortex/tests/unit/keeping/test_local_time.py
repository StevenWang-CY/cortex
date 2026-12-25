"""In which time zone this Mac is."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cortex.services.keeping import local_time
from cortex.services.keeping.local_time import this_mac
from cortex.tests.support.hours import it_is_in, make_it_noon, the_same_everywhere

NOON = datetime(2026, 7, 1, 12, tzinfo=UTC)


@pytest.fixture
def zone(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    with monkeypatch.context() as patch:
        yield patch
    the_same_everywhere()


def test_it_is_where_the_system_says_and_that_is_asked_anew(zone: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The system moves the link when somebody travels."""

    zone.delenv("TZ")
    zone.setattr(local_time, "_WHERE", str(link := tmp_path / "localtime"))
    for name in ("Asia/Shanghai", "Europe/Berlin"):
        link.unlink(missing_ok=True)
        link.symlink_to(f"/usr/share/zoneinfo/{name}")
        assert this_mac().zone == ZoneInfo(name), "with its name it knows when the clocks change"


def test_whoever_has_set_it_for_this_program_goes_first(zone: pytest.MonkeyPatch) -> None:
    zone.setenv("TZ", "America/New_York")
    assert this_mac().zone == ZoneInfo("America/New_York")


@pytest.mark.parametrize("name", ["<+0330>-3:30", ":Asia/Tehran"])
def test_one_that_python_has_no_name_for_still_has_its_hours(zone: pytest.MonkeyPatch, name: str) -> None:
    it_is_in(name)
    assert this_mac().zone.utcoffset(NOON) == timedelta(hours=3, minutes=30)


def test_a_test_has_the_same_hours_everywhere_and_it_can_be_noon(zone: pytest.MonkeyPatch) -> None:
    """No test may depend on where it runs and when."""

    now, by_utc = time.time(), time.gmtime
    assert this_mac().zone == ZoneInfo("UTC") and time.localtime(now)[:5] == by_utc(now)[:5]
    for hour in range(24):
        at = datetime(2026, 12, 25, hour, 36, tzinfo=UTC).timestamp()
        zone.setattr(time, "gmtime", lambda at=at: by_utc(at))
        make_it_noon()
        assert this_mac().moment(round(at * 1000)).hour == datetime.fromtimestamp(at).hour == 12
