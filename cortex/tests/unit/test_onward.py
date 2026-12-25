"""Where somebody was, where they want to begin tomorrow, and where they left their goal."""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.context import FileInFront, InFront, TabInfo
from cortex.services.estimate import Piece
from cortex.services.following import Onward, Places, WhyNot
from cortex.services.following.places import LATELY, Place
from cortex.services.keeping.rows import Rows
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar
from cortex.storage.database import StorageError
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.keeping.conftest import this_morning

MONDAY = round(datetime(2026, 12, 21, 9, tzinfo=UTC).timestamp() * 1000)
PARSER, LEXER, NOTES = "src/parser.py", "src/lexer.py", "/home/notes.md"
TALK = "https://learn.example.org/talk?part=2"


def visit(url: str = TALK, title: str = "The talk", percent: float = 40) -> dict[str, object]:
    return {
        "content_id": url, "platform": "a", "content_type": "video", "title": title, "url": url,
        "position_description": "12:10 / 30:00", "completion_pct": percent, "last_visited": MONDAY,
    }  # fmt: skip


def file(path: str = PARSER, repository: str = "github.com/a/shop") -> InFront:
    return InFront(file=FileInFront(repository=repository, path=path))


def tab(url: str = TALK, title: str = "The talk") -> InFront:
    page = hashlib.sha256(url.encode()).hexdigest()[:16]
    site = "/".join(url.split("/")[:3])
    return InFront(tab=TabInfo(tab_id=1, page=page, title=title, url=site, tab_type="video"))  # type: ignore[arg-type]


@dataclass
class Person:
    clock: FakeClock = field(default_factory=lambda: FakeClock(wall_unix_ms=MONDAY, mono_ns=10**15))
    shelf: Shelf = field(default_factory=Shelf)
    goal: str = ""
    worked: int = 0
    spans: list[Piece] = field(default_factory=list)
    why_not: WhyNot = WhyNot()

    def __post_init__(self) -> None:
        self.rows = Rows()
        self.places = Places(self.clock, self.rows.known)
        self.begins()

    def begins(self) -> None:
        self.onward = Onward(
            self.shelf, self.clock, lambda: Calendar(UTC), places=self.places,
            goal=lambda: self.goal, pieces=self.pieces, piece=lambda: self.piece,
            began=lambda: this_morning(self.clock, Calendar(UTC)), worked=lambda: self.worked,
            why_not=lambda: self.why_not,
        )  # fmt: skip

    async def starts_again(self) -> None:
        await self.onward.keep()
        self.places = Places(self.clock, self.rows.known)
        self.begins()
        await self.onward.load()

    def pieces(self, start: int, end: int) -> list[Piece]:
        """Each as far as it has come."""

        spans = [s._replace(end_ms=min(s.end_ms, self.now)) for s in self.spans]
        return [span for span in spans if span.start_ms < end and span.end_ms > start]

    @property
    def piece(self) -> Piece | None:
        """The one they are in the middle of."""

        return next((span for span in self.pieces(0, self.now) if span.end_ms == self.now), None)

    @property
    def now(self) -> int:
        return self.clock.unix_ms()

    def passes(self, minutes: float) -> None:
        self.clock.advance(
            wall_ms=round(minutes * MINUTE_MS), monotonic_ns=round(minutes * MINUTE_MS) * 1_000_000
        )

    async def is_at(self, word: InFront | None, minutes: float, line: int = 0) -> None:
        """With this in front, and seen every now and then."""

        self.places.turn(word)
        if line and word is not None and word.file is not None:
            self.places.reads(f"/work/shop/{word.file.path}", line)
        looks = max(4, round(minutes / 2))
        for _ in range(looks):
            self.passes(minutes / looks)
            self.places.here()
            if self.onward.saw():
                await self.onward.keep()

    async def is_at_one_thing(self, word: InFront, minutes: float, line: int = 0) -> None:
        self.spans.append(Piece(self.now, self.now + round(minutes * MINUTE_MS), round(minutes * 60)))
        await self.is_at(word, minutes, line)

    @property
    def titles(self) -> list[tuple[str, str]]:
        return [(row.title, row.detail) for row in self.onward.rows(self.now)]

    async def chooses_tomorrow(self) -> None:
        begin = self.onward.begin()
        assert begin is not None
        await self.onward.tomorrow((begin.id,))


@pytest.fixture
def person() -> Person:
    return Person()


# -- where tomorrow could begin ---------------------------------------------


