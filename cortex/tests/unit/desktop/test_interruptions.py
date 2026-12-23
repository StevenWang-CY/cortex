"""Interruptions: how often, when never, and about what. In the words a person reads."""

from __future__ import annotations

from typing import Any, get_args

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.settings.hour import HOW
from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.speaking import MOST, REASONS, first_line
from cortex.apps.desktop_shell.views.settings.store import NOT_TAKEN, Chosen, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import FindingAct
from cortex.scripts.desktop_scenes.settings import calendar, framed
from cortex.services.noticing import rules
from cortex.services.presentation.findings import DeepestHours, tell_hours
from cortex.tests.support.desktop import (
    assert_at_rest,
    counted,
    place,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.settings import button, control_of, in_sight, opened, row_of, running

NAMES = [name for name, *_ in REASONS]


def interruptions(height: int = 1600, **settings: Any) -> tuple[InterruptionsPage, Store, list[dict[str, Any]]]:
    store, heard = running(**settings)
    page = InterruptionsPage(store, calendar=calendar)
    shown(page, width=700, height=height)
    return page, store, heard


# -- the first line ---------------------------------------------------------


@pytest.mark.parametrize(("chosen", "line"), [
    (Chosen(suggestions=False, breaks=True), "Cortex says nothing by itself."),
    (Chosen(suggestions_an_hour=1), "Cortex speaks at most once an hour."),
    (Chosen(), "Cortex speaks at most twice an hour."),
    (Chosen(suggestions_an_hour=6), "Cortex speaks at most six times an hour."),
    (Chosen(suggestions_an_hour=10), "Cortex speaks at most six times an hour."),
    (Chosen(suggestions_an_hour=None), "Cortex speaks at most six times an hour."),
    (Chosen(breaks=True), "Cortex speaks at most twice an hour, breaks aside."),
    (Chosen(reasons_off=("same error",)), "Cortex speaks at most twice an hour."),
    (Chosen(reasons_off=(*NAMES, "one of tomorrow")), "Cortex has nothing to speak about."),
])
def test_the_first_line_is_the_answer(chosen: Chosen, line: str) -> None:
    assert first_line(chosen)[0] == line


def test_breaks_are_named_only_while_there_are_any() -> None:
    for off in ((), tuple(NAMES)):
        assert "break" not in " ".join(first_line(Chosen(reasons_off=off)))
        about = first_line(Chosen(reasons_off=off, breaks=True, break_after_minutes=90))[1]
        assert "It offers a break after one hour thirty of work." in about


def test_ten_minutes_apart_no_more_than_six_fit_into_an_hour() -> None:
    page, _, _ = interruptions(suggestions_an_hour=None)
    ask = control_of(page, "At most")
    assert MOST == 6 and ask.button.words == "6 an hour"
    ask.button.click()
    assert [spoken(one) for one in ask.choices] == [
        "1 an hour", "2 an hour", "4 an hour", "6 an hour, chosen", "Leave it",
    ]


def test_the_answer_changes_with_what_is_chosen() -> None:
    page, _, heard = interruptions()
    assert page.first_line.text() == "Cortex speaks at most twice an hour."
    ask = control_of(page, "At most")
    ask.button.click()
    ask.choices[0].click()
    assert page.first_line.text() == "Cortex speaks at most once an hour."
    assert heard == [{"change": {"suggestions_an_hour": 1}}]


def test_there_is_one_limit() -> None:
    page, _, _ = interruptions(breaks=True)
    assert "Between two of them" not in [row.title.text() for row in page.findChildren(Row)]


def test_without_suggestions_nothing_is_there_that_would_change_nothing() -> None:
    page, _, heard = interruptions()
    switch = control_of(page, "Suggestions")
    switch.click()
    pump()
    assert heard == [{"change": {"suggestions": False}}]
    assert [row.title.text() for row in page.findChildren(Row) if row.isVisible()] == ["Suggestions"]
    assert not page.quiet_hours.isVisible() and page.about.text() == "Your day goes on drawing itself."
    switch.click()
    assert page.quiet_hours.isVisible() and "take back" in page.about.text()


def test_suggestions_that_are_switched_off_elsewhere_take_the_keyboard_from_nobody_else() -> None:
    page, store, _ = interruptions()
    page.quiet_hours.go((2, 9))
    store.hear({"settings": {"suggestions": False}})
    pump()
    assert page.window().focusWidget() is page.first_line


# -- what about -------------------------------------------------------------


def test_the_four_reasons_are_those_of_the_rules() -> None:
    """In the words of the page, with the numbers the rules really go by."""

    assert NAMES == list(get_args(rules.Name))
    told = " ".join(words for *_, words in REASONS)
    assert (rules.SameError.WAIT, rules.SameError.SOON, rules.SameError.LATE) == (480, 300, 1200)
    assert (rules.HardProblem.FAILED, rules.HardProblem.SOON, rules.HardProblem.LONG) == (3, 2, 1200)
    assert (rules.Adrift.WAIT, rules.Adrift.BREAK) == (600, 1200)
    assert (rules.Scattered.MANY, rules.Scattered.WINDOW) == (8, 240)
    for said in (
        "eight minutes of work, or for five minutes if you have said that it is hard going, or for"
        " twenty minutes after long work with one thing",
        "Three failed attempts", "or two if you have said that it is hard going or have been at it for twenty minutes",
        "Ten minutes of videos", "or twenty minutes after long work", "Eight of them in four minutes",
    ):
        assert said in told


@pytest.mark.parametrize(("words", "name"), [
    ("The same error", "same error"), ("A hard problem", "hard problem"), ("Somewhere else", "adrift"),
    ("Many pages", "scattered"),
])
def test_each_reason_is_switched_off_where_its_words_stand(words: str, name: str) -> None:
    page, store, heard = interruptions()
    switch = control_of(page, words)
    assert switch.isChecked() and spoken(switch) == words
    switch.click()
    assert heard == [{"change": {"reasons_off": (name,)}}] and not switch.isChecked()
    others = [control_of(page, other) for _, other, _ in REASONS if other != words]
    assert all(other.isChecked() for other in others)
    store.hear({"settings": {"reasons_off": [name]}})
    switch.click()
    assert heard[-1] == {"change": {"reasons_off": ()}} and switch.isChecked()


def test_the_words_of_a_reason_say_what_its_rule_does() -> None:
    """The name goes to the daemon, and the words are read by the person: they belong together."""

    told = {name: words for name, _, words in REASONS}
    for name, word in (
        ("same error", "explains it"), ("hard problem", "LeetCode"), ("adrift", "videos"), ("scattered", "bring that one forward"),
    ):
        assert word in told[name]


def test_with_every_reason_off_nobody_is_told_that_cortex_speaks() -> None:
    page, _, heard = interruptions()
    for _, words, _ in REASONS:
        control_of(page, words).click()
    assert page.first_line.text() == "Cortex has nothing to speak about."
    assert heard[-1] == {"change": {"reasons_off": tuple(NAMES)}}


def test_why_a_reason_stays_on_is_told_in_the_row_that_was_pressed() -> None:
    page, store, _ = interruptions(breaks=False)
    control_of(page, "Many pages").click()
    store.hear({"settings": {}, "refused": {"reasons_off": "there is no such setting"}})
    pump()
    told = {words: row_of(page, words).trouble.text() for _, words, _ in REASONS}
    assert told == {**dict.fromkeys(told, ""), "Many pages": "There is no such setting."}
    assert control_of(page, "Many pages").isChecked()


def test_a_reason_nobody_here_knows_is_left_as_it_is() -> None:
    page, _, heard = interruptions(reasons_off=["one of tomorrow"])
    control_of(page, "Many pages").click()
    assert heard == [{"change": {"reasons_off": ("one of tomorrow", "scattered")}}]


# -- breaks -----------------------------------------------------------------


def test_when_a_break_comes_is_asked_once_there_are_any() -> None:
    page, _, heard = interruptions(breaks=False)
    assert "After" not in [row.title.text() for row in page.findChildren(Row) if row.isVisible()]
    control_of(page, "Offer a break").click()
    after = control_of(page, "After")
    assert after.isVisible() and after.button.words == "50 min"
    after.button.click()
    assert [one.words for one in after.choices] == ["25 min", "50 min", "1 h 30 min", "2 h", "Leave it"]
    after.choices[2].click()
    assert heard[-1] == {"change": {"break_after_minutes": 90}}


def test_what_was_configured_by_hand_is_shown_as_it_is() -> None:
    page, store, _ = interruptions(break_after_minutes=60, breaks=True)
    assert control_of(page, "After").button.words == "1 h"
    store.hear({"settings": {"break_after_minutes": 95, "breaks": True}})
    assert control_of(page, "After").button.words == "1 h 35 min"


# -- the week ---------------------------------------------------------------


def test_the_week_is_drawn_said_and_cleared() -> None:
    page, store, heard = interruptions()
    assert page.said.isVisible() and page.said.text() == "None. Any hour is fine."
    assert not page.wipe.isVisible()
    page.quiet_hours.go((6, 9))
    page.quiet_hours.turn()
    assert heard == [{"change": {"quiet_hours": {"sunday": ((9, 10),)}}}]
    assert page.said.text() == "Quiet on Sunday from 9 to 10." and page.wipe.isVisible()
    store.hear({"settings": {"quiet_hours": {"sunday": [[9, 10]]}}})
    assert page.quiet_hours.week == {"sunday": ((9, 10),)}
    assert spoken(page.wipe) == "Quiet hours, Clear"
    page.wipe.click()
    assert heard[-1] == {"change": {"quiet_hours": {}}} and page.quiet_hours.week == {}
    store.hear({"settings": {}, "refused": {"quiet_hours": "No"}})
    assert page.week_trouble.text() == "No."


def test_a_week_that_nobody_takes_goes_back_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    page, _, _ = interruptions(height=360)
    page.quiet_hours.go((6, 9))
    page.quiet_hours.turn()
    until(page.week_trouble.isVisible)
    pump()
    assert page.week_trouble.text() == as_said(NOT_TAKEN) and page.quiet_hours.week == {}
    assert in_sight(page.week_trouble, page)


def test_a_week_that_was_cleared_can_be_put_back_until_another_is_drawn() -> None:
    week = {"monday": ((9, 11),), "sunday": ((0, 24),)}
    page, _, heard = interruptions(quiet_hours=week)
    page.wipe.click()
    assert page.quiet_hours.week == {} and page.wipe.words == "Put them back"
    page.wipe.click()
    assert heard[-1] == {"change": {"quiet_hours": week}} and page.quiet_hours.week == week
    page.wipe.click()
    page.quiet_hours.go((2, 7))
    page.quiet_hours.turn()
    page.quiet_hours.turn()
    assert page.quiet_hours.week == {} and not page.wipe.isVisible()


def test_a_week_of_many_kinds_of_days_is_read_out_in_full_and_written_in_short() -> None:
    page, _, _ = interruptions(quiet_hours={
        name: [[9 + at, 12 + at]] for at, name in enumerate(("monday", "tuesday", "wednesday", "friday"))
    })
    assert page.said.text() == "Quiet for 12 hours, on four days."
    assert spoken(page.said).startswith("Quiet on Monday from 9 to 12, on Tuesday from 10 to 13,")
    window = page.window()
    assert (
        place(page.wipe, window).top() + page.wipe.baseline
        == place(page.said, window).top() + page.said.baseline
    ), "and Clear stands on its line"


def test_how_the_keyboard_draws_stands_there_only_while_it_is_there() -> None:
    page, _, _ = interruptions()
    words = page.said.y()
    assert not page.how.isVisible()
    page.quiet_hours.go((0, 9))
    pump()
    assert page.how.isVisible() and page.how.text() == HOW
    page.window().setFocus()
    pump()
    assert not page.how.isVisible() and page.said.y() == words


def test_in_the_smallest_window_the_keyboard_never_leaves_the_sight() -> None:
    store, _ = running()
    page = InterruptionsPage(store, calendar=calendar)
    window = opened(framed("interruptions", page, store, SettingsPage.LEAST))
    for _ in range(20):
        QTest.keyClick(window.focusWidget() or window, Qt.Key.Key_Tab)
        pump()
        if window.focusWidget() is page.quiet_hours.here:
            break
    for day in range(7):
        assert page.quiet_hours.here.place == (day, 9)
        assert in_sight(page.quiet_hours.here, page) and in_sight(page.quiet_hours, page)
        QTest.keyClick(window.focusWidget(), Qt.Key.Key_Down)
        pump()


# -- hours that are quiet because of a finding ------------------------------


def test_hours_that_a_finding_keeps_quiet_can_be_let_go_of_here() -> None:
    page, _, _ = interruptions()
    acts: list[object] = []
    page.let_go.connect(acts.append)
    assert not page.found.isVisible()
    page.apply_quiet((9, 11))
    finding = tell_hours(DeepestHours(9, 11, 5, 7, "kept"), calendar())
    row = row_of(page, finding.title)
    assert row.help.text() == finding.text and spoken(button(page, "Undo")) == f"{finding.title}, Undo"
    button(page, "Undo").click()
    button(page, "Undo").click()
    assert acts == [FindingAct(id=finding.id, act="let_go")], "it waits for an answer"
    page.apply_quiet((9, 11))
    assert button(page, "Undo").busy, "the same again is none"
    button(page, "Undo").setFocus()
    page.apply_quiet(None)
    pump()
    assert not page.found.isVisible() and page.window().focusWidget() is page.first_line


def test_what_is_not_let_go_of_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    page, _, _ = interruptions()
    page.apply_quiet((9, 11))
    button(page, "Undo").click()
    until(page.found.trouble.isVisible)
    assert page.found.trouble.text() == as_said(NOT_TAKEN) and not button(page, "Undo").busy
    page.apply_quiet((14, 16))
    assert not page.found.trouble.isVisible() and row_of(page, "14 to 16 is your deepest time.")


def test_without_cortex_nobody_could_let_go_of_them() -> None:
    page, store, _ = interruptions()
    page.apply_quiet((9, 11))
    store.lose()
    assert not page.found.isVisible()
    store.hear({"settings": {}})
    assert page.found.isVisible()


# -- all of it --------------------------------------------------------------


def test_the_same_report_again_paints_nothing() -> None:
    settings = {"quiet_hours": {"monday": [[18, 24]]}, "breaks": True, "reasons_off": ["adrift"]}
    store, _ = running(**settings)
    window = opened(framed("interruptions", InterruptionsPage(store, calendar=calendar), store))
    assert_at_rest(window)
    with counted() as count:
        store.hear({"settings": settings})
        pump()
    assert (count.paints, count.layouts) == (0, 0)


def test_the_whole_way_can_be_gone_by_keyboard() -> None:
    store, heard = running()
    window: AppWindow = opened(framed("interruptions", InterruptionsPage(store, calendar=calendar), store))
    # The list, the switch, how often: and then the answer that holds has the keyboard.
    for key in (Qt.Key.Key_Tab, Qt.Key.Key_Tab, Qt.Key.Key_Tab, Qt.Key.Key_Space, Qt.Key.Key_Tab, Qt.Key.Key_Return):
        at: QWidget = window.focusWidget() or window
        QTest.keyClick(at, key)
    assert heard == [{"change": {"suggestions_an_hour": 4}}]
