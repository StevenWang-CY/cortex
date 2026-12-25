"""The page "Focus and strain", in the words a person reads and with the presses they make."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.views.settings.focus import FocusPage
from cortex.apps.desktop_shell.views.settings.store import MOMENT, NOT_TAKEN, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import FocusView, SaidAct
from cortex.scripts.desktop_scenes import STOPPED, documents
from cortex.scripts.desktop_scenes.focus import view_of
from cortex.scripts.desktop_scenes.settings import framed
from cortex.scripts.desktop_scenes.today import nobody_answers
from cortex.tests.support.desktop import (
    assert_at_rest,
    chain,
    counted,
    main_buttons,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read
from cortex.tests.support.settings import button, control_of, in_sight, opened, row_of, running
from cortex.tests.unit.desktop.listening import everything_read_out

HOW, SWITCH, ASK = "How was the last half hour?", "Estimate focus and strain", "Ask me how it was"
ROWS = [HOW, SWITCH, ASK]


def page_on(
    state: str | FocusView | None = "with one thing", height: int = 900, **settings: Any
) -> tuple[FocusPage, Store, list[dict[str, Any]]]:
    store, heard = running(**settings)
    page = FocusPage(store)
    if state is not None:
        page.apply(view_of(state) if isinstance(state, str) else state)
    shown(page, width=700, height=height)
    return page, store, heard


def rows_of(page: FocusPage) -> list[str]:
    return [row.title.text() for row in page.findChildren(Row) if row.isVisible()]


def pressed(page: FocusPage) -> list[object]:
    """All that leaves the page."""

    acts: list[object] = []
    for signal in (page.said, page.place_wanted, page.remedy_wanted):
        signal.connect(acts.append)
    page.forget_wanted.connect(lambda: acts.append("forget"))
    return acts


# -- what stands there ------------------------------------------------------


@pytest.mark.parametrize("state", list(documents("focus")))
def test_every_word_of_the_document_can_be_read(state: str) -> None:
    view = view_of(state)
    page, _, _ = page_on(view, keyboard_and_mouse=view.on)
    seen = " / ".join(one.words for one in read(page.window()))
    said = [view.title, view.text, view.usual_note, view.silent, view.connect]
    if view.how is not None:
        words = view.how.answers if view.how.said is None else (view.how.said,)
        said += [view.how.text, *(word.label for word in words)]
    if view.learned is not None:
        said += [view.learned.title, view.learned.text]
    missing = [words for words in said if words and words.replace(" ", "") not in seen.replace(" ", "")]
    assert missing == [], seen


def test_the_page_is_a_line_a_drawing_three_rows_and_a_way_to_be_rid_of_it() -> None:
    page, _, _ = page_on()
    assert rows_of(page) == ROWS
    assert not page.about.isVisible() and page.usual.isVisible() and page.forget.isVisible()
    assert spoken(page.usual.line).startswith("On a usual day you work from 8:30")
    assert not main_buttons(page), "nothing here waits to be done"


def test_how_to_read_the_drawing_stands_above_it() -> None:
    """Under a headline that ends with a time, the drawing would else be taken for today."""

    page, _, _ = page_on()
    assert page.usual.note.geometry().bottom() < page.usual.line.geometry().top()


def test_switched_off_nothing_is_explained_that_is_not_there() -> None:
    page, _, _ = page_on("switched off", keyboard_and_mouse=False)
    assert page.first_line.text() == "Switched off." and rows_of(page) == [SWITCH]
    assert not page.usual.isVisible() and page.forget.isVisible(), "what it knew is still there"


def test_while_others_look_on_only_the_switch_is_left() -> None:
    page, _, _ = page_on()
    page.apply(FocusView(rev=2, title="Others may see this screen.", text="It is back later."))
    pump()
    assert rows_of(page) == [SWITCH] and not page.usual.isVisible()


def test_an_older_document_says_nothing_about_now() -> None:
    page, _, _ = page_on(view_of("with several things", rev=5))
    page.apply(view_of("with one thing", rev=4))
    assert page.first_line.text() == "With several things in the last minutes."


# -- before there is a document, and without Cortex ---------------------------


def test_nobody_reads_that_there_is_a_wait_if_there_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    page, _, _ = page_on(None)
    assert [one.words for one in read(page.window())] == [], "for as long as nobody has noticed"
    page.apply(view_of("with one thing"))
    assert page.first_line.text() == "With one thing since 14:20."


def test_a_wait_that_somebody_notices_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "SLOW_MS", 20)
    page, _, _ = page_on(None)
    until(lambda: page.first_line.text() == MOMENT)
    assert rows_of(page) == [] and not page.forget.isVisible()
    page.apply(view_of("with one thing"))
    assert rows_of(page) == ROWS


def test_without_cortex_it_says_so_and_only_the_switch_can_wait() -> None:
    page, store, heard = page_on()
    acts = pressed(page)
    store.lose(STOPPED)
    pump()
    assert page.first_line.text() == STOPPED.title and page.about.text() == STOPPED.text
    assert rows_of(page) == [SWITCH] and not page.forget.isVisible() and not page.usual.isVisible()
    button(page, "Start Cortex").click()
    assert acts == ["start"]
    control_of(page, SWITCH).click()
    assert heard == [], "nobody would hear it"
    store.hear({"settings": {}})
    assert heard == [{"change": {"keyboard_and_mouse": False}}], "now somebody does"
    page.apply(view_of("switched off", rev=1))
    assert page.first_line.text() == "Switched off.", "it counts its documents anew"


def test_in_the_frame_nobody_says_it_a_second_time() -> None:
    store, _ = running()
    page = FocusPage(store)
    window = opened(framed("focus", page, store))
    store.lose(STOPPED)
    pump()
    words = [one.words for one in read(window)]
    assert " / ".join(words).count(STOPPED.title) == 1 and words.count("Start Cortex") == 1
    assert [one.words for one in main_buttons(window)] == ["Start Cortex"]


# -- the switch, and who is silent ----------------------------------------------


def test_the_switch_holds_at_once_and_says_why_if_it_did_not() -> None:
    page, store, heard = page_on()
    switch = control_of(page, SWITCH)
    assert switch.isChecked()
    switch.click()
    assert heard == [{"change": {"keyboard_and_mouse": False}}] and not switch.isChecked()
    store.hear({"settings": {}, "refused": {"keyboard_and_mouse": "It could not be saved"}})
    assert switch.isChecked() and row_of(page, SWITCH).trouble.text() == "It could not be saved."


def test_what_cannot_be_told_without_it_has_the_one_filled_button() -> None:
    page, _, _ = page_on("nobody says what is open")
    acts = pressed(page)
    [connect] = main_buttons(page)
    assert connect.words == "Connect Chrome" and rows_of(page) == ROWS
    connect.click()
    assert acts == ["programs"]


def test_who_else_is_silent_has_a_row_and_no_filled_button() -> None:
    page, _, _ = page_on("two are silent")
    acts = pressed(page)
    assert not main_buttons(page)
    connect = button(page, "Connect them")
    assert spoken(connect).startswith("Chrome and VS Code aren’t connected"), "whom, for those who listen"
    connect.click()
    assert acts == ["programs"]


# -- how it was -------------------------------------------------------------------


def test_it_is_said_in_one_of_three_words_until_it_is_taken_back(monkeypatch: pytest.MonkeyPatch) -> None:
    aloud = everything_read_out(monkeypatch)
    page, _, _ = page_on()
    acts = pressed(page)
    assert [one.words for one in page.how.answers if one.isVisible()] == ["Easy", "As usual", "Hard going"]
    hard = button(page, "Hard going")
    hard.click()
    hard.click()
    assert acts == [SaidAct(word="hard")], "once is enough"
    page.apply(view_of("said so"))
    said = "Hard going, you said at 15:12. That holds until about 17:15."
    assert row_of(page, HOW).help.text() == said and aloud == [said]
    assert not any(one.isVisible() for one in page.how.answers)
    button(page, "Take it back").click()
    assert acts[1:] == [SaidAct(word="hard", take_back=True)]
    page.apply(view_of("with one thing"))
    assert button(page, "Hard going") is hard and not hard.busy and not page.how.take_back.isVisible()


@pytest.mark.parametrize(("label", "word"), [("Easy", "easy"), ("As usual", "usual"), ("Hard going", "hard")])
def test_each_word_is_the_one_that_stands_there(label: str, word: str) -> None:
    page, _, _ = page_on()
    acts = pressed(page)
    button(page, label).click()
    assert acts == [SaidAct.model_validate({"word": word})]


def test_after_half_an_hour_it_can_be_said_anew_though_the_last_word_holds() -> None:
    page, _, _ = page_on("said so a while ago")
    assert "until about 16:30" in row_of(page, HOW).help.text()
    assert all(one.isVisible() for one in page.how.answers) and not page.how.take_back.isVisible()


def test_the_keyboard_goes_along_to_what_stands_there_then() -> None:
    page, _, _ = page_on()
    page.how.answers[0].setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(page.how.answers[0], Qt.Key.Key_Return)
    page.apply(view_of("said that it was easy"))
    pump()
    assert page.window().focusWidget() is page.how.take_back


def test_what_is_told_meanwhile_is_no_answer_to_the_press() -> None:
    page, _, _ = page_on()
    button(page, "Hard going").click()
    page.apply(view_of("with several things"))
    assert all(one.busy for one in page.how.answers), "and nobody says two things at once"


def test_a_press_that_nobody_takes_says_so_and_is_set_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    page, _, _ = page_on(height=300)
    acts = pressed(page)
    button(page, "Hard going").click()
    trouble = row_of(page, HOW).trouble
    until(trouble.isVisible)
    pump()
    assert trouble.text() == as_said(NOT_TAKEN) and in_sight(trouble, page)
    button(page, "Hard going").click()
    assert len(acts) == 2 and not trouble.isVisible()


# -- what it learns -----------------------------------------------------------------------


def test_whoever_wants_to_be_asked_says_so_and_nothing_else_is_asked_of_them() -> None:
    page, _, heard = page_on()
    assert not control_of(page, ASK).isChecked(), "nobody is asked who has not switched it on"
    control_of(page, ASK).click()
    assert heard == [{"change": {"ask_how_it_was": True}}]


def test_what_it_has_learned_stands_under_a_name_of_its_own() -> None:
    page, _, _ = page_on("it has learned")
    assert page.learned.heading.text() == "What it learns from you"
    assert page.learned.about.text().startswith("It has learned to tell. Of your last 100 answers")
    page.apply(view_of("switched off", rev=2))
    pump()
    assert not page.learned.isVisible()


# -- forgetting -------------------------------------------------------------------------


def test_it_asks_before_it_forgets_and_only_the_answer_is_red() -> None:
    page, _, _ = page_on()
    acts = pressed(page)
    ask = page.forget.ask
    assert ask.button.kind == "plain" and not page.forget.meaning.isVisible()
    ask.button.click()
    pump()
    assert page.forget.meaning.text().endswith("The days themselves stay.")
    assert [(one.words, one.kind) for one in ask.choices] == [("Erase it", "stop"), ("Never mind", "plain")]
    assert page.window().focusWidget() is ask.choices[1], "a quick Return forgets nothing"
    ask.choices[1].click()
    assert acts == []


@pytest.mark.parametrize(("gone", "said"), [
    (True, "It is gone."), (False, "Cortex can’t tell if it is gone. Try again in a moment."),
])
def test_what_became_of_it_is_said_until_somebody_leaves(gone: bool, said: str) -> None:
    page, _, _ = page_on()
    acts = pressed(page)
    page.forget.ask.open()
    page.forget.ask.choices[0].click()
    assert acts == ["forget"] and page.forget.ask.button.busy
    page.apply_forgotten(gone)
    assert page.forget.why.text() == said and not page.forget.ask.button.busy
    page.window().close()
    page.window().show()
    pump()
    assert not page.forget.why.isVisible()


def test_if_nobody_says_what_became_of_it_nobody_can_tell() -> None:
    page, _, _ = page_on()
    page.forget.ask.open()
    page.forget.ask.choices[0].click()
    nobody_answers(page)
    assert page.forget.why.text().startswith("Cortex can’t tell if it is gone.")
    assert not page.forget.ask.button.busy, "it can be tried again"


def test_a_question_does_not_wait_for_somebody_to_come_back() -> None:
    page, _, _ = page_on()
    page.forget.ask.open()
    page.window().close()
    page.window().show()
    pump()
    assert not page.forget.ask.is_open and not page.forget.meaning.isVisible()


# -- all of it ----------------------------------------------------------------------------


def test_the_same_again_paints_nothing() -> None:
    store, _ = running()
    page = FocusPage(store)
    page.apply(view_of("with one thing"))
    window = opened(framed("focus", page, store))
    assert_at_rest(window)
    with counted() as count:
        page.apply(view_of("with one thing", rev=2))
        store.hear({"settings": {}})
        pump()
    assert (count.paints, count.layouts) == (0, 0), count.who


def test_the_whole_way_can_be_gone_by_keyboard() -> None:
    page, _, _ = page_on()
    assert [spoken(one) for one in chain(page.window())] == [
        f"{HOW}, Easy", f"{HOW}, As usual", f"{HOW}, Hard going", SWITCH, ASK, "Erase what it knows",
    ]
    acts = pressed(page)
    for key in (Qt.Key.Key_Tab, Qt.Key.Key_Tab, Qt.Key.Key_Return):
        QTest.keyClick(page.window().focusWidget() or page.window(), key)
    assert acts == [SaidAct(word="usual")]
