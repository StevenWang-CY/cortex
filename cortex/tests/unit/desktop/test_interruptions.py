"""Interruptions: how often, when never, and about what. In the words a person reads."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, get_args

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.keyboard import is_by_key
from cortex.apps.desktop_shell.views.settings.hour import HOW
from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.speaking import MOST, REASONS, first_line
from cortex.apps.desktop_shell.views.settings.store import NOT_TAKEN, Chosen, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import Silence, SpokenView
from cortex.scripts.desktop_scenes import STOPPED
from cortex.scripts.desktop_scenes.settings import calendar, framed
from cortex.services.noticing import rules
from cortex.tests.support.desktop import (
    assert_at_rest,
    counted,
    place,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.settings import control_of, in_sight, opened, row_of, running

NAMES = [name for name, *_ in REASONS]
SPOKEN = SpokenView(
    rev=1, text="In the last four weeks Cortex spoke nine times.",
    silent=(
        Silence(reason="adrift", line="Silent until Friday.", label="Speak again"),
        Silence(reason="break", line="Silent until 30 December.", label="Speak again"),
    ),
)


def interruptions(height: int = 1600, **settings: Any) -> tuple[InterruptionsPage, Store, list[dict[str, Any]]]:
    store, heard = running(**settings)
    page = InterruptionsPage(store, calendar=calendar)
    shown(page, width=700, height=height)
    return page, store, heard


# -- the first line ---------------------------------------------------------


@pytest.mark.parametrize(("chosen", "line"), [
    (Chosen(suggestions=False, offer_breaks="every"), "Cortex says nothing by itself."),
    (Chosen(suggestions_an_hour=1), "Cortex speaks at most once an hour."),
    (Chosen(), "Cortex speaks at most twice an hour."),
    (Chosen(suggestions_an_hour=6), "Cortex speaks at most six times an hour."),
    (Chosen(suggestions_an_hour=10), "Cortex speaks at most six times an hour."),
    (Chosen(suggestions_an_hour=None), "Cortex speaks at most six times an hour."),
    (Chosen(offer_breaks="never"), "Cortex speaks at most twice an hour."),
    (Chosen(reasons_off=("same error",)), "Cortex speaks at most twice an hour."),
    (Chosen(reasons_off=(*NAMES, "one of tomorrow")), "Cortex has nothing to speak about."),
])
def test_the_first_line_is_the_answer(chosen: Chosen, line: str) -> None:
    assert first_line(chosen)[0] == line


@pytest.mark.parametrize(("breaks", "besides", "alone"), [
    ("now and then", "", "It offers a break once a day."),
    ("every", " Regular breaks are not counted.", "It offers a break after one hour thirty of work."),
    ("never", "", "Your day goes on drawing itself."),
])
def test_the_limit_is_true_and_only_what_is_outside_it_is_named(breaks: str, besides: str, alone: str) -> None:
    now = Chosen(offer_breaks=breaks, break_after_minutes=90)
    assert first_line(now)[1] == f"It offers one step, and nothing is done before you press.{besides}"
    assert first_line(replace(now, reasons_off=tuple(NAMES)))[1] == alone


def test_ten_minutes_apart_no_more_than_six_fit_into_an_hour() -> None:
    page, _, _ = interruptions(suggestions_an_hour=None)
    ask = control_of(page, "How often")
    assert MOST == 6 and ask.button.words == "6 an hour"
    ask.button.click()
    assert [spoken(one) for one in ask.choices] == [
        "1 an hour", "2 an hour", "4 an hour", "6 an hour, chosen", "Never mind",
    ]


def test_the_answer_changes_with_what_is_chosen() -> None:
    page, _, heard = interruptions()
    assert page.first_line.text() == "Cortex speaks at most twice an hour."
    ask = control_of(page, "How often")
    ask.button.click()
    ask.choices[0].click()
    assert page.first_line.text() == "Cortex speaks at most once an hour."
    assert heard == [{"change": {"suggestions_an_hour": 1}}]


def test_there_is_one_limit() -> None:
    page, _, _ = interruptions()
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
    assert page.quiet_hours.isVisible() and "before you press" in page.about.text()


def test_suggestions_that_are_switched_off_elsewhere_take_the_keyboard_from_nobody_else() -> None:
    page, store, _ = interruptions()
    page.quiet_hours.go((2, 9))
    store.hear({"settings": {"suggestions": False}})
    pump()
    assert page.window().focusWidget() is page.first_line


# -- what about -------------------------------------------------------------


def test_the_four_reasons_are_those_of_the_rules() -> None:
    """In the words of the page, with the numbers the rules really go by on an ordinary day. One
    line is enough for each."""

    assert NAMES == list(get_args(rules.Name))
    assert (rules.SameError.WAIT, rules.HardProblem.FAILED) == (480, 3)
    assert (rules.Adrift.WAIT, rules.Adrift.BREAK) == (600, 1200)
    assert (rules.Scattered.MANY, rules.Scattered.WINDOW) == (8, 240)
    for said, (*_, words) in zip(
        (
            "After eight minutes", "After three failed", "After ten minutes, or twenty of videos",
            "After eight in four minutes",
        ),
        REASONS, strict=True,
    ):
        assert words.startswith(said) and words.count(".") == 1
        assert len(typeset(words, face("body"), 560).lines) == 1


@pytest.mark.parametrize(("words", "name"), [
    ("The same error", "same error"), ("A hard problem", "hard problem"), ("Videos and social sites", "adrift"),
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
        ("same error", "explains it"), ("hard problem", "LeetCode"), ("adrift", "videos"), ("scattered", "where you had stayed"),
    ):
        assert word in told[name]


def test_with_every_reason_off_nobody_is_told_that_cortex_speaks() -> None:
    page, _, heard = interruptions()
    for _, words, _ in REASONS:
        control_of(page, words).click()
    assert page.first_line.text() == "Cortex has nothing to speak about."
    assert heard[-1] == {"change": {"reasons_off": tuple(NAMES)}}


def test_why_a_reason_stays_on_is_told_in_the_row_that_was_pressed() -> None:
    page, store, _ = interruptions()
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


def test_there_are_three_answers_about_breaks() -> None:
    page, _, heard = interruptions()
    ask, row = control_of(page, "Offer a break"), row_of(page, "Offer a break")
    assert ask.button.words == "Now and then"
    assert row.help.text() == (
        "Once a day, after an hour and a half or more, and again only if you took the first."
    )
    ask.button.click()
    assert [spoken(one) for one in ask.choices] == [
        "Now and then, chosen", "Regularly", "Not at all", "Never mind",
    ]
    ask.choices[2].click()
    pump()
    assert heard == [{"change": {"offer_breaks": "never"}}] and ask.button.words == "Not at all"
    assert row.help.text() == "", "there is nothing to explain"


def test_with_a_help_and_without_one_the_row_is_as_high_as_every_other() -> None:
    page, store, _ = interruptions(offer_breaks="never")
    row, bare, helped = (row_of(page, title) for title in ("Offer a break", "How often", "The same error"))
    for answer, like in (("never", bare), ("now and then", helped), ("every", bare)):
        store.hear({"settings": {"offer_breaks": answer}})
        pump()
        assert row.height() == like.height(), answer


def test_after_how_much_work_is_asked_only_if_they_come_regularly() -> None:
    page, _, heard = interruptions()
    assert "After" not in [row.title.text() for row in page.findChildren(Row) if row.isVisible()]
    ask = control_of(page, "Offer a break")
    ask.button.click()
    ask.choices[1].click()
    pump()
    after = control_of(page, "After")
    assert after.isVisible() and after.button.words == "50 min"
    after.button.click()
    assert [one.words for one in after.choices] == ["25 min", "50 min", "1 h 30 min", "2 h", "Never mind"]
    after.choices[2].click()
    assert heard[-1] == {"change": {"break_after_minutes": 90}}


def test_what_was_configured_by_hand_is_shown_as_it_is() -> None:
    page, store, _ = interruptions(break_after_minutes=60, offer_breaks="every")
    assert control_of(page, "After").button.words == "1 h"
    store.hear({"settings": {"break_after_minutes": 95, "offer_breaks": "every"}})
    assert control_of(page, "After").button.words == "1 h 35 min"


# -- what came of what was said ------------------------------------------------


def silent(page: InterruptionsPage) -> dict[str, str]:
    """In which rows it is said that Cortex is silent, and for how long."""

    return {
        row.title.text(): silenced.line.text()
        for row, silenced in page.silenced.values() if silenced.isVisible()
    }


def test_what_came_of_it_stands_in_one_line_above_what_cortex_speaks_about() -> None:
    page, _, _ = interruptions()
    about = page.reasons.about
    assert not about.isVisible()
    said = "In the last four weeks Cortex spoke eleven times, and you took it up six times."
    page.apply_spoken(SPOKEN.model_copy(update={"text": said}))
    pump()
    assert about.isVisible() and about.text() == said and len(about.block.lines) == 1


def test_a_silence_stands_where_it_belongs_and_nothing_is_switched_off() -> None:
    page, _, heard = interruptions()
    page.apply_spoken(SPOKEN)
    pump()
    assert silent(page) == {"Videos and social sites": "Silent until Friday.", "Offer a break": "Silent until 30 December."}
    assert control_of(page, "Videos and social sites").isChecked() and heard == []
    assert spoken(page.silenced["adrift"][1].button) == "Videos and social sites, Speak again"


@pytest.mark.parametrize("name", ["adrift", "break"])
def test_it_speaks_again_once_somebody_wants_it(name: str) -> None:
    page, _, _ = interruptions()
    asked: list[str] = []
    page.speak_again.connect(asked.append)
    page.apply_spoken(SPOKEN)
    row, silenced = page.silenced[name]
    silenced.button.setFocus(Qt.FocusReason.TabFocusReason)
    silenced.button.click()
    silenced.button.click()
    page.apply_spoken(SPOKEN.model_copy(update={"rev": 2, "text": "Something else is new."}))
    assert asked == [name] and silenced.button.busy, "until there is an answer"
    left = tuple(one for one in SPOKEN.silent if one.reason != name)
    page.apply_spoken(SPOKEN.model_copy(update={"rev": 3, "silent": left}))
    pump()
    assert not silenced.isVisible() and len(silent(page)) == 1
    assert page.window().focusWidget() is row.target and is_by_key(row.target), "whoever was there is beside it"


def test_whoever_presses_twice_switches_nothing_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer may be there before the second press, and the switch is where the button was."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    page, _, heard = interruptions()
    page.speak_again.connect(lambda _: page.apply_spoken(SPOKEN.model_copy(update={"rev": 2, "silent": ()})))
    page.apply_spoken(SPOKEN)
    page.silenced["adrift"][1].button.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(page.window().focusWidget(), Qt.Key.Key_Return)
    assert silent(page) == {} and heard == [] and control_of(page, "Videos and social sites").isChecked()


def test_what_nobody_takes_says_so_and_can_be_pressed_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    page, _, _ = interruptions()
    page.apply_spoken(SPOKEN)
    silenced = page.silenced["adrift"][1]
    silenced.button.click()
    until(silenced.why.isVisible)
    assert silenced.why.text() == as_said(NOT_TAKEN) and not silenced.button.busy
    silenced.button.click()
    assert not silenced.why.isVisible()


def test_of_what_is_switched_off_nobody_is_told_that_it_is_silent() -> None:
    page, _, _ = interruptions()
    page.apply_spoken(SPOKEN)
    control_of(page, "Videos and social sites").click()
    ask = control_of(page, "Offer a break")
    ask.button.click()
    ask.choices[1].click()
    assert silent(page) == {}, "whoever wants them regularly gets them"
    control_of(page, "Videos and social sites").click()
    pump()
    assert list(silent(page)) == ["Videos and social sites"]


def test_without_cortex_nothing_is_offered_that_nobody_would_hear() -> None:
    page, store, _ = interruptions()
    page.apply_spoken(SPOKEN)
    store.lose(STOPPED)
    pump()
    assert silent(page) == {} and not page.reasons.about.isVisible()
    store.hear({"settings": {}})
    page.apply_spoken(SPOKEN.model_copy(update={"rev": 0}))
    assert len(silent(page)) == 2, "it counts its documents anew"


def test_an_older_document_says_nothing_about_now() -> None:
    page, _, _ = interruptions()
    page.apply_spoken(SPOKEN.model_copy(update={"rev": 3}))
    page.apply_spoken(SpokenView(rev=2))
    assert len(silent(page)) == 2
    page.apply_spoken(SpokenView(rev=4))
    assert silent(page) == {} and page.reasons.about.text() == "", "others may see the screen now"


# -- the week ---------------------------------------------------------------


def test_the_week_is_drawn_said_and_cleared() -> None:
    page, store, heard = interruptions()
    assert not page.said.isVisible() and not page.wipe.isVisible(), "the empty lines say it"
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
    assert page.quiet_hours.week == {} and (page.said.text(), page.wipe.words) == ("Cleared.", "Put them back")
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


# -- all of it --------------------------------------------------------------


def test_the_same_report_again_paints_nothing() -> None:
    settings = {"quiet_hours": {"monday": [[18, 24]]}, "reasons_off": ["scattered"]}
    store, _ = running(**settings)
    page = InterruptionsPage(store, calendar=calendar)
    page.apply_spoken(SPOKEN)
    window = opened(framed("interruptions", page, store))
    assert_at_rest(window)
    with counted() as count:
        store.hear({"settings": settings})
        page.apply_spoken(SPOKEN.model_copy(update={"rev": 2}))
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
