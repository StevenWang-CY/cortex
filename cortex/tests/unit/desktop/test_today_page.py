"""The place "Today": what it draws of a document, and what it says when somebody presses something."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.rows import Entry
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.now import STARTING, STOPPING
from cortex.apps.desktop_shell.views.today.below import PickUps
from cortex.apps.desktop_shell.views.today.page import TodayPage
from cortex.libs.schemas.views import DayView, PickUp, Quieted
from cortex.scripts.desktop_scenes import LONG, STOPPED, documents
from cortex.scripts.desktop_scenes.today import ZONE
from cortex.services.presentation.day import QUESTION
from cortex.services.presentation.words import HOUR_MS, LOOKED_ON, Calendar
from cortex.tests.support.desktop import (
    assert_at_rest,
    assert_order_follows_the_page,
    chain,
    counted,
    picture,
    pixels,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read
from cortex.tests.support.settings import Glass
from cortex.tests.support.today import NOW, Host, click, day, opened, place_of

PAUSED, ENDED = day("paused"), day("day ended")
PLACE, OFFER = "parser.py, line 88", "Begin tomorrow here"


@pytest.fixture
def host() -> Host:
    return opened()


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What is said aloud. An empty line is said too, and is nothing."""

    said: list[str] = []
    monkeypatch.setattr(text, "say", lambda _part, words: said.append(words) if words else None)
    return said


# -- drawing ----------------------------------------------------------------


@pytest.mark.parametrize("state", list(documents("day")))
def test_every_word_of_the_document_is_there(state: str) -> None:
    """Read from the picture. What does not fit is under the pointer."""

    view = day(state)
    host = opened(view)
    host.tells(view)
    there = "".join("".join(host.words()).split())
    tips = "".join(part.toolTip() for part in host.window.findChildren(QWidget))
    wanted = [view.title, view.detail, *view.told, *(row.title for row in view.pick_up)]
    if view.begin is not None:
        wanted.append(view.begin.note or view.begin.title)
    for words in filter(None, wanted):
        assert "".join(words.split()) in there or words in tips, words


def test_without_a_goal_it_asks_until_there_is_a_day_to_tell_of(host: Host) -> None:
    host.tells(day("no goal"))
    assert QUESTION not in host.words() and pixels(picture(host.page.sentence), DAY.ink)
    host.tells(day("the first minutes", rev=2))
    words = host.words()
    assert words.index(QUESTION) < words.index("Working since 9:00.")
    asked = picture(host.page.goal.headline)
    assert not pixels(asked, DAY.ink) and pixels(asked, DAY.ink_3), "pale, for it is no goal"
    host.tells(day(rev=3))
    assert pixels(picture(host.page.goal.headline), DAY.ink)


def test_whoever_is_looked_on_reads_why_and_can_still_pause(host: Host) -> None:
    """Every call does this. An empty page without a word would look broken."""

    host.tells(day("screen shared", rev=2))
    words = " ".join(host.words())
    assert all(sentence in words for sentence in LOOKED_ON) and {"Pause", "End the day"} <= set(host.words())
    assert QUESTION not in words, "others would read the answer"
    paused = day("paused", rev=3)
    host.tells(day("screen shared", rev=3, title=paused.title, detail="", quieted=paused.quieted))
    words = " ".join(host.words())
    assert f"Paused until 16:32. {LOOKED_ON[0]}" in words and LOOKED_ON[1] not in words


def test_it_is_told_whenever_nothing_is_measured(host: Host) -> None:
    """The mark at the head of the window goes by that."""

    assert not host.page.is_still
    assert TodayPage({}, calendar=lambda: Calendar(ZONE)).is_still, "nothing has begun yet"
    for still in ([PAUSED, PAUSED], [ENDED], [STOPPING, STOPPED, STARTING]):
        for turn, steps in ((True, still), (False, [None, day(), day()])):
            host.said.clear()
            for step in steps:
                if isinstance(step, DayView):
                    host.tells(step.model_copy(update={"rev": host.page._heard._rev + 1}))
                else:
                    host.page.apply_away(step)
            assert host.said == [("still", turn)], "once, however often it is so"
            assert host.page.is_still is turn


