"""The window in which somebody reads what Claude would get about the suggestion on the card."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.window import LEAST, SIZE, RequestWindow
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.settings import Chosen, SettingsAct
from cortex.libs.schemas.views import RequestView
from cortex.scripts.desktop_scenes.claude import KINDS, request
from cortex.tests.support.desktop import (
    assert_all_named,
    assert_at_rest,
    assert_nothing_clipped,
    assert_order_follows_the_page,
    pump,
    shown,
)
from cortex.tests.support.reading import read


class Desk:
    """The window, and Cortex, which writes down what it is asked."""

    def __init__(self) -> None:
        self.said: list[tuple[str, Any]] = []
        self.reads: list[str] = []
        self.sent: list[dict[str, Any]] = []
        self.store = Store(send=self.sent.append)
        self.store.hear({"settings": {"claude": True, "claude_kinds": dict(KINDS)}})
        self.window = RequestWindow(self.store)
        self.window.reads.connect(self.reads.append)
        self.page = self.window.request
        for name in ("wanted", "sent", "agreed", "closed"):
            getattr(self.page, name).connect(lambda what, name=name: self.said.append((name, what)))
        self.later = 0
        clock = self.page.asking.clock
        self.page.asking.clock = lambda: clock() + self.later
        self._rev = 0

    def document(self, state: str = "shown", name: str = "a", **changed: Any) -> RequestView:
        self._rev += 1
        return request(state, rev=self._rev, id=f"ctx_{name * 40}", **changed)

    def tell(self, state: str = "shown", name: str = "a", **changed: Any) -> RequestView:
        view = self.document(state, name, **changed)
        self.window.hear(view)
        pump()
        return view

    def sends(self) -> None:
        self.tell()
        self.later += Asking.UNREAD_MS
        self.page.acts.send.click()
        self.tell("on its way")

    @property
    def is_there(self) -> bool:
        return self.window.isVisible()

    @property
    def words(self) -> list[str]:
        return [one.words for one in read(self.window)]


@pytest.fixture
def desk() -> Desk:
    return Desk()


# -- it comes ---------------------------------------------------------------


def test_it_comes_to_the_front_with_the_request(desk: Desk) -> None:
    """Somebody has pressed "Ask Claude", here, in the browser or in the editor."""

    elsewhere = shown(QWidget())
    assert elsewhere.isActiveWindow() and not desk.is_there
    desk.tell("being prepared")
    assert desk.is_there and desk.window.isActiveWindow() and "One moment." in desk.words
    desk.tell()
    assert "This is what Claude would get." in desk.words and "Send it once" in desk.words
    assert desk.reads == ["int_1"] and desk.said == [], "Cortex has made it already"
    assert desk.window.windowTitle() == "A request to Claude"


def test_the_keyboard_is_at_the_way_out_and_the_same_key_once_more_leads_nowhere(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk.tell()
    leave = desk.page.acts.leave
    assert desk.window.focusWidget() is leave and leave.words == "Close"
    QTest.keyClick(leave, Qt.Key.Key_Return)
    pump()
    assert desk.is_there and desk.said == []


@pytest.mark.parametrize("state", ["on its way", "answered too late for the card", "it did not go", "too late", "put away"])
def test_it_does_not_come_for_what_somebody_has_put_away(desk: Desk, state: str) -> None:
    desk.tell(state)
    assert not desk.is_there and desk.reads == []


def test_from_the_dock_it_comes_back(desk: Desk) -> None:
    desk.tell()
    desk.window.showMinimized()
    pump()
    desk.tell(name="b")
    assert desk.window.isVisible() and not desk.window.isMinimized()


def test_what_somebody_asks_about_another_suggestion_takes_its_place(desk: Desk) -> None:
    desk.sends()
    desk.tell("answered too late for the card")
    desk.tell(name="b", about="int_2")
    assert desk.said[-1] == ("closed", f"ctx_{'a' * 40}") and desk.reads == ["int_1", "int_2"]
    assert desk.page.asking.view is not None and desk.page.asking.view.about == "int_2"
    desk.page.reading.along.change.click()
    desk.page.reading.along.switches["user_goal"].click()
    assert desk.said[-1][1]["about"] == "int_2"


def test_what_somebody_lets_go_along_is_what_goes_along_with_the_next(desk: Desk) -> None:
    desk.tell()
    along = desk.page.reading.along
    assert along.choice.kinds == {kind for kind, on in KINDS.items() if on}
    along.change.click()
    along.switches["user_goal"].click()
    [letter] = desk.sent
    held = Chosen.model_validate(SettingsAct.model_validate(letter).change).claude_kinds
    assert held.model_dump() == letter["change"]["claude_kinds"] == {
        **dict.fromkeys(type(held).model_fields, False), **KINDS, "user_goal": False
    }
    desk.store.hear({"settings": {"claude": True, "claude_kinds": held.model_dump()}})
    assert desk.store.asked("claude_kinds") is None, "Cortex has said the same"
    desk.tell(name="b")
    desk.window.close()
    desk.tell(name="c")
    assert "user_goal" not in along.choice.kinds


# -- it goes ----------------------------------------------------------------


@pytest.mark.parametrize("way", ["Close", "Escape", "the window itself"])
def test_whoever_closes_it_sends_nothing_and_the_card_is_back(desk: Desk, way: str) -> None:
    desk.tell()
    if way == "Close":
        desk.later += Asking.UNREAD_MS
        QTest.mouseClick(desk.page.acts.leave, Qt.MouseButton.LeftButton)
    elif way == "Escape":
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Escape)
    else:
        desk.window.close()
    pump()
    assert not desk.is_there and desk.reads == ["int_1", ""]
    assert desk.said == [("closed", f"ctx_{'a' * 40}")]


def test_with_the_answer_on_the_card_it_is_gone(desk: Desk) -> None:
    desk.sends()
    assert desk.is_there
    desk.tell("put away")
    assert not desk.is_there and desk.reads == ["int_1", ""] and "closed" not in dict(desk.said)


def test_an_answer_that_the_card_did_not_take_stays_here(desk: Desk) -> None:
    desk.sends()
    desk.tell("answered too late for the card")
    said = " ".join(desk.words)
    assert desk.is_there and "The suggestion it was about is over by now." in said
    assert "HEADER did not match this line." in said


def test_whoever_closes_it_while_it_is_on_its_way_breaks_nothing_off(desk: Desk) -> None:
    """The answer goes to the card. If there is none, nothing comes back to say so: it is among
    what went."""

    desk.sends()
    assert desk.page.acts.leave.isEnabled()
    desk.page.acts.leave.click()
    pump()
    assert not desk.is_there and "closed" not in dict(desk.said)
    desk.tell("it went for nothing")
    assert not desk.is_there and desk.said[-1] == ("closed", f"ctx_{'a' * 40}")
    desk.tell(name="b")
    assert desk.is_there and desk.page.asking.view is not None and desk.page.asking.view.phase == "shown"


def test_one_that_is_still_made_when_somebody_closes_it_does_not_come_back(desk: Desk) -> None:
    """The same document comes twice: by itself, and as the answer over HTTP."""

    desk.tell()
    desk.page.reading.along.change.click()
    desk.page.reading.along.switches["user_goal"].click()
    desk.window.close()
    late = desk.tell(name="b")
    desk.window.hear(late)
    pump()
    assert not desk.is_there and desk.said[-1] == ("closed", late.id)
    desk.tell("put away", "b")
    desk.tell(name="c")
    assert desk.is_there, "that one somebody has asked for since"


def test_when_cortex_stops_nothing_can_go_any_more(desk: Desk) -> None:
    desk.tell()
    desk.window.lose()
    pump()
    assert not desk.is_there and desk.reads == ["int_1", ""]


def test_when_cortex_stops_in_the_middle_of_sending_nobody_can_tell(desk: Desk) -> None:
    desk.sends()
    desk.window.lose()
    desk.page.apply_silence("Cortex didn’t answer. Try again in a moment.")
    pump()
    assert desk.is_there and "Cortex can’t tell if it went." in desk.words


# -- as every other window --------------------------------------------------


@pytest.mark.parametrize("size", [LEAST, SIZE, (1400, 1000)])
@pytest.mark.parametrize("state", ["being prepared", "long", "through Amazon", "it went for nothing"])
def test_it_holds_at_every_size(desk: Desk, state: str, size: tuple[int, int]) -> None:
    desk.tell("being prepared")
    desk.window.resize(*size)
    desk.tell(state)
    pump(8)
    assert_nothing_clipped(desk.window)
    assert_all_named(desk.window)
    assert_order_follows_the_page(desk.window)
    assert_at_rest(desk.window)
