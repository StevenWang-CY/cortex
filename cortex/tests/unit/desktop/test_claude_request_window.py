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
from cortex.libs.schemas.views import RequestAct, RequestView
from cortex.scripts.desktop_scenes.claude import request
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
    """The window, and Cortex, which writes down what is pressed."""

    def __init__(self) -> None:
        self.pressed: list[tuple[str, str]] = []
        self.reads: list[str] = []
        self.store = Store()
        self.store.hear({"settings": {"claude": True}})
        self.window = RequestWindow(self.store)
        self.window.reads.connect(self.reads.append)
        self.page = self.window.request
        self.page.pressed.connect(self._write_down)
        self.later = 0
        clock = self.page.asking.clock
        self.page.asking.clock = lambda: clock() + self.later
        self._rev = 0

    def _write_down(self, act: RequestAct) -> None:
        self.pressed.append((act.act, act.about))

    def tell(self, state: str = "shown", about: str = "int_1", **changed: Any) -> RequestView:
        self._rev += 1
        view = request(state).model_copy(update={
            "rev": self._rev, "about": about, "id": f"ask_{self._rev}", **changed,
        })  # fmt: skip
        self.window.hear(view)
        pump()
        return view

    def sends(self) -> None:
        self.tell()
        self.later += Asking.UNREAD_MS
        self.page.send.click()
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
    assert desk.reads == ["int_1"] and desk.pressed == [], "Cortex has made it already"
    assert desk.window.windowTitle() == "A request to Claude"


def test_the_keyboard_is_at_the_way_out_and_the_same_key_once_more_leads_nowhere(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk.tell()
    leave = desk.page.leave
    assert desk.window.focusWidget() is leave and leave.words == "Close"
    QTest.keyClick(leave, Qt.Key.Key_Return)
    pump()
    assert desk.is_there and desk.pressed == []


@pytest.mark.parametrize("state", ["on its way", "it did not go", "too late", "put away"])
def test_it_does_not_come_for_what_somebody_has_put_away(desk: Desk, state: str) -> None:
    desk.tell(state)
    assert not desk.is_there and desk.reads == []


def test_from_the_dock_it_comes_back(desk: Desk) -> None:
    desk.tell()
    desk.window.showMinimized()
    pump()
    desk.tell()
    assert desk.window.isVisible() and not desk.window.isMinimized()


def test_what_somebody_asks_about_another_suggestion_takes_its_place(desk: Desk) -> None:
    desk.sends()
    desk.tell("it did not go")
    desk.tell(about="int_2")
    assert desk.pressed[-1] == ("close", "int_1") and desk.reads == ["int_1", "int_2"]
    assert desk.page.asking.view is not None and desk.page.asking.view.about == "int_2"
    desk.tell("put away", about="int_1")
    assert desk.is_there, "that is about the one before"
    desk.later += Asking.UNREAD_MS
    desk.page.send.click()
    assert desk.pressed[-1] == ("send", "int_2")


# -- it goes ----------------------------------------------------------------


@pytest.mark.parametrize("way", ["Close", "Escape", "the window itself"])
def test_whoever_closes_it_sends_nothing_and_the_card_is_back(desk: Desk, way: str) -> None:
    desk.tell()
    if way == "Close":
        QTest.mouseClick(desk.page.leave, Qt.MouseButton.LeftButton)
    elif way == "Escape":
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Escape)
    else:
        desk.window.close()
    pump()
    assert not desk.is_there and desk.reads == ["int_1", ""]
    assert desk.pressed == [("close", "int_1")]


def test_with_the_answer_on_the_card_it_is_gone(desk: Desk) -> None:
    desk.sends()
    assert desk.is_there
    desk.tell("put away")
    assert not desk.is_there and desk.reads == ["int_1", ""] and "close" not in dict(desk.pressed)


def test_an_answer_that_the_card_did_not_take_is_said_to_be_in_settings(desk: Desk) -> None:
    desk.sends()
    desk.tell(
        "it did not go", title="The suggestion is over.", text="The answer is in Settings, under Claude."
    )
    assert desk.is_there and "The answer is in Settings, under Claude." in desk.words


def test_whoever_closes_it_while_it_is_on_its_way_breaks_nothing_off(desk: Desk) -> None:
    """The answer goes to the card. If there is none, nothing comes back to say so: it is among
    what went."""

    desk.sends()
    assert desk.page.leave.isEnabled()
    desk.page.leave.click()
    pump()
    assert not desk.is_there and "close" not in dict(desk.pressed)
    desk.tell("it went for nothing")
    assert not desk.is_there and desk.pressed[-1] == ("close", "int_1"), "nobody reads it here"
    desk.tell("put away")
    desk.tell()
    assert desk.is_there and desk.page.asking.view is not None and desk.page.asking.view.phase == "shown"
    assert not desk.page.send.busy


def test_one_that_is_still_made_when_somebody_closes_it_is_closed_as_well(desk: Desk) -> None:
    desk.tell("being prepared")
    desk.window.close()
    assert desk.pressed == [("close", "int_1")]
    desk.tell("put away")
    assert not desk.is_there
    desk.tell()
    assert desk.is_there, "that one somebody has asked for since"


def test_when_cortex_stops_nothing_can_go_any_more(desk: Desk) -> None:
    desk.tell()
    desk.window.lose()
    pump()
    assert not desk.is_there and desk.reads == ["int_1", ""]


def test_when_cortex_stops_in_the_middle_of_sending_nobody_can_tell(desk: Desk) -> None:
    desk.sends()
    desk.window.lose()
    pump()
    assert desk.is_there and "Cortex can’t tell if it went." in desk.words
    desk.page.leave.click()
    pump()
    assert not desk.is_there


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