def test_while_nothing_is_measured_nothing_is_highlighted_on_the_line(host: Host) -> None:
    """The marker says that the day goes on. In a pause two bars stand there, and nobody knows
    where the day is while Cortex isn't there."""

    def marker() -> list[QPoint]:
        return pixels(picture(host.page.timetable), DAY.mark)

    for rev, view in ((2, PAUSED), (4, ENDED)):
        host.tells(day(rev=rev))
        assert marker()
        host.tells(view.model_copy(update={"rev": rev + 1}))
        assert not marker()
    host.tells(day(rev=6))
    assert marker()
    host.page.apply_away(STOPPED)
    pump()
    assert host.page.timetable.isVisible() and not marker(), "the day so far stays to be seen"


def test_the_line_draws_itself_when_there_is_a_line_to_draw() -> None:
    """On the first morning the page promises that. An empty sheet must not use it up."""

    kept: dict[str, str] = {}
    host = opened(day("nothing yet"), kept)
    assert kept == {} and not host.page.timetable._drawn.moving
    host.tells(day())
    assert kept == {FirstLook.KEY: "2026-12-22"} and host.page.timetable._drawn.moving
    until(lambda: not host.page.timetable._drawn.moving)
    host.tells(day(rev=2, title="another"))
    assert not host.page.timetable._drawn.moving, "once a day"


def test_the_same_document_again_costs_nothing(host: Host) -> None:
    host.tells(day())
    with counted() as count:
        host.page.apply_day(day())
        pump()
    assert (count.paints, count.layouts) == (0, 0), count.who


def test_at_rest_nothing_runs(host: Host) -> None:
    for view in (day(), PAUSED, day("nothing yet")):
        host.tells(view)
        assert_at_rest(host.window)


def marker(host: Host) -> int:
    """Where it begins."""

    return min(point.x() for point in pixels(picture(host.page.timetable), DAY.mark))


def hours(host: Host, passed: float) -> Any:
    """Where the marker begins so many hours after the first one that is drawn, of ten."""

    first, last = host.page.timetable.drawing().hours
    return pytest.approx(first + passed * (last - first) / 10 - 4, abs=2)


def test_the_marker_moves_with_the_minutes_and_only_while_somebody_can_see_it(host: Host) -> None:
    now = (NOW - day().table.start) / HOUR_MS
    minute = host.page._minute
    until(minute.isActive)
    assert minute.interval() == 60_000
    assert marker(host) == hours(host, now)
    host.clock[0] += HOUR_MS
    minute.timeout.emit()
    assert marker(host) == hours(host, now + 1)
    host.window.hide()
    until(lambda: not minute.isActive())
    host.clock[0] += HOUR_MS
    host.window.show()
    assert marker(host) == hours(host, now + 2), "at once, and not a minute later"
    until(minute.isActive)


