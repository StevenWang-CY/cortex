"""One request at the keyboard, at the mouse, by ear, and against the clock."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QExposeEvent, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.scripts.desktop_scenes.claude import WORDS, answer, preview
from cortex.tests.support.desktop import assert_at_rest, place, pump, until
from cortex.tests.unit.desktop.listening import everything_read_out
from cortex.tests.unit.desktop.request_desk import LEFT, NONE, Desk, anew

# -- nobody sends what nobody has read --------------------------------------


@pytest.mark.parametrize("clicks", ["twice", "three times", "again as soon as it is there"])
def test_quick_clicks_on_show_it_send_nothing(clicks: str) -> None:
    """The button to send comes to stand under the pointer. Here Cortex answers at once, between
    two clicks, and Qt makes a double click out of them as it does on a Mac."""

    desk = Desk()
    desk.view.preview_requested.connect(lambda _: desk.view.apply_preview(preview(name="b")))
    desk.view.choosing.changed.emit()
    pump()
    button = desk.view.acts.show_it
    at = button.mapTo(desk.window, button.rect().center())
    below = desk.window.windowHandle()
    if clicks == "again as soon as it is there":
        QTest.mouseClick(below, LEFT, NONE, at)
        pump()
        QTest.mouseClick(below, LEFT, NONE, at, 600)
    else:
        QTest.mouseDClick(below, LEFT, NONE, at)
    if clicks == "three times":
        QTest.mouseClick(below, LEFT, NONE, at)
    pump()
    assert desk.view.acts.send.isVisible()
    assert place(desk.view.acts.send, desk.window).contains(at), "or this would prove nothing"
    assert "send" not in desk.deeds and desk.phase == "reading"
    desk.later += Asking.UNREAD_MS
    QTest.mouseClick(below, LEFT, NONE, at, 600)
    assert desk.deeds[-1] == "send"


# -- the keyboard -----------------------------------------------------------


def test_return_pressed_twice_sends_nothing_and_leads_nowhere(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever has just asked to read it has not read it yet."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk = Desk()
    desk.reads(preview(seconds=-1))
    desk.view.acts.show_it.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(desk.view.acts.show_it, Qt.Key.Key_Return)
    assert desk.window.focusWidget() is desk.view.acts.show_it, "until there is something else to press"
    desk.view.apply_preview(preview(name="b"))
    pump()
    at = desk.window.focusWidget()
    assert at is desk.view.acts.back and ring_of(at).around is at
    for _ in range(2):
        QTest.keyClick(at, Qt.Key.Key_Return)
    pump()
    assert "send" not in desk.deeds and desk.phase == "reading"


def test_change_what_goes_pressed_twice_does_not_leave_it_altogether(monkeypatch: pytest.MonkeyPatch) -> None:
    """It is the same button, and has just become the way out of the next page."""

    desk = Desk()
    desk.reads()
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    back = desk.view.acts.back
    back.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(3):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    assert back.words == "Back" and desk.view.is_open


def test_after_the_answer_the_keyboard_is_on_done() -> None:
    desk = Desk()
    desk.reads()
    desk.view.acts.send.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(desk.view.acts.send, Qt.Key.Key_Return)
    desk.view.apply_confirmation(answer())
    pump()
    back = desk.view.acts.back
    assert desk.window.focusWidget() is back and back.words == "Done" and ring_of(back).around is back


def test_when_its_time_is_over_the_keyboard_is_not_where_the_button_was() -> None:
    desk = Desk()
    desk.reads(preview(seconds=60))
    desk.view.acts.send.setFocus(Qt.FocusReason.TabFocusReason)
    desk.later += 60_000
    desk.view._tell_time()
    pump()
    assert desk.window.focusWidget() is desk.view.acts.back


def test_it_takes_the_keyboard_from_nobody() -> None:
    desk, elsewhere = Desk(), QLineEdit()
    elsewhere.setParent(desk.window)
    elsewhere.show()
    desk.view.begin()
    elsewhere.setFocus()
    desk.view.apply_preview(preview())
    pump()
    assert desk.window.focusWidget() is elsewhere


def test_escape_goes_one_step_back_at_a_time() -> None:
    desk = Desk()
    desk.reads()

    def escape() -> None:
        QTest.keyClick(desk.window.focusWidget() or desk.view, Qt.Key.Key_Escape)
        pump()

    desk.view.acts.back.setFocus()
    escape()
    assert desk.deeds == ["prepare", "give back"] and desk.phase == "choosing"
    assert desk.view.is_open and desk.window.isVisible(), "from reading to choosing"
    escape()
    assert not desk.view.is_open and desk.window.isVisible(), "and from there out of it"


def test_no_other_key_leads_away_from_what_somebody_reads() -> None:
    desk = Desk()
    desk.reads()
    for key in (Qt.Key.Key_A, Qt.Key.Key_Down, Qt.Key.Key_Backspace, Qt.Key.Key_F5):
        QTest.keyClick(desk.view.acts.back, key)
    pump()
    assert desk.phase == "reading" and desk.deeds == ["prepare"]


def test_one_step_back_is_one_step_also_while_the_next_one_is_prepared() -> None:
    desk = Desk()
    desk.reads(preview(seconds=60))
    desk.later += 60_000
    desk.view._tell_time()
    desk.press(desk.view.acts.show_it)
    assert desk.phase == "preparing" and desk.view.acts.back.words == "Change what goes"
    desk.press(desk.view.acts.back)
    assert desk.view.is_open and "Nothing goes yet." in desk.words
    desk.press(desk.view.acts.show_it)
    assert desk.view.acts.back.words == "Back"
    desk.press(desk.view.acts.back)
    assert not desk.view.is_open


def test_escape_does_not_pretend_to_call_back_what_has_gone() -> None:
    desk = Desk()
    desk.sends()
    QTest.keyClick(desk.view.acts.send, Qt.Key.Key_Escape)
    assert desk.phase == "sending" and desk.view.is_open


# -- for those who listen ---------------------------------------------------


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    return everything_read_out(monkeypatch)


def test_whoever_comes_to_choose_hears_that_nothing_goes_yet(heard: list[str]) -> None:
    """At the beginning, and each time they come back to it."""

    choose = (
        "Nothing goes yet. Choose what may go to Claude. Then you see the request, word for word, and"
        " it goes if you send it."
    )
    desk = Desk(chosen=())
    desk.view.begin()
    assert heard == [choose]
    desk.view.choosing.switches["noticed"].click()
    assert len(heard) == 1
    desk.press(desk.view.acts.show_it)
    desk.view.apply_preview(preview(seconds=600, kinds=("noticed",)))
    heard.clear()
    desk.press(desk.view.acts.back)
    assert heard == [choose]
    desk.press(desk.view.acts.show_it)
    desk.view.apply_preview(preview(seconds=-1, kinds=("noticed",), name="b"))
    desk.press(desk.view.acts.show_it)
    heard.clear()
    desk.press(desk.view.acts.back)
    assert heard == [choose], "also while the next one is prepared"


def test_what_comes_is_read_out_once_and_in_its_order(heard: list[str]) -> None:
    desk = Desk()
    desk.reads(preview(seconds=600))
    assert heard == ["This is what Claude would get."], "nobody is hurried"
    heard.clear()
    desk.press(desk.view.acts.send)
    assert heard == ["This is on its way to Claude."]
    heard.clear()
    desk.view.apply_confirmation(answer())
    desk.view.apply_error({"operation": "cancel", "message": "It is about something else."})
    assert heard == [
        "Claude has answered. This is what came back. Nothing on this Mac was changed by it."
    ]


def test_whoever_listens_hears_what_is_new_and_that_the_time_runs_out(heard: list[str]) -> None:
    desk = anew(WORDS)
    assert "This is what Claude would get. The same words as before." in heard
    assert heard.count("Its time is over. Nothing was sent.") == 1
    heard.clear()
    for later in (145_000, 0, 50_000, 0):
        desk.later += later
        desk.view._tell_time()
    assert heard == ["Less than a minute is left to send it.", "A few seconds are left to send it."]


def test_why_nothing_came_of_it_is_read_out_with_the_reason(heard: list[str]) -> None:
    desk = Desk()
    desk.sends()
    heard.clear()
    desk.view.apply_error({"operation": "confirm", "message": "invalid_response"})
    [said] = heard
    assert said.startswith("It went, and nothing came of it. It came back unreadable")
    desk.press(desk.view.acts.back)
    heard.clear()
    desk.press(desk.view.acts.show_it)
    desk.view.apply_error({"operation": "preview", "message": "credentials_missing"})
    assert heard == ["Claude needs a key or a sign-in first."]


# -- time -------------------------------------------------------------------


def test_when_its_time_is_over_it_says_so_by_itself() -> None:
    desk = Desk()
    desk.view.begin()
    desk.view.apply_preview(preview(seconds=0.3))
    pump()
    assert desk.view.acts.send.isVisible() and desk.note == "A few seconds are left to send it."
    until(lambda: desk.view.acts.show_it.isVisible())
    pump()
    assert not desk.view.acts.send.isVisible() and "give back" in desk.deeds
    assert desk.note == "Its time is over. Nothing was sent."
    assert "<NOTICED>" in " ".join(desk.words), "it can still be read"


def test_nobody_is_hurried_and_no_seconds_are_counted() -> None:
    desk = Desk()
    desk.view.begin()
    desk.view.apply_preview(preview(seconds=600))
    pump()
    clock = desk.view._clock
    assert desk.note == "" and clock.isSingleShot() and 530_000 < clock.interval() <= 540_000
    desk.later = 541_000
    clock.timeout.emit()
    assert desk.note == "Less than a minute is left to send it." and 40_000 < clock.interval() <= 50_000


def test_a_window_that_nobody_sees_counts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its time goes on all the same."""

    desk = Desk()
    desk.reads(preview(seconds=60))
    below = desk.window.windowHandle()
    with monkeypatch.context() as macos:
        macos.setattr(type(below), "isExposed", lambda _: False)
        QApplication.sendEvent(below, QExposeEvent(QRegion()))
        pump()
        assert not desk.view._clock.isActive() and desk.phase == "reading"
    desk.later += 60_000
    QApplication.sendEvent(below, QExposeEvent(QRegion(0, 0, 9, 9)))
    pump()
    assert desk.phase == "over" and "give back" in desk.deeds


def test_nobody_waits_for_ever() -> None:
    desk = Desk()
    desk.view.begin()
    preparing, sending = desk.view._preparing, desk.view._sending
    assert preparing.on and preparing._lost.interval() == 12_000
    preparing.lost.emit()
    pump()
    assert desk.phase == "choosing" and "Cortex didn’t answer. Try again in a moment." in desk.words
    assert not preparing.on and desk.view.acts.show_it.isEnabled()
    desk.reads()
    assert not preparing.on and not sending.on
    desk.press(desk.view.acts.send)
    assert sending.on and sending._lost.interval() == 60_000, "Cortex itself may take three quarters of that"
    sending.lost.emit()
    pump()
    assert "Cortex can’t tell if it went." in desk.words, "it may still have gone"


def test_at_rest_nothing_moves_while_somebody_reads() -> None:
    desk = Desk()
    desk.reads()
    pump(20)
    assert_at_rest(desk.window)
