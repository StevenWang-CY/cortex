"""Whoever has the keyboard keeps their place when a view takes away what they were at, and
presses nothing there that they have not seen yet."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, hand_on, is_by_key
from cortex.tests.support.desktop import passes, pump, shown

PRESSES = [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space]


class Desk:
    """Three buttons below one another, the first of them in a box that can go."""

    def __init__(self) -> None:
        self.box, self.first = QWidget(), Button("First")
        Column(self.box).put(self.first)
        self.second, self.third = Button("Second"), Button("Third")
        self.window = shown(self.box, self.second, self.third)
        self.pressed: list[str] = []
        for button in (self.first, self.second, self.third):
            button.clicked.connect(lambda _=False, name=button.words: self.pressed.append(name))

    def go_to(self, button: QWidget, *, by_key: bool = True) -> None:
        reason = Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.MouseFocusReason
        button.setFocus(reason)
        assert is_by_key(button) is by_key

    @property
    def at(self) -> QWidget | None:
        return self.window.focusWidget()

    def press(self, key: Qt.Key = Qt.Key.Key_Return, *, times: int = 1) -> None:
        """Several ``times`` before anybody could see what came of the first."""

        for _ in range(times):
            QTest.keyClick(self.at or self.window, key)
        pump()


@pytest.fixture
def desk() -> Desk:
    return Desk()


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Somebody presses twice before they could read anything."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)


def after_that() -> None:
    """They have had the time to read it."""

    passes(Ask.JUST_NOW + 0.05)


# -- handing it on ----------------------------------------------------------


@pytest.mark.parametrize("by_key", [False, True])
@pytest.mark.parametrize("gone", ["the button", "all around it"])
def test_it_goes_on_where_it_was_sent_and_the_ring_with_it(desk: Desk, gone: str, by_key: bool) -> None:
    desk.go_to(desk.first, by_key=by_key)
    hand_on(desk.first if gone == "the button" else desk.box, desk.third)
    desk.box.hide()
    pump()
    assert desk.at is desk.third and is_by_key(desk.third) is by_key


def test_whoever_is_somewhere_else_stays_there(desk: Desk) -> None:
    desk.go_to(desk.second)
    hand_on(desk.box, desk.third)
    assert desk.at is desk.second and is_by_key(desk.second)


def test_if_that_is_not_there_either_it_goes_to_the_window(desk: Desk) -> None:
    desk.third.hide()
    desk.go_to(desk.first)
    hand_on(desk.box, desk.third)
    desk.box.hide()
    pump()
    assert desk.at is desk.window


def test_whoever_stands_for_another_gives_it_on_to_them(desk: Desk) -> None:
    desk.box.setFocusProxy(desk.first)
    desk.go_to(desk.second)
    give_keyboard(desk.box, by_key=True)
    assert desk.at is desk.first and is_by_key(desk.first)


def test_a_ring_comes_also_where_the_keyboard_is_already(desk: Desk) -> None:
    desk.go_to(desk.second, by_key=False)
    give_keyboard(desk.second, by_key=True)
    assert is_by_key(desk.second)
    give_keyboard(desk.second, by_key=False)
    assert desk.at is desk.second and not is_by_key(desk.second)


# -- pressed twice ----------------------------------------------------------


@pytest.mark.parametrize("key", PRESSES)
def test_the_second_press_was_meant_for_what_is_gone(desk: Desk, quick: None, key: Qt.Key) -> None:
    def goes() -> None:
        hand_on(desk.box, desk.third)
        desk.box.hide()

    desk.first.clicked.connect(goes)
    desk.go_to(desk.first)
    desk.press(key, times=2)
    assert desk.at is desk.third and desk.pressed == ["First"]
    after_that()
    desk.press(key)
    assert desk.pressed == ["First", "Third"]


def test_every_other_key_is_heard_at_once(desk: Desk, quick: None) -> None:
    desk.go_to(desk.second)
    deafen(desk.second)
    desk.press(Qt.Key.Key_Tab)
    assert desk.at is desk.third


def test_whoever_stands_for_another_is_deaf_for_them(desk: Desk, quick: None) -> None:
    desk.box.setFocusProxy(desk.first)
    deafen(desk.box)
    desk.go_to(desk.first)
    desk.press()
    assert desk.pressed == []
    after_that()
    desk.press()
    assert desk.pressed == ["First"]


def test_the_mouse_is_never_deaf(desk: Desk, quick: None) -> None:
    """Its second click is another matter: the kit looks after that."""

    deafen(desk.second)
    QTest.mouseClick(desk.second, Qt.MouseButton.LeftButton)
    assert desk.pressed == ["Second"]