def test_no_clock_runs_in_a_window_that_nobody_can_see(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    """Qt calls a window visible that is in the Dock, or lies behind another one."""

    glass = Glass(monkeypatch)
    until(host.page._minute.isActive)
    glass.cover(host.window, True)
    assert host.window.isVisible() and not [one for one in host.page.findChildren(QTimer) if one.isActive()]
    host.clock[0] += HOUR_MS
    glass.cover(host.window, False)
    assert host.page._minute.isActive()
    assert marker(host) == hours(host, (NOW - day().table.start) / HOUR_MS + 1)


def test_a_line_shows_that_the_page_goes_on_behind_the_buttons() -> None:
    host = opened()
    edge = host.page.findChild(Edge)

    def there() -> bool:
        return pixels(picture(edge), DAY.rule) == [QPoint(x, 0) for x in range(400)]

    assert edge.geometry().bottom() + 1 == host.page.foot.y() and not there()
    host.window.resize(400, 420)
    pump()
    assert there() and host.button("Pause").isVisible()
    host.page.page.verticalScrollBar().setValue(10_000)
    assert not there(), "that was all of it"
    host.page.page.verticalScrollBar().setValue(0)
    host.tells(day(rev=2, pick_up=()))
    assert not there(), "also when it is the page that has changed"


def test_whoever_listens_hears_that_cortex_is_paused_and_no_minutes(host: Host, heard: list[str]) -> None:
    host.tells(day(rev=2, detail="One hour twenty on it, since 14:08."))
    assert heard == []
    for rev in (3, 4):
        host.tells(PAUSED.model_copy(update={"rev": rev}))
    assert heard == ["Paused until 16:32."]
    host.page.apply_away(STOPPED)
    assert heard[1:] == ["Cortex has stopped."]


# -- the next morning -------------------------------------------------------


def test_a_new_day_is_drawn_before_cortex_has_said_a_word(host: Host) -> None:
    """The Mac was closed over night, in quiet hours. The window is there before the first
    document of the day."""

    morning = day().table.start + 25 * HOUR_MS
    quiet = Quieted(kind="quiet", until=morning + HOUR_MS, title="No suggestions until tomorrow at 10:00")
    host.tells(day("quiet", rev=2, quieted=quiet))
    host.clock[0] = morning + 1_000
    host.page._minute.timeout.emit()
    pump()
    words = " ".join(host.words())
    assert "parser test" not in words
    assert f"{QUESTION} You stopped yesterday at 15:27." in words and "No suggestions until 10:00." in words
    assert marker(host) == hours(host, 1), "at nine"
    assert not pixels(picture(host.page.timetable), DAY.ink), "and no line yet"


# -- the keyboard -----------------------------------------------------------


def test_in_a_window_behind_others_the_keyboard_is_not_left_on_what_has_gone(host: Host) -> None:
    host.page.pick_ups.rows.entries[0].setFocus(Qt.FocusReason.TabFocusReason)
    until(shown(Text("the editor")).isActiveWindow)
    host.tells(day(rev=2, pick_up=()))
    assert host.window.focusWidget() is host.window
    host.window.activateWindow()
    until(host.window.isActiveWindow)
    assert QApplication.focusWidget() is host.window, "and nothing is pressed by accident"


def test_a_document_brings_the_keyboard_nowhere(host: Host) -> None:
    host.window.setFocus()
    for rev, view in enumerate((PAUSED, day(), ENDED, day("nothing yet"), day()), start=2):
        host.tells(view.model_copy(update={"rev": rev}))
        assert host.window.focusWidget() is host.window


def test_tab_goes_down_the_page(host: Host) -> None:
    assert [spoken(stop) for stop in chain(host.window)] == [
        "finish the failing parser test", "8:41 to 9:08 was hard going: the same error.",
        "Mac Studio, Continue here", "test_parser.py, line 212, Mac Studio",
        "Time, Clocks, and the Ordering of Events in a Distributed System, page 8 of 24",
        "A practical guide to distributed tracing, 29 min left", "Pause", "End the day",
    ]
    assert_order_follows_the_page(host.window)


# -- carrying on ------------------------------------------------------------


@pytest.mark.parametrize("all_at_once", [False, True])
def test_one_row_or_all_of_them(host: Host, all_at_once: bool) -> None:
    click(host.button("Continue here") if all_at_once else host.page.pick_ups.rows.entries[1])
    assert host.said == [("picked", ("file", "paper", "talk") if all_at_once else ("paper",))]


def test_every_row_that_is_pressed_is_opened(host: Host) -> None:
    """One after the other, faster than anything could have come of the first."""

    file, _, talk = host.page.pick_ups.rows.entries
    for part in (file, talk, host.button("Continue here"), host.button("Continue here")):
        click(part)
    assert host.said == [("picked", ("file",)), ("picked", ("talk",)), ("picked", ("paper",))], "and none twice"


def test_a_row_pressed_twice_is_opened_once_until_nobody_could_mean_the_same_press(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = host.page.pick_ups.rows.entries[0]
    QTest.mouseDClick(*place_of(row))
    click(row)
    host.tells(day(rev=2, pick_up=(day().pick_up[0], day().pick_up[2])))
    click(host.page.pick_ups.rows.entries[0])
    assert host.said == [("picked", ("file",))], "also after another row has changed"
    assert PickUps.AGAIN == 5
    monkeypatch.setattr(PickUps, "AGAIN", 0.0)
    click(host.page.pick_ups.rows.entries[0])
    assert host.said == [("picked", ("file",))] * 2


def test_a_row_can_be_picked_in_a_window_behind_others(host: Host) -> None:
    """The Mac hands the first click on to the button under it."""

    until(shown(Text("the editor")).isActiveWindow)
    click(host.page.pick_ups.rows.entries[0])
    assert host.said == [("picked", ("file",))]


def test_a_row_that_cannot_be_opened_here_says_why_and_does_nothing(host: Host) -> None:
    rows = tuple(row.model_copy(update={"note": "needs VS Code"}) for row in day().pick_up[:1])
    host.tells(day(rev=2, pick_up=rows))
    assert "needs VS Code" in host.words() and "Mac Studio" in host.words(), "the name of the lane"
    host.said.clear()
    click(host.page.pick_ups.rows.entries[0])
    assert host.said == []


def test_continue_here_is_offered_for_several_rows_of_one_mac(host: Host) -> None:
    assert "Continue here" in host.words()
    for rev, other in enumerate((
        {"continue_from": None}, {"pick_up": day().pick_up[:1]}, {"pick_up": ()},
    ), start=2):
        host.tells(day(rev=rev, **other))
        assert "Continue here" not in host.words()
    assert "Pick up" not in host.words(), "there is nothing"


def test_the_label_stays_where_it_is_with_and_without_the_button_beside_it(host: Host) -> None:
    def top() -> int:
        [label] = [seen for seen in read(host.window) if seen.words == "Pick up"]
        return label.part.mapTo(host.window, label.box.topLeft()).y()

    before = top()
    host.tells(day(rev=2, continue_from=None))
    assert top() == before


# -- the end of the day -----------------------------------------------------


def offered(host: Host) -> Entry:
    [row] = host.page.evening.begin.entries
    return row


def test_tomorrow_begins_with_one_press_and_the_answer_takes_its_place(host: Host) -> None:
    host.tells(ENDED)
    offer = offered(host)

    def line() -> list[int]:
        """The place, and at the right what a press does, or did."""

        seen = [one for one in read(host.window) if one.words == PLACE or "tomorrow" in one.words.lower()]
        return [one.part.mapTo(host.window, one.box.bottomLeft()).y() for one in seen]

    before = line()
    assert offer.item.chosen is False
    host.said.clear()
    click(offer)
    click(offer)
    assert host.said == [("picked_for_tomorrow", "file")]
    host.tells(day("tomorrow is set", rev=2))
    assert "Tomorrow begins here" in host.words() and OFFER not in host.words()
    assert len(before) == 2 and line() == before, "nothing moves"
    assert offered(host).item.chosen and not offered(host).isEnabled()


def test_nobody_goes_home_believing_that_tomorrow_is_set(host: Host, heard: list[str]) -> None:
    host.tells(ENDED)
    host.said.clear()
    offer, sentence = offered(host), "Cortex didn’t answer. Tomorrow does not begin there yet."
    for time in (1, 2):
        click(offer)
        assert sentence not in host.words()
        host.waits_in_vain()
        assert sentence in host.words() and heard[-1] == sentence
        assert host.said == [("picked_for_tomorrow", "file")] * time, "and it can be pressed again"
    host.tells(ENDED.model_copy(update={"rev": 2}))
    assert sentence in host.words(), "that was about something else"
    host.tells(day("tomorrow is set", rev=3))
    assert sentence not in host.words()


def test_another_place_to_begin_at_is_another_offer(host: Host) -> None:
    host.tells(ENDED)
    click(offered(host))
    other = PickUp(id="paper", title="Time, Clocks, page 8", detail=OFFER)
    host.tells(ENDED.model_copy(update={"rev": 2, "begin": other}))
    host.said.clear()
    assert offered(host).words == other.title
    click(offered(host))
    assert host.said == [("picked_for_tomorrow", "paper")]


def test_a_fact_needs_no_offer_beside_it_and_an_offer_no_fact(host: Host) -> None:
    fact = "With one thing for one hour five, from 14:20."
    for rev, (told, begin) in enumerate((((fact,), None), ((), ENDED.begin)), start=2):
        host.tells(ENDED.model_copy(update={"rev": rev, "told": told, "begin": begin}))
        assert [words for words in (fact, OFFER) if words in host.words()] == [fact if told else OFFER]


def test_the_facts_go_when_the_day_goes_on(host: Host) -> None:
    host.tells(ENDED)
    assert "With one thing for one hour five, from 14:20." in host.words()
    host.tells(day(rev=2))
    assert not [words for words in host.words() if "longest" in words or "tomorrow" in words]


# -- everything else --------------------------------------------------------


def test_long_words_make_the_page_longer_and_never_wider() -> None:
    host = opened(day(title=LONG * 2, detail=LONG * 3, pick_up=tuple(
        row.model_copy(update={"title": LONG, "detail": LONG}) for row in day().pick_up
    )), height=480)
    assert host.page.page.content.width() == 400
    host.page.page.verticalScrollBar().setValue(10)
    assert host.page.page.bar.isVisible(), "there is more, and who scrolls sees where they are"
    assert host.button("Pause").isVisible() and host.button("End the day").isVisible()


def test_a_window_that_is_gone_hears_nothing_more() -> None:
    """What rings later, and where the keyboard goes, is none of its business any more."""

    host = opened()
    host.page.goal.begin()
    host.page.apply_away(STOPPING)
    other = shown(Text("the editor"))
    host.window.deleteLater()
    pump()
    until(other.isActiveWindow)
    other.setFocus()
    pump(10)
