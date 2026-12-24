"""One request at the keyboard, at the mouse, by ear, and against the clock."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.scripts.desktop_scenes.claude import of_their_own
from cortex.tests.support.desktop import assert_at_rest, notice_the_wait, place, pump
from cortex.tests.unit.desktop.listening import everything_read_out
from cortex.tests.unit.desktop.request_desk import LEFT, NONE, Desk

WORDS = of_their_own("shown").words

# -- nobody sends what nobody has read --------------------------------------


@pytest.mark.parametrize("clicks", ["twice", "three times", "again as soon as it is there"])
def test_quick_clicks_on_show_it_anew_send_nothing(clicks: str) -> None:
    """The button to send comes to stand under the pointer. Here Cortex answers at once, between
    two clicks, and Qt makes a double click out of them as it does on a Mac."""

    desk = Desk()
    desk.reads("too late")
    desk.page.wanted.connect(lambda _: desk.page.apply(desk.document(name="b")))
    button = desk.page.acts.again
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
    assert desk.page.acts.send.isVisible()
    assert place(desk.page.acts.send, desk.window).contains(at), "or this would prove nothing"
    assert "sent" not in desk.deeds and desk.phase == "shown"
    desk.later += Asking.UNREAD_MS
    QTest.mouseClick(below, LEFT, NONE, at, 600)
    assert desk.deeds[-1] == "sent"


# -- the keyboard -----------------------------------------------------------


def test_return_pressed_twice_sends_nothing_and_leads_nowhere(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever has just asked to read it has not read it yet."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk = Desk()
    desk.reads("too late")
    again = desk.page.acts.again
    again.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(again, Qt.Key.Key_Return)
    assert desk.window.focusWidget() is again, "until there is something else to press"
    desk.tell(name="b")
    at = desk.window.focusWidget()
    assert at is desk.page.acts.leave and ring_of(at).around is at
    for _ in range(2):
        QTest.keyClick(at, Qt.Key.Key_Return)
    pump()
    assert "sent" not in desk.deeds and desk.phase == "shown"


def test_while_it_is_made_the_button_says_so_and_asks_for_no_other() -> None:
    desk = Desk()
    desk.reads("too late")
    desk.press(desk.page.acts.again)
    notice_the_wait(desk.window)
    assert "One moment…" in desk.words and desk.page.acts.again.busy
    desk.press(desk.page.acts.again)
    assert desk.deeds == ["wanted", "wanted"]
    desk.tell(name="b")
    assert "One moment…" not in desk.words and not desk.page.acts.again.busy


def test_the_button_that_sends_says_that_it_waits_only_once_somebody_notices() -> None:
    """With each switch the request is another. It is there at once, and nothing flickers."""

    desk = Desk()
    desk.reads()
    desk.press(desk.page.reading.along.change)
    QTest.mouseClick(desk.page.reading.along.switches["user_goal"], LEFT)
    send = desk.page.acts.send
    assert not send.busy and "Send it once" in desk.words
    desk.page._waiting.notice()
    notice_the_wait(desk.window)
    assert send.busy and "One moment…" in desk.words and send.isVisible()
    desk.tell(name="b")
    assert not send.busy and "Send it once" in desk.words


def test_after_the_answer_the_keyboard_is_at_the_way_back() -> None:
    desk = Desk()
    desk.reads()
    desk.page.acts.send.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(desk.page.acts.send, Qt.Key.Key_Return)
    desk.tell("on its way")
    desk.tell("answered")
    leave = desk.page.acts.leave
    assert desk.window.focusWidget() is leave and ring_of(leave).around is leave


def test_when_its_time_is_over_the_keyboard_is_not_where_the_button_was() -> None:
    desk = Desk()
    desk.reads()
    desk.page.acts.send.setFocus(Qt.FocusReason.TabFocusReason)
    desk.tell("too late")
    assert desk.window.focusWidget() is desk.page.acts.leave


def test_when_the_list_is_folded_up_the_keyboard_is_at_what_folds_it() -> None:
    """Also if it was in the list: others may look on from one moment to the next."""

    desk = Desk()
    desk.reads()
    along = desk.page.reading.along
    desk.press(along.change)
    along.note.line.setFocus()
    along.unfold(False)
    pump()
    assert desk.window.focusWidget() is along.change


def test_it_takes_the_keyboard_from_nobody() -> None:
    desk, elsewhere = Desk(), QLineEdit()
    elsewhere.setParent(desk.window)
    elsewhere.show()
    desk.page.begin(desk.kinds)
    elsewhere.setFocus()
    desk.tell()
    assert desk.window.focusWidget() is elsewhere


def test_whoever_writes_a_note_goes_on_writing_while_the_request_is_made() -> None:
    desk = Desk()
    desk.reads()
    along = desk.page.reading.along
    note = along.note
    desk.press(along.change)
    note.line.setFocus()
    QTest.keyClicks(note.line, "why")
    along._typing.timeout.emit()
    desk.tell("being prepared", "b")
    QTest.keyClicks(note.line, " here")
    desk.tell(name="b")
    assert desk.window.focusWidget() is note.line and note.text == "why here"
    along._typing.timeout.emit()
    assert [letter["extra_context"] for name, letter in desk.said if name == "wanted"] == ["", "why", "why here"]


def test_escape_leads_out_of_it_and_only_then_out_of_the_window() -> None:
    desk = Desk()
    desk.reads()
    desk.page.acts.leave.setFocus()
    QTest.keyClick(desk.page.acts.leave, Qt.Key.Key_Escape)
    pump()
    assert desk.deeds == ["wanted", "closed"] and not desk.page.is_open
    assert desk.window.isVisible()


def test_no_other_key_leads_away_from_what_somebody_reads() -> None:
    desk = Desk()
    desk.reads()
    for key in (Qt.Key.Key_A, Qt.Key.Key_Down, Qt.Key.Key_Backspace, Qt.Key.Key_F5):
        QTest.keyClick(desk.page.acts.leave, key)
    pump()
    assert desk.phase == "shown" and desk.deeds == ["wanted"]


def test_escape_does_not_pretend_to_call_back_what_has_gone() -> None:
    desk = Desk()
    desk.sends()
    assert not desk.page.acts.leave.isEnabled()
    QTest.keyClick(desk.page.acts.send, Qt.Key.Key_Escape)
    assert desk.phase == "sending" and desk.page.is_open and "closed" not in desk.deeds


# -- for those who listen ---------------------------------------------------


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    return everything_read_out(monkeypatch)


def test_what_comes_is_read_out_once_and_in_its_order(heard: list[str]) -> None:
    desk = Desk()
    desk.reads()
    assert heard == ["This is what Claude would get."], "the words are there to be read"
    heard.clear()
    desk.press(desk.page.acts.send)
    desk.tell("on its way")
    [said] = heard
    assert said.startswith("This is on its way to Claude. Every word about you and your work.")
    heard.clear()
    desk.tell("answered")
    desk.page.apply(desk.document("answered").model_copy(update={"rev": 1}))
    assert heard == [
        "Claude has answered. This is what came back. Nothing on this Mac was changed by it."
    ]


def test_whoever_listens_hears_what_is_new_and_that_the_time_runs_out(heard: list[str]) -> None:
    desk = Desk()
    desk.reads()
    desk.tell("too late")
    desk.press(desk.page.acts.again)
    assert heard == ["This is what Claude would get.", "Its time is over. Nothing was sent."]
    heard.clear()
    desk.tell(name="b")
    assert heard == ["This is what Claude would get. The same words as before."]
    heard.clear()
    for state in ("shown", "a minute is left", "a minute is left", "seconds are left"):
        desk.tell(state, "b")
    assert heard == ["Less than a minute is left to send it.", "A few seconds are left to send it."]


def test_why_nothing_came_of_it_is_read_out_with_the_reason(heard: list[str]) -> None:
    desk = Desk()
    desk.sends()
    heard.clear()
    desk.tell("it went for nothing")
    [said] = heard
    assert said.startswith("It went, and nothing came of it. The key was not accepted.")
    desk.press(desk.page.acts.leave)
    heard.clear()
    desk.reads("nothing to read", "b")
    assert heard == [
        "There is nothing to read. Cortex is paused, so it does not know what is in front of you."
    ]


# -- time -------------------------------------------------------------------


def test_nobody_waits_for_ever() -> None:
    """Five seconds for a sign that Cortex has begun, and then as long as such a thing can take."""

    desk = Desk()
    desk.page.begin(desk.kinds)
    waiting, silence = desk.page._waiting, desk.page._silence
    assert waiting.on and silence.isActive() and silence.interval() == Waiting.LOST_MS == 5_000
    silence.timeout.emit()
    pump()
    assert "Cortex didn’t answer. Try again in a moment." in desk.words and not waiting.on
    desk.press(desk.page.acts.again)
    desk.tell("being prepared")
    assert waiting.on and not silence.isActive() and waiting._lost.interval() == 60_000
    desk.tell()
    assert not waiting.on
    desk.later += Asking.UNREAD_MS
    desk.press(desk.page.acts.send)
    assert waiting.on and silence.isActive()
    desk.tell("on its way")
    assert waiting.on and not silence.isActive()
    waiting.give_up()
    pump()
    assert "Cortex can’t tell if it went." in desk.words, "it may still have gone"
    assert WORDS.split("\n")[1] in " ".join(desk.words)


def test_each_question_has_its_own_time() -> None:
    """Somebody presses one switch after the other, and Cortex is asked for one at a time."""

    desk = Desk()
    desk.reads()
    desk.press(desk.page.reading.along.change)
    switches = desk.page.reading.along.switches
    QTest.mouseClick(switches["user_goal"], LEFT)
    QTest.mouseClick(switches["editor_content"], LEFT)
    desk.tell(name="b")
    assert desk.deeds.count("wanted") == 3 and desk.page._silence.isActive() and desk.page._waiting.on


def test_at_rest_nothing_moves_while_somebody_reads() -> None:
    desk = Desk()
    desk.reads()
    pump(20)
    assert_at_rest(desk.window)
    assert not desk.page._silence.isActive() and not desk.page._waiting.on
