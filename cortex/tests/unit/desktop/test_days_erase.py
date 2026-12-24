"""A day is erased from its own page: what is said before, and how it looks afterwards."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell.ui.ask import Erase
from cortex.apps.desktop_shell.views.now import STARTING
from cortex.services.presentation.day import compose_days, emptied
from cortex.services.presentation.erasing import about_a_day
from cortex.tests.support.desktop import pump, spoken
from cortex.tests.unit.desktop.days_daemon import CALENDAR, FIRST, Daemon, moment
from cortex.tests.unit.desktop.days_life import TODAY, YESTERDAY, Life, report

AS_BUILT = Erase.JUST_NOW
GOES = "Its hours and its goals are erased for good."
BUTTONS = "Erase it / Never mind"
HOURS = "8 / 10 / 12 / 14 / 16 / 18"
"""The scale of the day is still there, with nothing on it."""


@pytest.fixture
def life() -> Life:
    """With yesterday open."""

    return opened(Life(Daemon.with_days(3)), YESTERDAY)


def opened(life: Life, day: str) -> Life:
    life.opened().click(day)
    life.page.apply_day_report(day, (report("a private goal", day=day),), erasing=GOES)
    return life


def press(life: Life, words: str) -> None:
    asked = life.page.day.erase.ask
    [button] = [one for one in (asked.button, *asked.choices) if one.words == words and one.isVisible()]
    life.page.day.ensureWidgetVisible(button)
    pump()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    pump()


def without(life: Life, day: str) -> None:
    """Cortex has erased it, and says how its days are now. That comes before its answer."""

    del life.daemon.days[date.fromisoformat(day)]
    life.tell_day(rev=5)
    life.answer()


# -- before ------------------------------------------------------------------


def test_what_goes_is_read_before_anybody_can_press_for_it(life: Life) -> None:
    assert life.words.endswith("Erase this day") and GOES not in life.words
    press(life, "Erase this day")
    assert life.words.endswith(f"{GOES} / {BUTTONS}")
    asked = life.page.day.erase.ask
    yes, no = asked.choices
    assert (yes.kind, no.kind) == ("stop", "plain") and life.erased == []
    assert asked.button.whatsThis() == GOES, "whoever listens hears it with the button"
    press(life, "Never mind")
    assert life.words.endswith("Erase this day") and GOES not in life.words and life.erased == []


def test_escape_leaves_the_question_and_not_the_day(life: Life) -> None:
    press(life, "Erase this day")
    life.press(Qt.Key.Key_Escape)
    assert life.is_open and GOES not in life.words
    life.press(Qt.Key.Key_Escape)
    assert not life.is_open and life.erased == []


def test_quick_clicks_erase_nothing(life: Life, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Erase, "JUST_NOW", AS_BUILT)
    assert AS_BUILT >= 2 * QApplication.doubleClickInterval() / 1000, "a Mac may be set to a slow one"
    press(life, "Erase this day")
    yes, _ = life.page.day.erase.ask.choices
    QTest.mouseDClick(yes, Qt.MouseButton.LeftButton)
    pump()
    assert life.erased == [] and GOES in life.words


@pytest.mark.parametrize("why", ["others look on", "Cortex is not there", "nobody has begun", "nobody has said"])
def test_there_is_no_such_button_where_nobody_could_do_it(life: Life, why: str) -> None:
    press(life, "Erase this day")
    if why == "others look on":
        life.others_look_on(rev=2)
    elif why == "Cortex is not there":
        life.page.apply_away(STARTING)
    elif why == "nobody has begun":
        life.page.day.show_day(
            emptied(life.daemon.answer().days[1]), life.daemon.answer().days[1].table, CALENDAR,
            held=False, watched=False, away=None, waits="",
        )  # fmt: skip
    else:
        life.page.apply_day_report(YESTERDAY, (report("a private goal", day=YESTERDAY),))
    assert "rase" not in life.words and GOES not in life.words
    assert not life.page.day.erase.isVisible()


# -- afterwards ----------------------------------------------------------------


def test_afterwards_it_is_a_day_on_which_nothing_was_kept(life: Life) -> None:
    """Cortex tells everybody of it before it answers whoever has pressed. The page stays open."""

    press(life, "Erase this day")
    press(life, "Erase it")
    assert life.erased == [YESTERDAY]
    life.page.day.erase.ask.button.notice()
    assert life.words.endswith("Erasing it…")
    without(life, YESTERDAY)
    assert life.is_open and life.words.endswith("Erasing it…")
    life.page.apply_erased(YESTERDAY, ("MacBook erases it as soon as it is back.",))
    life.answer()
    assert life.words == (
        f"All days / Monday / 21 Dec / {HOURS} / It is gone. MacBook erases it as soon as it is back."
    ), "neither a total nor a goal, and no error"
    assert spoken(life.page.day.table) == "No work recorded." and life.waiting == []
    assert life.keyboard is life.page.day.back, "the button is not there any more"
    life.press(Qt.Key.Key_Escape)
    assert life.dates == [TODAY, "2026-12-20"] and "gone" not in life.words


def test_it_is_so_only_for_as_long_as_somebody_reads_that_it_is_gone(life: Life) -> None:
    press(life, "Erase this day")
    press(life, "Erase it")
    without(life, YESTERDAY)
    life.page.apply_erased(YESTERDAY)
    life.back_after(life.daemon)
    assert not life.is_open and life.dates == [TODAY, "2026-12-20"]


def test_of_today_goes_what_was_until_then_and_it_goes_on() -> None:
    life = opened(Life(Daemon.with_days(3)), TODAY)
    press(life, "Erase this day")
    press(life, "Erase it")
    without(life, TODAY)
    life.page.apply_erased(TODAY)
    life.answer()
    assert life.words == f"All days / Today / 22 Dec / {HOURS} / It is gone."
    life.daemon.days = {FIRST: 17, **life.daemon.days}
    life.now = moment(FIRST, 17)
    life.tell_day(rev=6)
    life.answer()
    assert life.reports[-1] == TODAY and "8 h 00" in life.words
    life.page.apply_day_report(TODAY, (report("something new"),), erasing=GOES)
    assert life.words.endswith("something new / It is gone. / Erase this day")


@pytest.mark.parametrize("told", ["before", "never"])
def test_what_is_still_there_is_not_said_to_be_gone(life: Life, told: str) -> None:
    press(life, "Erase this day")
    press(life, "Erase it")
    if told == "before":
        life.page.apply_erased(YESTERDAY, trouble="Something is just being changed. Try again in a moment.")
        assert "Something is just being changed." in life.words
    else:
        life.never_answers()
        assert "Cortex can’t tell if it is gone. Try again in a moment." in life.words
    assert "It is gone" not in life.words and "a private goal" in life.words
    press(life, "Erase this day")
    press(life, "Erase it")
    assert life.erased == [YESTERDAY, YESTERDAY]


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (lambda page: page.apply_erased(YESTERDAY, ("Edge was not open.",)), "Monday 21 December is gone. Edge was not open."),
        (lambda page: page.apply_erased(YESTERDAY, trouble="Try again."), "Monday 21 December is still there. Try again."),
    ],
)  # fmt: skip
def test_whoever_has_gone_back_meanwhile_reads_it_there(
    life: Life, answer: Callable[..., None], said: str
) -> None:
    press(life, "Erase this day")
    press(life, "Erase it")
    life.press(Qt.Key.Key_Escape)
    life.click(TODAY)
    life.press(Qt.Key.Key_Escape)
    answer(life.page)
    assert said in life.words and (YESTERDAY in life.dates) is ("still" in said)


def test_what_was_asked_about_one_day_is_not_said_of_another(life: Life) -> None:
    press(life, "Erase this day")
    press(life, "Erase it")
    life.page.close_day()
    life.click(TODAY)
    life.page.apply_day_report(TODAY, (report("write"),), erasing=GOES)
    assert life.words.endswith("Erase this day") and not life.page.day.erase.ask.button.busy
    life.page.apply_erased(YESTERDAY)
    assert life.is_open and "gone" not in life.words and "write" in life.words


# -- the words ------------------------------------------------------------------

HERE = "are erased for good, on this Mac"
ALL = "its goals, every suggestion, what was estimated and what went to Claude"


@pytest.mark.parametrize(
    ("facts", "said"),
    [
        ({}, f"Its hours, {ALL} {HERE}."),
        ({"others": ["MacBook"]}, f"Its hours, {ALL} {HERE} and on MacBook."),
        (
            {"others": ["MacBook", "Mac mini"], "then": ["Mac mini erases it as soon as it is back."]},
            f"Its hours, {ALL} {HERE} and on your other Macs. Mac mini erases it as soon as it is back.",
        ),
        ({"copies": True}, f"Its hours, {ALL} {HERE}. Copies from before an update go with it: they hold this day, too."),
        ({"is_today": True, "goal_stays": True}, f"Its hours until now, {ALL} {HERE}. The goal you have now stays."),
    ],
)  # fmt: skip
def test_it_says_what_goes_and_where(facts: dict[str, object], said: str) -> None:
    usual = {"is_today": False, "goal_stays": False, "others": (), "copies": False, "then": ()}
    text = about_a_day(**{**usual, **facts})  # type: ignore[arg-type]
    assert text == said and "forget" not in text


def test_an_emptied_day_keeps_its_name_and_its_hours() -> None:
    [day] = compose_days(Daemon({FIRST: 17}, eventful=True)._facts(None), CALENDAR).days
    empty = emptied(day)
    assert (empty.date, empty.label, empty.detail, empty.total) == (day.date, day.label, day.detail, "")
    assert (empty.table.ticks, empty.table.lanes) == (day.table.ticks, day.table.lanes)
    assert not (empty.table.strokes or empty.table.marks or empty.table.underlined or empty.table.parts)
    assert empty.table.spoken == "No work recorded." and day.table.strokes, "the other one is as it was"
