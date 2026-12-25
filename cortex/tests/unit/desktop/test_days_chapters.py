"""What a day was made of, as it stands on the page: columns, rings, and long words."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.views.days.chapters import Chapters, Measure, Part
from cortex.apps.desktop_shell.views.days.story import Chapter, Moment, Stay
from cortex.scripts.desktop_scenes import CHINESE, LONG
from cortex.tests.support.desktop import picture, pixels, pump, role, shown, spoken
from cortex.tests.support.reading import Read, read

SAID = Moment("9:02", "The same error for eight minutes. You kept it.", spoke=True)
RESTED = Moment("10:30", "Five minutes of breathing.")
MORNING = Chapter((Stay("8:32", "10:55", (SAID, RESTED)), Stay("11:01", "11:30")), "answer the reviewers")
AWAY = Chapter((Stay("11:55", "14:55"),), note="Details are on Mac Studio.")


def page_of(*chapters: Chapter, width: int = 800) -> tuple[Chapters, list[Read]]:
    made = Chapters()
    made.tell(chapters)
    window = shown(made, width=width)
    return made, read(window)


def lefts(words: Sequence[Read], *wanted: str) -> list[int]:
    """How far from the left these words begin, the first of each."""

    places = {one.words: one.part.mapTo(one.part.window(), one.box.topLeft()).x() for one in reversed(words)}
    return [places[word] for word in wanted]


def rights(words: Sequence[Read], *wanted: str) -> list[int]:
    places = {one.words: one.part.mapTo(one.part.window(), one.box.topRight()).x() for one in reversed(words)}
    return [places[word] for word in wanted]


def test_everything_stands_in_columns() -> None:
    _, words = page_of(MORNING, AWAY)
    goal, note = lefts(words, "answer the reviewers", "Details are on Mac Studio.")
    assert abs(goal - note) <= 2
    ends = rights(words, "8:32", "11:01", "11:55")
    assert max(ends) - min(ends) <= 3, "figures stand under figures"
    said, rested = lefts(words, SAID.text, RESTED.text)
    assert abs(said - rested) <= 2 and said > goal
    early, late = rights(words, "9:02", "10:30")
    assert abs(early - late) <= 1 and late < said


def test_by_twelve_hours_every_time_begins_at_the_edge() -> None:
    """There is no figure under which another could stand."""

    chapters = Chapter((Stay("8:40", "11:30 am"),), "one"), Chapter((Stay("11:55 am", "2:55 pm"),), "two")
    _, words = page_of(*chapters)
    early, late, one, two = lefts(words, "8:40", "11:55 am", "one", "two")
    assert abs(early - late) <= 1 and abs(one - two) <= 2
    assert max(rights(words, "11:30 am", "2:55 pm")) < one, "no time runs into the words"


def test_where_cortex_spoke_there_is_a_ring_beside_the_words_and_nowhere_else() -> None:
    made, words = page_of(MORNING, AWAY)
    goal = lefts(words, "answer the reviewers")[0]
    beside = [at for at in pixels(picture(made), DAY.ink) if goal - 20 <= at.x() + 24 < goal - 4]
    said = next(one for one in words if one.words == SAID.text)
    middle = said.part.mapTo(made, QPoint(0, said.box.center().y())).y()
    assert beside and all(abs(at.y() - middle) <= 6 for at in beside)


@pytest.mark.parametrize("text", [LONG, CHINESE * 6])
@pytest.mark.parametrize("width", [432, 800, 1600])
def test_long_words_go_on_below_and_never_beside(text: str, width: int) -> None:
    chapter = Chapter((Stay("8:32", "10:55", (Moment("9:02", text, spoke=True),)),), text)
    made, words = page_of(chapter, width=width)
    goal = lefts(words, "8:32")[0]
    for one in words:
        assert one.whole and one.clear > 0.97
        if len(one.words) > 12:
            assert one.box.left() > goal and one.box.width() <= 442, "a line the eye can follow"
    assert made.height() == made.parts[0].heightForWidth(made.width())


def test_what_happened_later_stands_under_what_happened_before() -> None:
    _, words = page_of(MORNING, AWAY)
    order = ["8:32", SAID.text, RESTED.text, "11:01", "11:55"]
    tops = [next(
        one.part.mapTo(one.part.window(), one.box.topLeft()).y() for one in words if one.words == text
    ) for text in order]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)


def test_a_report_that_says_a_little_more_leaves_the_rest_as_it_is() -> None:
    made, _ = page_of(MORNING, AWAY)
    first, second = made.parts
    longer = Chapter((*AWAY.stays, Stay("15:10", "15:40")), note=AWAY.note)
    made.tell((MORNING, longer))
    pump()
    assert made.parts[0] is first and made.parts[1] is not second
    assert [part for part in made.findChildren(Part) if part.isVisible()] == made.parts
    assert len(made.findChildren(QWidget)) == 2, "nothing is left behind"


def test_all_of_a_chapter_is_read_out() -> None:
    """The part itself says so. That the story could is not enough."""

    made, _ = page_of(MORNING, AWAY)
    assert [spoken(part) for part in made.parts] == [MORNING.spoken, AWAY.spoken]
    assert all(role(part) == QAccessible.Role.StaticText for part in made.parts)


def test_nothing_is_there_when_there_is_nothing_to_say() -> None:
    made, _ = page_of(MORNING)
    made.tell(())
    assert not made.isVisible() and Measure.of(()).words > 0
