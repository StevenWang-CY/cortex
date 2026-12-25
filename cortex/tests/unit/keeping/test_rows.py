"""A handful of pages to go on with, each of them once."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.services.keeping.rows import MOST, Rows
from cortex.tests.unit.keeping.conftest import at

HOUR = 3_600_000


def visit(name: str, ago: int = 0, **changed: Any) -> dict[str, Any]:
    """What a browser says about one page."""

    return {
        "content_id": name, "platform": "youtube", "content_type": "video", "title": f"The {name}",
        "url": f"https://example.com/{name}", "position_description": "29 min left",
        "duration_spent_s": 600, "last_visited": at(14) - ago * HOUR, "completion_pct": 40, **changed,
    }  # fmt: skip


def titles(rows: Rows, now: int = at(14)) -> list[str]:
    return [page.title for page in rows.latest(now)]


def test_the_latest_pages_come_first() -> None:
    rows = Rows()
    assert rows.hear([visit("talk", 3), visit("paper", 1)])
    [paper, talk] = rows.latest(at(14))
    assert (paper.title, paper.detail, paper.url) == (
        "The paper", "29 min left", "https://example.com/paper",
    )  # fmt: skip
    assert (paper.step.action_type, paper.step.target) == ("open_url", paper.url)
    assert talk.title == "The talk"


def test_there_are_never_more_than_a_handful() -> None:
    rows = Rows()
    rows.hear([visit(f"page {n}", n) for n in range(9)])
    assert titles(rows) == [f"The page {n}" for n in range(MOST)]


@pytest.mark.parametrize("change", [{"completion_pct": 95}, {"last_visited": at(13) - 7 * 24 * HOUR}])
def test_what_is_finished_or_forgotten_is_not_offered(change: dict[str, Any]) -> None:
    rows = Rows()
    rows.hear([visit("talk", **change), visit("paper")])
    assert titles(rows) == ["The paper"]


def test_the_same_page_in_two_browsers_is_one_and_the_later_visit_counts() -> None:
    rows = Rows()
    rows.hear([visit("talk", 1, position_description="20 min left")])
    rows.hear([visit("talk", 5, position_description="40 min left"), visit("paper", 2)])
    assert [(page.title, page.detail) for page in rows.latest(at(14))] == [
        ("The talk", "20 min left"), ("The paper", "29 min left"),
    ]  # fmt: skip


def test_a_page_that_was_finished_elsewhere_goes() -> None:
    rows = Rows()
    rows.hear([visit("talk", 2)])
    rows.hear([visit("talk", 1, completion_pct=100)])
    assert titles(rows) == []


def test_the_same_again_is_no_news() -> None:
    rows = Rows()
    assert rows.hear([visit("talk")])
    assert not rows.hear([visit("talk")])
    assert not rows.hear([])


@pytest.mark.parametrize(
    "said",
    [
        None, {}, "talk", [None], [{}], [{"content_id": "talk"}],
        [visit("talk", url="javascript:alert(1)")], [visit("talk", url="file:///etc/passwd")],
        [visit("talk", url="https://")], [visit("talk", url="https://[broken")],
        [visit("talk", completion_pct=900)], [visit("talk", title=3)],
    ],
)  # fmt: skip
def test_nonsense_from_a_browser_is_no_row(said: object) -> None:
    rows = Rows()
    rows.hear(said)
    assert titles(rows) == []


def test_nothing_that_a_page_is_called_gets_into_the_log(caplog: pytest.LogCaptureFixture) -> None:
    Rows().hear([visit("talk", title="A private matter", completion_pct=900)])
    assert caplog.records and "private" not in caplog.text


def test_long_titles_are_cut_and_a_page_without_one_is_called_by_its_site() -> None:
    rows = Rows()
    rows.hear([visit("talk", title="a  b " * 100), visit("paper", 1, title=" ")])
    [talk, paper] = titles(rows)
    assert (len(talk) <= 160, talk[:7], paper) == (True, "a b a b", "example.com")


async def test_what_was_erased_is_not_offered_any_more() -> None:
    rows = Rows()
    rows.hear([visit("talk")])
    async with rows.forget():
        pass
    assert titles(rows) == []


async def test_of_a_day_that_was_erased_no_page_is_offered() -> None:
    rows = Rows()
    rows.hear([visit("talk", 36), visit("paper", 30), visit("film", 2)])
    await rows.forget_between(at(4, day=21), at(4))
    assert titles(rows) == ["The film", "The talk"]


def test_under_a_goal_there_is_no_film_that_has_nothing_to_do_with_it() -> None:
    goal = ["Write the parser"]
    rows = Rows(goal=lambda: goal[0])
    rows.hear([
        visit("film", title="Slow Horses: the ten best scenes"),
        visit("talk", 1, title="How a parser reads"),
        visit("paper", 2, title="Expression grammars", content_type="pdf"),
    ])  # fmt: skip
    assert titles(rows) == ["How a parser reads", "Expression grammars"]
    goal[0] = ""
    assert len(titles(rows)) == 3, "without a goal nobody can say what has nothing to do with it"
