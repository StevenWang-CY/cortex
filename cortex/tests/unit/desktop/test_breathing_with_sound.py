"""The breath as something to hear, for whoever has switched that on."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.views.breathing.model import LASTS, SIT_BACK
from cortex.apps.desktop_shell.views.breathing.with_sound import NAME
from cortex.tests.support.desktop import spoken, until
from cortex.tests.unit.desktop.breathing_break import BEGAN, Break, Sound

ALOUD = {"breathe_with_sound": True}


@pytest.fixture
def aloud() -> Break:
    return Break(dict(ALOUD))


def test_it_is_silent_until_somebody_wants_to_hear_it() -> None:
    pause = Break()
    switch = pause.screen.sound.switch
    pause.run(
        lambda: pause.at(1.0), lambda: pause.press(switch), lambda: pause.at(1.1), lambda: pause.at(3.0),
        lambda: pause.press(switch), lambda: pause.at(4.0),
    )
    assert (pause.sound.told, pause.sound.places) == (["play", "stop"], [1.0]), "at once, and where the line is"
    assert spoken(switch) == NAME and switch.whatsThis() != "" and not switch.isChecked()


def test_what_was_on_the_last_time_is_on_again() -> None:
    kept: dict[str, object] = {}
    pause = Break(kept)
    pause.run(lambda: pause.press(pause.screen.sound.switch))
    again = Break(kept)
    again.run(lambda: again.at(1.0))
    assert again.sound.told == ["play", "stop"] and again.wanted == [], "and it has nothing to do with the camera"
    again.now = BEGAN
    again.run(lambda: again.press(again.screen.sound.switch))
    third = Break(kept)
    third.run(lambda: third.at(1.0))
    assert third.sound.told == []


def test_it_begins_with_the_first_breath(aloud: Break) -> None:
    told: list[list[str]] = []
    aloud.run(
        lambda: aloud.at(-1.9), lambda: aloud.at(-0.1), lambda: told.append(list(aloud.sound.told)),
        lambda: aloud.at(0.02), lambda: aloud.at(0.05),
    )
    assert told == [[]] and aloud.sound.places == [pytest.approx(0.02)]


def test_after_a_sleep_it_goes_with_the_line_again(aloud: Break) -> None:
    """The player stands still while the Mac sleeps, and the line does not. One would hear to
    breathe in and see to breathe out."""

    aloud.run(*[lambda at=second: aloud.at(at) for second in (0.0, 1.0, 2.0, 27.5, 28.5)])  # type: ignore[misc]
    assert aloud.sound.told == ["play", "play", "stop"] and aloud.sound.places == [0.0, 27.5]


def test_nobody_has_to_wait_for_it_where_nothing_moves(aloud: Break, stillness: None) -> None:
    """With less motion there is one picture a second."""

    switch = aloud.screen.sound.switch

    def press() -> None:
        aloud.now += 0.4
        aloud.press(switch)

    aloud.run(lambda: aloud.at(5.0), press, press)
    assert aloud.sound.places == pytest.approx([5.0, 5.8])


def escape(pause: Break) -> None:
    QTest.keyClick(pause.screen, Qt.Key.Key_Escape)


def last_breath(pause: Break) -> None:
    pause.at(LASTS)


@pytest.mark.parametrize("ends", [escape, last_breath])
def test_it_ends_with_the_screen_and_the_next_one_begins_anew(aloud: Break, ends: Callable[[Break], None]) -> None:
    for _ in range(2):
        aloud.now = BEGAN
        aloud.run(lambda: aloud.at(1.0), lambda: ends(aloud))
    assert aloud.sound.told == ["play", "stop"] * 2 and aloud.sound.places == [1.0, 1.0]


def test_after_the_last_breath_it_is_silent_also_while_the_screen_is_still_there() -> None:
    pause, told = Break({**ALOUD, "breathe_with_camera": True}), list[list[str]]()
    pause.run(lambda: pause.at(299.0), lambda: pause.at(LASTS), lambda: told.append(list(pause.sound.told)))
    assert told == [["play", "stop"]]


@pytest.mark.parametrize("trouble", [ImportError("no such player"), OSError("no such device")])
def test_one_can_breathe_without_it(trouble: Exception) -> None:
    """The switch shows that it has not taken. The next time it is tried again."""

    def broken() -> Sound:
        raise trouble

    pause = Break(dict(ALOUD))
    pause.screen.sound._make = broken
    seen: list[bool] = []
    result = pause.run(lambda: pause.at(1.0), lambda: seen.append(pause.screen.sound.switch.isChecked()))
    assert result == (SIT_BACK + 1.0, False) and seen == [False] and pause.kept == ALOUD


def test_the_keyboard_comes_to_it_first(aloud: Break) -> None:
    def tab() -> None:
        until(aloud.screen.isActiveWindow)
        QTest.keyClick(aloud.screen, Qt.Key.Key_Tab)
        assert aloud.screen.focusWidget() is aloud.screen.sound.switch
        QTest.keyClick(aloud.screen.sound.switch, Qt.Key.Key_Space)

    aloud.run(lambda: aloud.at(1.0), tab)
    assert aloud.sound.told == ["play", "stop"]
