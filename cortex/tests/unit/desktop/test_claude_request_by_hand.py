"""One request at the keyboard, at the mouse, by ear, and against the clock."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.scripts.desktop_scenes.claude import request
from cortex.tests.support.desktop import assert_at_rest, notice_the_wait, place, pump
from cortex.tests.unit.desktop.listening import everything_read_out
from cortex.tests.unit.desktop.request_desk import LEFT, NONE, Desk

WORDS = request("shown").words

# -- nobody sends what nobody has read --------------------------------------


@pytest.mark.parametrize("clicks", ["twice", "three times", "again as soon as it is there"])
def test_quick_clicks_on_show_it_anew_send_nothing(clicks: str) -> None:
    """The button to send comes to stand under the pointer. Here Cortex answers at once, between
    two clicks, and Qt makes a double click out of them as it does on a Mac."""

    desk = Desk()
    desk.reads("too late")

    def answer(act: object) -> None:
        if desk.acts[-1] == "show":
            desk.page.apply(desk.document(name="b"))

    desk.page.pressed.connect(answer)
    button = desk.page.again
    pump()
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
    assert desk.page.send.isVisible()
    assert place(desk.page.send, desk.window).contains(at), "or this would prove nothing"
    assert "send" not in desk.acts and desk.phase == "shown"
    desk.later += Asking.UNREAD_MS
    QTest.mouseClick(below, LEFT, NONE, at, 600)
    assert desk.acts[-1] == "send"


# -- the keyboard -----------------------------------------------------------


def test_return_pressed_twice_sends_nothing_and_leads_nowhere(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever has just asked to read it has not read it yet."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk = Desk()
    desk.reads("too late")
    again = desk.page.again
    again.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(again, Qt.Key.Key_Return)
    assert desk.window.focusWidget() is again, "until there is something else to press"
    desk.tell(name="b")
    at = desk.window.focusWidget()
    assert at is desk.page.leave and ring_of(at).around is at
    for _ in range(2):
        QTest.keyClick(at, Qt.Key.Key_Return)
    pump()
    assert "send" not in desk.acts and desk.phase == "shown"


def test_while_it_is_made_the_button_says_so_and_asks_for_no_other() -> None:
    desk = Desk()
    desk.reads("too late")
    desk.press(desk.page.again)
    notice_the_wait(desk.window)
    assert "One moment…" in desk.words and desk.page.again.busy
    desk.press(desk.page.again)
    assert desk.acts == ["show", "show"]
    desk.tell(name="b")
    assert "One moment…" not in desk.words and not desk.page.again.busy


def test_the_button_that_sends_says_that_it_waits_only_once_somebody_notices() -> None:
    """After the switch the request is another. It is there at once, and nothing flickers."""

    desk = Desk()
    desk.reads()
    desk.switches_the_code()
    send = desk.page.send
    assert not send.busy and "Send it once" in desk.words
    desk.page._waiting.notice()
    notice_the_wait(desk.window)
    assert send.busy and "One moment…" in desk.words and send.isVisible()
    desk.tell(name="b")
    assert not send.busy and "Send it once" in desk.words


@pytest.mark.parametrize("then", ["it went for nothing", "too late"])
def test_when_the_button_goes_the_keyboard_is_at_the_way_back(then: str) -> None:
    desk = Desk()
    desk.reads()
    desk.page.send.setFocus(Qt.FocusReason.TabFocusReason)
    if then == "it went for nothing":
        QTest.keyClick(desk.page.send, Qt.Key.Key_Return)
        desk.tell("on its way")
    desk.tell(then)
    leave = desk.page.leave
    assert desk.window.focusWidget() is leave and ring_of(leave).around is leave


def test_it_takes_the_keyboard_from_nobody() -> None:
    desk, elsewhere = Desk(), QLineEdit()
    elsewhere.setParent(desk.window)
    elsewhere.show()
    desk.page.show_one()
    elsewhere.setFocus()
    desk.tell()
    assert desk.window.focusWidget() is elsewhere


def test_escape_leads_out_of_it_and_only_then_out_of_the_window() -> None:
    desk = Desk()
    desk.reads()
    desk.page.leave.setFocus()
    QTest.keyClick(desk.page.leave, Qt.Key.Key_Escape)
    pump()
    assert desk.acts == ["show", "close"] and not desk.page.is_open
    assert desk.window.isVisible()


def test_no_other_key_leads_away_from_what_somebody_reads() -> None:
    desk = Desk()
    desk.reads()
    for key in (Qt.Key.Key_A, Qt.Key.Key_Down, Qt.Key.Key_Backspace, Qt.Key.Key_F5):
        QTest.keyClick(desk.page.leave, key)
    pump()
    assert desk.phase == "shown" and desk.acts == ["show"]


def test_escape_does_not_pretend_to_call_back_what_has_gone() -> None:
    desk = Desk()
    desk.sends()
    assert not desk.page.leave.isEnabled()
    QTest.keyClick(desk.page.send, Qt.Key.Key_Escape)
    assert desk.phase == "sending" and desk.page.is_open and "close" not in desk.acts


# -- for those who listen ---------------------------------------------------


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    return everything_read_out(monkeypatch)


def test_what_comes_is_read_out_once_and_in_its_order(heard: list[str]) -> None:
    desk = Desk()
    desk.reads()
    [said] = heard
    assert said == (
        "This is what Claude would get. Claude may have something better for the error on the card. If"
        " so, that comes on the card instead."
    ), "the words are there to be read"
    heard.clear()
    desk.press(desk.page.send)
    desk.tell("on its way")
    assert heard == ["This is on its way to Claude."]
    heard.clear()
    desk.tell("it went for nothing")
    desk.page.apply(desk.document("on its way").model_copy(update={"rev": 1}))
    assert heard == ["It went, and nothing came of it. Claude knows nothing that would help more."]


def test_whoever_listens_hears_what_the_switch_has_brought_and_that_the_time_is_over(
    heard: list[str],
) -> None:
    desk = Desk()
    desk.reads()
    heard.clear()
    desk.tell("with a secret in it", "b")
    [said] = heard
    assert said.endswith("One secret was taken out.")
    heard.clear()
    for _ in range(2):
        desk.tell("too late", "b")
    [said] = heard
    assert said.endswith("Its time is over. Nothing was sent.")


# -- time -------------------------------------------------------------------


def test_nobody_waits_for_ever() -> None:
    desk = Desk()
    desk.page.show_one()
    waiting = desk.page._waiting
    assert waiting.on and waiting._lost.interval() == 5_000
    waiting.give_up()
    pump()
    assert "Cortex didn’t answer. Try again in a moment." in desk.words and not waiting.on
    desk.press(desk.page.again)
    assert waiting.on
    desk.tell("being prepared")
    assert not waiting.on, "it is at work, and says so itself when it cannot go on"
    desk.tell()
    desk.later += Asking.UNREAD_MS
    desk.press(desk.page.send)
    assert waiting.on
    desk.tell("on its way")
    assert not waiting.on


def test_if_cortex_never_says_that_it_goes_nobody_can_tell_if_it_did() -> None:
    desk = Desk()
    desk.reads()
    desk.press(desk.page.send)
    desk.page._waiting.give_up()
    pump()
    assert "Cortex can’t tell if it went." in desk.words
    assert WORDS.split("\n")[1] in " ".join(desk.words)


def test_at_rest_nothing_moves_while_somebody_reads() -> None:
    desk = Desk()
    desk.reads()
    pump(20)
    assert_at_rest(desk.window)
    assert not desk.page._waiting.on
