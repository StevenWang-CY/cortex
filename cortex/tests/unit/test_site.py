"""The website is made of the app's own parts, whole, small, and on its own."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path

import pytest

from cortex.scripts.build_site import DAY, PLANTED, REPOSITORY, ROOT, SITE, TELLING, THERE, build
from cortex.scripts.generate_view_contracts import CALENDAR
from cortex.services.presentation.day import compose_day
from cortex.storage.database import DEFAULT_SESSION_RETENTION_DAYS


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site") / "out"
    build(out)
    return out


def test_everything_it_names_is_there(site: Path) -> None:
    page, style = (site / "index.html").read_text(), (site / "site.css").read_text()
    assert "{{" not in page and "@import" not in style
    named = re.findall(r'(?:href|src|srcset)="([^"#]+)"', page) + re.findall(r'url\("([^"]+)"\)', style)
    for name in named:
        assert name.startswith(REPOSITORY) or (site / name).is_file(), name
    parts = set(re.findall(r'id="(\w+)"', page))
    assert set(re.findall(r'getElementById\("(\w+)"\)', (site / "site.js").read_text())) <= parts


def test_who_wants_it_is_led_to_how_it_is_installed(site: Path) -> None:
    """From both places on the page and from the top of the README, and that part is there."""

    page, readme = (site / "index.html").read_text(), (ROOT / "README.md").read_text()
    presses = re.findall(r'<a class="press[^"]*" href="([^"]+)">Install</a>', page)
    assert presses == [f"{REPOSITORY}#install"] * 2
    first = re.search(r"^\[([^\]]+)\]\(([^)]+)\)", readme, re.MULTILINE)
    assert first is not None and first.groups() == ("Install", "#install")
    assert "\n## Install\n" in readme


def test_nothing_is_fetched_from_elsewhere(site: Path) -> None:
    page = (site / "index.html").read_text()
    fetched = re.findall(r'<(?:script|link|img|source)[^>]*(?:src|href|srcset)="([^"]+)"', page)
    assert fetched and not [name for name in fetched if "//" in name]


def test_it_is_small(site: Path) -> None:
    files = [file for file in site.rglob("*") if file.is_file()]
    assert sum(file.stat().st_size for file in files) < 120 * 1024


def test_every_planted_mistake_is_on_the_page_and_only_a_few_of_them_at_first(site: Path) -> None:
    page = (site / "index.html").read_text()
    seen, _, behind_a_press = page.partition('<details class="others">')
    listed = [re.findall(r"<li>([^<]+)</li>", part) for part in (seen, behind_a_press)]
    assert set(TELLING) < set(PLANTED)
    assert [len(some) for some in listed] == [len(TELLING), len(PLANTED) - len(TELLING)]


def test_it_says_for_how_long_a_day_is_kept(site: Path) -> None:
    assert DEFAULT_SESSION_RETENTION_DAYS == 180
    assert "It stays on your own Macs for half a year, or until you erase it." in (site / "index.html").read_text()


def test_the_day_ends_in_the_words_of_the_app(site: Path) -> None:
    page = (site / "index.html").read_text()
    assert "The longest piece was one hour fifteen, from 14:20." in page
    assert "<strong>parser.py, line 88</strong><span>Begin tomorrow here</span>" in page


def test_the_window_beside_the_words_is_the_app_at_that_minute(site: Path) -> None:
    view, page = compose_day(THERE, CALENDAR, rev=1), (site / "index.html").read_text()
    assert CALENDAR.clock(THERE.now) == "11:19" and 'data-time="11:18"' in page
    [shown] = re.findall(r'<article class="app".*?</article>', page, re.DOTALL)
    for words in (view.title, view.detail, view.table.spoken, *(row.title for row in view.pick_up)):
        assert escape(words) in shown


def test_the_suggestion_says_what_became_of_each_step(site: Path) -> None:
    """At the right, in the place of where it is. So the script has to write that anew as well."""

    told = re.search(r'id="phases">(.*?)</script>', (site / "index.html").read_text(), re.DOTALL)
    assert told is not None
    phases = json.loads(told[1])
    where = {phase: [step["where"] for step in view["steps"]] for phase, view in phases.items()}
    assert where["done"] == where["proposed"] and where["undone"] == ["closed again"]
    assert "step.where" in (site / "site.js").read_text()


def test_the_page_tells_the_day_it_draws() -> None:
    """The hours at the edge of the page are those of the drawing at its end."""

    hours = re.findall(r'data-time="([\d:]+)"', (SITE / "page.html").read_text())
    minutes = [int(hour) * 60 + int(minute) for hour, minute in (time.split(":") for time in hours)]
    assert minutes == sorted(minutes)
    drawn = {CALENDAR.clock(moment) for stay in DAY.stays for moment in (stay.start, stay.end)}
    drawn |= {CALENDAR.clock(moment) for _, moment in DAY.marks}
    assert {hours[0], hours[-1], "11:18", "11:58", "12:42"} <= drawn & set(hours)
