"""The page "Focus and strain", in the words a person reads and with the presses they make."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.ui.button import Button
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

ROWS = ["Estimate focus and strain", "It is hard going", "Look whether I am there"]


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
    page.camera_access_wanted.connect(lambda: acts.append("camera access"))
    return acts


# -- what stands there ------------------------------------------------------


@pytest.mark.parametrize("state", list(documents("focus")))
def test_every_word_of_the_document_can_be_read(state: str) -> None:
    view = view_of(state)
    chosen = {"look_if_there": view.look is not None and bool(view.look.allow or view.look.cameras)}
    page, _, _ = page_on(view, keyboard_and_mouse=view.on, **chosen)
    seen = " / ".join(one.words for one in read(page.window()))
    said = [view.title, view.text, view.usual_note, view.silent, view.connect]
    if view.hard is not None:
        said += [view.hard.text, view.hard.label]
    if view.look is not None:
        said += [view.look.note, view.look.allow, *(one.name for one in view.look.cameras if one.chosen)]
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
    assert page.first_line.text() == "Switched off." and rows_of(page) == ROWS[:1]
    assert not page.usual.isVisible() and page.forget.isVisible(), "what it knew is still there"


def test_while_others_look_on_only_the_switch_is_left() -> None:
    page, _, _ = page_on()
    page.apply(FocusView(rev=2, title="Others may see this screen.", text="It is back later."))
    pump()
    assert rows_of(page) == ROWS[:1] and not page.usual.isVisible()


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
    assert rows_of(page) == ROWS[:1] and not page.forget.isVisible() and not page.usual.isVisible()
    button(page, "Start Cortex").click()
    assert acts == ["start"]
    control_of(page, ROWS[0]).click()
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
    switch = control_of(page, ROWS[0])
    assert switch.isChecked()
    switch.click()
    assert heard == [{"change": {"keyboard_and_mouse": False}}] and not switch.isChecked()
    store.hear({"settings": {}, "refused": {"keyboard_and_mouse": "It could not be written down"}})
    assert switch.isChecked() and row_of(page, ROWS[0]).trouble.text() == "It could not be written down."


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


# -- it is hard going -------------------------------------------------------------


def test_it_is_hard_going_until_it_is_taken_back(monkeypatch: pytest.MonkeyPatch) -> None:
    aloud = everything_read_out(monkeypatch)
    page, _, _ = page_on()
    acts = pressed(page)
    say_so = button(page, "Say so")
    say_so.click()
    say_so.click()
    assert acts == [SaidAct(word="hard")], "once is enough"
    page.apply(view_of("said so"))
    assert row_of(page, ROWS[1]).help.text() == "Said at 14:32, holds until about 16:30."
    assert aloud == ["Said at 14:32, holds until about 16:30."]
    button(page, "Take it back").click()
    assert acts[1:] == [SaidAct(word="hard", take_back=True)]
    page.apply(view_of("with one thing"))
    assert button(page, "Say so") is say_so and not say_so.busy


def test_what_is_told_meanwhile_is_no_answer_to_the_press() -> None:
    page, _, _ = page_on()
    button(page, "Say so").click()
    page.apply(view_of("with several things"))
    assert page.hard.press.busy


def test_a_press_that_nobody_takes_says_so_and_is_set_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    page, _, _ = page_on(height=300)
    acts = pressed(page)
    button(page, "Say so").click()
    trouble = row_of(page, ROWS[1]).trouble
    until(trouble.isVisible)
    pump()
    assert trouble.text() == as_said(NOT_TAKEN) and in_sight(trouble, page)
    button(page, "Say so").click()
    assert len(acts) == 2 and not trouble.isVisible()


# -- whether somebody is there ------------------------------------------------------


def test_the_camera_is_off_and_it_is_said_what_it_would_do() -> None:
    page, _, heard = page_on("nothing yet")
    row = row_of(page, ROWS[2])
    assert not control_of(page, ROWS[2]).isChecked()
    for said in ("opens for two or three seconds", "twice an hour", "no picture is kept", "macOS will ask you first."):
        assert said in row.help.text().replace("\u00a0", " ")
    control_of(page, ROWS[2]).click()
    assert heard == [{"change": {"look_if_there": True}}]


def test_that_macos_forbids_it_is_a_trouble_only_for_whoever_wants_it() -> None:
    page, _, _ = page_on("the camera is forbidden")
    acts = pressed(page)
    row = row_of(page, ROWS[2])
    assert row.help.text().endswith("macOS doesn’t let Cortex use the camera.") and not row.trouble.isVisible()
    control_of(page, ROWS[2]).click()
    pump()
    assert row.trouble.text() == "macOS doesn’t let Cortex use the camera."
    assert "doesn’t let" not in row.help.text(), "it is said once"
    button(page, "Open System Settings").click()
    assert acts == ["camera access"]
    page.apply(view_of("with one thing"))
    pump()
    assert not row.trouble.isVisible() and not any(
        one.words == "Open System Settings" for one in page.findChildren(Button) if one.isVisible()
    )


def test_without_a_camera_there_is_no_switch() -> None:
    page, _, _ = page_on("no camera")
    assert row_of(page, ROWS[2]).help.text() == "This Mac has no camera."
    assert not page.there.switch.isVisible() and page.there.switch not in chain(page.window())
    page.apply(view_of("with one thing"))
    pump()
    assert page.there.switch.isVisible(), "somebody has connected one"


def test_which_camera_is_asked_once_it_may_look_and_there_is_a_choice() -> None:
    page, store, heard = page_on("two cameras")
    assert "Camera" not in rows_of(page)
    store.hear({"settings": {"look_if_there": True}})
    pump()
    which = control_of(page, "Camera")
    assert which.button.words == "MacBook Pro Camera"
    which.button.click()
    assert [spoken(one) for one in which.choices] == [
        "MacBook Pro Camera, chosen", "Studio Display Camera", "Never mind",
    ]
    which.choices[1].click()
    assert heard[-1] == {"change": {"camera": "desk"}} and which.button.words == "Studio Display Camera"
    page.apply(view_of("with one thing"))
    pump()
    assert "Camera" not in rows_of(page), "the other one was unplugged"


def test_a_camera_that_was_left_at_the_desk_is_not_the_one_it_looks_with() -> None:
    page, _, _ = page_on("two cameras", look_if_there=True, camera="at the office")
    assert control_of(page, "Camera").button.words == "MacBook Pro Camera"


def test_a_mac_without_a_camera_of_its_own_has_none_until_somebody_chooses() -> None:
    page, _, heard = page_on("a camera to be chosen", look_if_there=True)
    which = control_of(page, "Camera")
    assert which.button.words == "Choose one"
    which.button.click()
    assert [spoken(one) for one in which.choices] == ["Studio Display Camera", "Never mind"]
    which.choices[0].click()
    assert heard == [{"change": {"camera": "desk"}}]


def test_an_open_question_stays_open_while_the_page_is_told_anew() -> None:
    page, _, _ = page_on("two cameras", look_if_there=True)
    control_of(page, "Camera").button.click()
    page.apply(view_of("two cameras", rev=2, title="With several things in the last minutes."))
    assert control_of(page, "Camera").is_open


# -- forgetting -------------------------------------------------------------------------


def test_it_asks_before_it_forgets_and_only_the_answer_is_red() -> None:
    page, _, _ = page_on()
    acts = pressed(page)
    ask = page.forget.ask
    assert ask.button.kind == "plain" and not page.forget.meaning.isVisible()
    ask.button.click()
    pump()
    assert page.forget.meaning.text().endswith("The days themselves stay.")
    assert [(one.words, one.kind) for one in ask.choices] == [("Forget it", "stop"), ("Never mind", "plain")]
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
    store, _ = running(look_if_there=True)
    page = FocusPage(store)
    page.apply(view_of("two cameras"))
    window = opened(framed("focus", page, store))
    assert_at_rest(window)
    with counted() as count:
        page.apply(view_of("two cameras", rev=2))
        store.hear({"settings": {"look_if_there": True}})
        pump()
    assert (count.paints, count.layouts) == (0, 0), count.who


def test_the_whole_way_can_be_gone_by_keyboard() -> None:
    page, _, _ = page_on("two cameras", look_if_there=True)
    assert [spoken(one) for one in chain(page.window())] == [
        "Estimate focus and strain", "It is hard going, Say so", "Look whether I am there",
        "Camera, MacBook Pro Camera", "Forget what it knows",
    ]
    acts = pressed(page)
    for key in (Qt.Key.Key_Tab, Qt.Key.Key_Tab, Qt.Key.Key_Return):
        QTest.keyClick(page.window().focusWidget() or page.window(), key)
    assert acts == [SaidAct(word="hard")]
