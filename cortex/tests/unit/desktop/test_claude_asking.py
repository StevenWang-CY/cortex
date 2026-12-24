"""One request as a window knows it. Nothing can be sent that is not on the screen."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.apps.desktop_shell.views.claude.asking import ANEW, SILENT, Asking
from cortex.libs.schemas.views import RequestAct, RequestView
from cortex.scripts.desktop_scenes.claude import request


class Desk:
    """Somebody at a window, and Cortex, which answers when a test says so."""

    def __init__(self, about: str = "int_1") -> None:
        self.pressed: list[tuple[str, str, str]] = []
        self.time = 1_000_000
        self.asking = Asking(self._press, lambda: self.time, about)
        self.rev = 0

    def _press(self, act: RequestAct) -> None:
        self.pressed.append((act.act, act.about, act.id))

    def document(self, state: str = "shown", name: str = "a", **changed: Any) -> RequestView:
        self.rev += 1
        view = request(state)
        ours = {"about": self.asking.about, "rev": self.rev, "id": view.id and f"ask_{name}"}
        return view.model_copy(update={**ours, **changed})

    def hears(self, state: str = "shown", name: str = "a", **changed: Any) -> bool:
        return self.asking.hear(self.document(state, name, **changed))

    def reads(self, state: str = "shown", name: str = "a") -> None:
        """They have asked for it, have it before them, and have read it."""

        self.asking.show()
        self.hears(state, name)
        self.time += Asking.UNREAD_MS

    @property
    def phase(self) -> str:
        return self.asking.view.phase if self.asking.view is not None else ""


def test_what_somebody_has_read_goes_once() -> None:
    desk = Desk()
    desk.reads()
    assert desk.pressed == [("show", "int_1", "")]
    for _ in range(2):
        desk.asking.confirm()
    assert desk.pressed[1:] == [("send", "int_1", "ask_a")]
    assert desk.asking.is_going and desk.asking.waits == "to send"
    desk.hears("on its way")
    assert desk.asking.is_going
    desk.hears("put away")
    assert (desk.asking.view, desk.asking.waits, desk.asking.is_going) == (None, "", False)


def test_go_ahead_is_said_to_an_example_by_its_name() -> None:
    desk = Desk(about="")
    desk.reads("an example")
    desk.asking.confirm()
    assert desk.pressed[-1] == ("go ahead", "", "ask_a")


def test_a_press_before_anybody_can_have_read_it_was_meant_for_something_else() -> None:
    desk = Desk()
    desk.asking.show()
    desk.hears()
    desk.time += Asking.UNREAD_MS - 1
    desk.asking.confirm()
    assert desk.pressed == [("show", "int_1", "")]
    desk.time += 1
    desk.asking.confirm()
    assert desk.pressed[-1][0] == "send"


def test_the_same_request_told_once_more_has_been_read_already() -> None:
    """Others have looked on for a moment, or the program has said the same again."""

    desk = Desk()
    desk.reads()
    desk.hears()
    desk.asking.confirm()
    assert desk.pressed[-1][0] == "send"


@pytest.mark.parametrize("state", ["too late", "no money left", "being prepared", "it did not go", "others look on"])
def test_what_has_no_button_cannot_be_sent(state: str) -> None:
    desk = Desk()
    desk.reads(state)
    desk.asking.confirm()
    assert desk.pressed == [("show", "int_1", "")]


def test_after_the_switch_nothing_goes_until_the_new_one_is_there() -> None:
    """Cortex makes it by itself. What they still see has other words in it."""

    desk = Desk()
    desk.reads()
    desk.asking.change()
    desk.asking.confirm()
    assert desk.pressed == [("show", "int_1", "")] and desk.asking.waits == "to read"
    assert desk.hears("being prepared", "b") and desk.phase == "shown", "until something takes its place"
    assert desk.hears() and desk.asking.waits == "to read", "the old one, told once more"
    desk.hears(name="b")
    desk.time += Asking.UNREAD_MS
    desk.asking.confirm()
    assert desk.pressed[-1] == ("send", "int_1", "ask_b")


@pytest.mark.parametrize("state", ["on its way", "it did not go", "being prepared"])
def test_the_switch_changes_nothing_about_what_is_no_longer_to_be_sent(state: str) -> None:
    desk = Desk()
    desk.hears(state)
    assert not desk.asking.change() and desk.asking.waits == ""


def test_whoever_closes_it_closes_whatever_stands_there_and_is_still_to_come() -> None:
    desk = Desk()
    desk.asking.close()
    assert desk.pressed == [], "there was nothing"
    desk.asking.show()
    desk.asking.close()
    assert desk.pressed == [("show", "int_1", ""), ("close", "int_1", "")]
    desk.reads()
    desk.asking.close()
    assert desk.pressed[-1] == ("close", "int_1", "") and desk.phase == ""


def test_if_there_is_none_instead_that_is_said() -> None:
    """They have asked for another one, and the suggestion is over by now."""

    desk = Desk()
    desk.reads("too late")
    for _ in range(2):
        desk.asking.show()
        desk.hears("nothing to read")
        assert desk.phase == "nothing" and desk.asking.waits == ""


def test_what_is_older_or_about_something_else_counts_for_nothing() -> None:
    desk = Desk()
    older = desk.document("too late")
    desk.hears()
    assert not desk.asking.hear(older) and desk.phase == "shown"
    assert not desk.hears("put away", about="int_2") and desk.phase == "shown"


# -- nobody answers ---------------------------------------------------------


def test_if_cortex_says_nothing_there_is_nothing_to_read_and_it_can_be_tried_again() -> None:
    desk = Desk()
    desk.asking.hear_nothing()
    assert desk.phase == "", "nobody has asked for anything"
    desk.asking.show()
    desk.asking.hear_nothing()
    view = desk.asking.view
    assert view is not None and (view.phase, view.text, view.again) == ("nothing", SILENT, ANEW)
    desk.hears()
    assert desk.phase == "shown", "it may still answer, and that counts"


@pytest.mark.parametrize("heard", [False, True], ids=["nothing", "that it has begun"])
def test_if_nobody_says_what_came_of_it_nobody_can_tell_if_it_went(heard: bool) -> None:
    desk = Desk()
    desk.reads()
    words = desk.asking.view.words if desk.asking.view else ""
    desk.asking.confirm()
    if heard:
        desk.hears("on its way")
    desk.asking.hear_nothing()
    view = desk.asking.view
    assert view is not None and (view.phase, view.title) == ("failed", "Cortex can’t tell if it went.")
    assert "Settings" in view.text and (view.words, view.send, view.again) == (words, "", "")


def test_whoever_has_said_go_ahead_in_vain_can_read_another_example() -> None:
    desk = Desk(about="")
    desk.reads("an example")
    desk.asking.confirm()
    desk.asking.hear_nothing()
    assert desk.phase == "nothing"