async def test_it_is_where_they_were_last_for_a_quarter_of_an_hour(person: Person) -> None:
    """They were with something else for longer, but it is this that they stop at."""

    await person.is_at_one_thing(file(PARSER), 90, line=88)
    await person.is_at_one_thing(file(LEXER), 15, line=12)
    await person.is_at_one_thing(file("README.md"), 14, line=1)
    begin = person.onward.begin()
    assert begin is not None and (begin.place, begin.chosen) == ("lexer.py, line 12", False)


async def test_if_nothing_took_so_long_it_is_what_took_longest(person: Person) -> None:
    await person.is_at_one_thing(file(PARSER), 8, line=88)
    await person.is_at_one_thing(file(LEXER), 14, line=12)
    await person.is_at_one_thing(file("README.md"), 10, line=1)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "lexer.py, line 12"


async def test_of_a_piece_only_what_lies_in_the_last_hours_counts(person: Person) -> None:
    """A long morning is no reason to begin there after an afternoon with little else."""

    await person.is_at_one_thing(file(PARSER), 190, line=120)
    person.passes(155)
    await person.is_at_one_thing(file(LEXER), 14, line=70)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "lexer.py, line 70"


async def test_what_nobody_can_be_led_back_to_is_passed_over(person: Person) -> None:
    """The last half hour went to a program that says nothing."""

    await person.is_at_one_thing(file(PARSER), 60, line=88)
    await person.is_at(file("README.md"), 2, line=1)
    person.spans.append(Piece(person.now, person.now + HOUR_MS // 2, 1_800))
    await person.is_at(None, 30)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "parser.py, line 88"


async def test_it_is_the_line_at_which_they_were_there_last(person: Person) -> None:
    await person.is_at_one_thing(file(PARSER), 60, line=88)
    await person.is_at(file("README.md"), 10, line=1)
    await person.is_at_one_thing(file(PARSER), 10, line=131)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "parser.py, line 131"


async def test_in_a_piece_it_is_the_last_file_and_not_the_page_beside_it(person: Person) -> None:
    person.rows.hear([visit()])
    person.spans = [Piece(person.now, person.now + HOUR_MS, 3_600)]
    await person.is_at(file(LEXER), 20, line=3)
    await person.is_at(file(PARSER), 20, line=88)
    await person.is_at(tab(), 20)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "parser.py, line 88"


@pytest.mark.parametrize("title", ["The talk", "Another title by now"])
async def test_a_page_is_a_place_if_its_address_is_known(person: Person, title: str) -> None:
    person.rows.hear([visit()])
    await person.is_at(tab(title=title), 5)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "The talk"
    unknown = Person()
    await unknown.is_at(tab(), 5)
    assert unknown.onward.begin() is None


async def test_without_a_piece_it_is_the_last_place_where_they_have_stayed(person: Person) -> None:
    await person.is_at(file(PARSER), 5, line=88)
    await person.is_at(file(LEXER), 0.3, line=5)
    await person.is_at(None, 5)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "parser.py, line 88"


async def test_after_three_hours_elsewhere_there_is_none(person: Person) -> None:
    await person.is_at(file(PARSER), 5)
    await person.is_at(None, 60)
    await person.is_at(file(LEXER), 10)
    person.passes(LATELY / MINUTE_MS - 20)
    await person.is_at(file("README.md"), 5)
    titles = {visit.name[1] for visit in person.places._visits}
    assert titles == {"src/lexer.py", "README.md"}


async def test_the_evening_does_not_take_it_away(person: Person) -> None:
    await person.is_at(file(PARSER), 30, line=88)
    person.places.turn(None)
    person.passes(9 * 60)
    begin = person.onward.begin()
    assert begin is not None and begin.place == "parser.py, line 88"


# -- the first row of the next day ------------------------------------------


async def test_what_was_chosen_is_the_first_row_of_the_next_day(person: Person) -> None:
    await person.is_at(file(), 60, line=88)
    await person.chooses_tomorrow()
    begin = person.onward.begin()
    assert begin is not None and begin.chosen
    assert person.titles == [], "today is not over"
    person.passes(16 * 60)
    assert person.titles == [], "at two in the night it is still the same day"
    person.passes(4 * 60)
    await person.starts_again()
    assert person.titles == [("parser.py, line 88", "where you wanted to begin")]


async def test_it_leads_there_once(person: Person) -> None:
    await person.is_at(file(), 60, line=88)
    await person.chooses_tomorrow()
    person.passes(24 * 60)
    [row] = person.onward.rows(person.now)
    [step] = await person.onward.take([row.id])
    assert (step.action_type, step.target, step.metadata) == (
        "open_workspace_file", PARSER, {"repository": "github.com/a/shop", "path": PARSER, "line": 88}
    )  # fmt: skip
    assert person.onward.rows(person.now) == ()
    await person.starts_again()
    assert await person.onward.take([row.id]) == []


async def test_whoever_is_there_already_needs_no_row(person: Person) -> None:
    await person.is_at(file(), 60, line=88)
    await person.chooses_tomorrow()
    person.passes(24 * 60)
    await person.is_at(file(), 5, line=12)
    assert person.onward.rows(person.now) == ()


async def test_what_is_still_open_in_the_morning_is_not_yet_where_they_are(person: Person) -> None:
    """The editor shows it as they left it. They read their mail first."""

    await person.is_at(file(), 60, line=88)
    await person.chooses_tomorrow()
    person.passes(24 * 60)
    person.places.here()
    assert not person.onward.saw()
    assert len(person.titles) == 1
    await person.is_at(None, 30)
    assert len(person.titles) == 1
    await person.is_at(file(), 0.4)
    assert len(person.titles) == 1
    await person.is_at(file(), 0.4)
    assert person.titles == []


async def test_two_hours_of_work_later_the_day_has_begun_somewhere(person: Person) -> None:
    await person.is_at(file(), 60, line=88)
    await person.chooses_tomorrow()
    person.passes(24 * 60)
    person.worked = 2 * HOUR_MS - 1
    assert len(person.onward.rows(person.now)) == 1
    person.worked += 1
    assert person.onward.rows(person.now) == ()


async def test_a_weekend_in_between_takes_nothing_away(person: Person) -> None:
    await person.is_at(file(), 60)
    await person.chooses_tomorrow()
    person.passes(3 * 24 * 60)
    assert person.titles[0][1] == "where you wanted to begin"


async def test_whoever_goes_on_after_all_is_asked_anew(person: Person) -> None:
    await person.is_at(file(PARSER), 60, line=88)
    await person.chooses_tomorrow()
    await person.is_at_one_thing(file(LEXER), 60, line=7)
    begin = person.onward.begin()
    assert begin is not None and (begin.place, begin.chosen) == ("lexer.py, line 7", False)
    await person.onward.tomorrow(("something else",))
    person.passes(24 * 60)
    assert person.titles[0][0] == "parser.py, line 88", "they have chosen nothing else"


async def test_a_file_in_no_repository_is_shown_in_the_window_that_has_it(person: Person) -> None:
    await person.is_at(file(NOTES, ""), 60)
    await person.chooses_tomorrow()
    person.passes(24 * 60)
    [row] = person.onward.rows(person.now)
    [step] = await person.onward.take([row.id])
    assert (step.action_type, step.target) == ("resume_last_active_file", f"{NOTES}:1")


async def test_a_row_says_why_nobody_can_be_led_there(person: Person) -> None:
    person.rows.hear([visit()])
    person.why_not = WhyNot(page="No browser is connected", file="No editor is connected")
    for word, note in ((file(), "No editor is connected"), (tab(), "No browser is connected")):
        await person.is_at(word, 4 * 60)
        await person.chooses_tomorrow()
        person.passes(24 * 60)
        assert [row.note for row in person.onward.rows(person.now)] == [note]


async def test_what_nobody_has_asked_for_can_be_left_out(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at_one_thing(file(PARSER), 20, line=88)
    person.passes(4 * 60)
    await person.is_at(file(LEXER), 60, line=7)
    await person.chooses_tomorrow()
    person.passes(24 * 60)
    assert [title for title, _ in person.titles] == ["lexer.py, line 7", "parser.py, line 88"]
    [row] = person.onward.rows(person.now, only_chosen=True)
    assert row.title == "lexer.py, line 7"


def test_a_place_nobody_can_be_led_to_is_none() -> None:
    assert Place("up.py", "../up.py", "github.com/a/shop").step is None
    assert Place("up.py", "src/up.py", "github.com/a/shop").step is not None


# -- where they left their goal ---------------------------------------------


async def test_whoever_takes_up_a_goal_again_finds_where_they_left_it(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at_one_thing(file(PARSER), 20, line=88)
    person.goal = "Something else"
    await person.is_at_one_thing(file(LEXER), 20, line=7)
    person.passes(24 * 60)
    person.spans.clear()
    await person.starts_again()
    for goal, there in (("write  THE parser", "parser.py, line 88"), ("something else", "lexer.py, line 7")):
        person.goal = goal
        assert person.titles == [(there, "where you left it yesterday")]
    person.goal = "Nothing of the kind"
    assert person.titles == []


async def test_the_page_beside_the_file_is_not_where_they_left_it(person: Person) -> None:
    person.rows.hear([visit()])
    person.goal = "Write the parser"
    person.spans = [Piece(person.now, person.now + HOUR_MS, 3_600)]
    await person.is_at(file(PARSER), 50, line=88)
    await person.is_at(tab(), 10)
    person.passes(24 * 60)
    assert person.titles[0] == ("parser.py, line 88", "where you left it yesterday")


async def test_only_a_piece_of_time_leaves_a_place_behind(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at(file(PARSER), 60)
    await person.is_at_one_thing(file(PARSER), 14)
    person.passes(24 * 60)
    assert person.titles == []


async def test_once_they_are_at_it_again_today_the_row_goes(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at_one_thing(file(PARSER), 20, line=88)
    person.passes(24 * 60)
    assert len(person.titles) == 1
    await person.is_at_one_thing(file(LEXER), 20)
    assert person.titles == []


async def test_a_place_that_is_both_stands_there_once_and_goes_for_good(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at_one_thing(file(PARSER), 20, line=88)
    await person.chooses_tomorrow()
    person.passes(24 * 60)
    assert person.titles == [("parser.py, line 88", "where you wanted to begin")]
    [row] = person.onward.rows(person.now)
    assert len(await person.onward.take([row.id])) == 1
    assert person.titles == [], "they have just gone there"


async def test_whoever_is_where_they_left_it_needs_no_row_until_another_day(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at_one_thing(file(PARSER), 20, line=88)
    person.passes(24 * 60)
    await person.is_at(file(PARSER), 5, line=90)
    assert person.titles == []
    await person.starts_again()
    assert person.titles == []
    person.passes(24 * 60)
    assert person.titles == [("parser.py, line 90", "where you left it yesterday")]


async def test_it_is_written_down_every_five_minutes_and_not_every_ten_seconds(
    person: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes: list[str] = []
    really = person.shelf.set_json

    async def written(key: str, value: dict[str, object]) -> None:
        writes.append(key)
        await really(key, value)

    monkeypatch.setattr(person.shelf, "set_json", written)
    person.goal = "Write the parser"
    person.spans = [Piece(person.now, person.now + HOUR_MS, 3_600)]
    person.places.turn(file())
    for _ in range(6 * 60):
        person.passes(1 / 6)
        person.places.here()
        if person.onward.saw():
            await person.onward.keep()
    assert 9 <= len(writes) <= 13, "from the first quarter of an hour on"


async def test_after_four_weeks_it_is_forgotten_where_that_was(person: Person) -> None:
    for goal in ("Write the parser", "Write the report"):
        person.goal = goal
        await person.is_at_one_thing(file(PARSER), 20, line=88)
        person.passes(27 * 24 * 60)
    await person.starts_again()
    await person.onward.tidy()
    assert person.titles == [("parser.py, line 88", "where you left it on 17 Jan")]
    person.goal = "Write the parser"
    assert person.titles == []
    await person.starts_again()
    assert person.titles == []


async def test_once_everything_is_erased_nothing_is_offered(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at_one_thing(file(PARSER), 20, line=88)
    await person.chooses_tomorrow()
    async with person.onward.forget():
        person.shelf.written.clear()
        keeping = asyncio.create_task(person.onward.keep())
        await asyncio.sleep(0.01)
    await keeping
    assert "parser" not in str(person.shelf.written)
    person.places.forget()
    person.passes(24 * 60)
    assert (person.titles, person.onward.begin()) == ([], None)


async def test_what_they_left_on_a_day_that_was_erased_is_not_offered(person: Person) -> None:
    person.goal = "Write the parser"
    await person.is_at_one_thing(file(PARSER), 20, line=88)
    person.passes(24 * 60)
    until = person.clock.unix_ms()
    person.goal = "Write the report"
    await person.is_at_one_thing(file("report.py"), 20, line=12)
    await person.chooses_tomorrow()
    chosen = person.onward._chosen
    assert chosen is not None
    await person.onward.forget_between(until - 48 * HOUR_MS, until)
    assert "parser" not in str(person.shelf.written)
    assert person.onward._chosen == chosen and [*person.onward._goals] == ["write the report"]
    await person.starts_again()
    assert person.onward._chosen == chosen and [*person.onward._goals] == ["write the report"]
    await person.onward.forget_between(until, person.clock.unix_ms() + 1)
    assert (person.onward._chosen, person.onward._goals) == (None, {})
    assert "report" not in str(person.shelf.written)
    person.shelf.broken = True
    with pytest.raises(StorageError):
        await person.onward.forget_between(0, until)


