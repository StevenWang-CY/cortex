"""What macOS is told about the card and about the dark of a break. It is played here: what it
makes of that was tried by hand on a real Mac."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.window import FloatingSheet
from cortex.apps.desktop_shell.views import over_others
from cortex.apps.desktop_shell.views.breathing.night import Cover, Night
from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard
from cortex.libs.schemas.views import SuggestionView
from cortex.scripts.desktop_scenes import documents
from cortex.tests.support.desktop import shown

MENU_BAR = 25
"""The level of what stands in it. That of the Dock is lower."""


class View:
    """The one that Qt puts into its windows."""

    def needsPanelToBecomeKey(self) -> bool:  # noqa: N802
        return True


class Window:
    """Writes down what it is told, as an ``NSWindow`` would do it."""

    def __init__(self, *, knows: bool = True) -> None:
        self.told: list[tuple[str, Any]] = []
        self._knows = knows

        class ViewOfThisTest(View):
            pass

        self.view = ViewOfThisTest()

    def contentView(self) -> View:  # noqa: N802
        return self.view

    def styleMask(self) -> int:  # noqa: N802
        return 14

    def respondsToSelector_(self, name: str) -> bool:  # noqa: N802
        return self._knows

    def __getattr__(self, name: str) -> Any:
        return lambda *value: self.told.append((name, value[0] if value else None))


class ObjC:
    """Adds a method to a class, or puts it in the place of one that is there."""

    @staticmethod
    def classAddMethods(of: type, methods: list[Any]) -> None:  # noqa: N802
        for method in methods:
            setattr(of, method.__name__, method)


def opened(monkeypatch: pytest.MonkeyPatch, window: Window) -> Window:
    monkeypatch.setattr(mac_native, "window_of", lambda _widget: window)
    monkeypatch.setattr(mac_native, "objective_c", lambda: ObjC)
    return window


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch) -> Window:
    return opened(monkeypatch, Window())


# -- the card ---------------------------------------------------------------


def test_a_click_on_the_card_leaves_the_editor_in_front(window: Window) -> None:
    assert over_others.stand_apart(object())  # type: ignore[arg-type]
    assert dict(window.told) == {
        "setCanHide_": False, "setBecomesKeyOnlyIfNeeded_": True,
        "_setPreventsActivation_": True, "setStyleMask_": 14 | 128,
    }
    names = [name for name, _ in window.told]
    assert names.index("_setPreventsActivation_") < names.index("setStyleMask_"), "else it has no effect"


def test_nor_does_the_card_take_the_keyboard_for_a_click(window: Window) -> None:
    """macOS asks the view whether it needs it, and that of Qt says yes to every click."""

    assert window.view.needsPanelToBecomeKey()
    over_others.stand_apart(object())  # type: ignore[arg-type]
    assert not window.view.needsPanelToBecomeKey()


def test_where_macos_does_not_know_that_it_is_a_window_as_any_other(monkeypatch: pytest.MonkeyPatch) -> None:
    window = opened(monkeypatch, Window(knows=False))
    assert not over_others.stand_apart(object())  # type: ignore[arg-type]
    assert "setStyleMask_" not in dict(window.told)


def test_the_card_is_told_before_anybody_can_click_on_it(window: Window) -> None:
    SuggestionCard().show()
    assert "_setPreventsActivation_" in dict(window.told)


# -- the dark ---------------------------------------------------------------


def test_the_cover_of_another_screen_lies_over_its_menu_bar(window: Window) -> None:
    cover = Cover()
    cover.show()
    told = dict(window.told)
    assert told["setLevel_"] > MENU_BAR
    assert told["setCollectionBehavior_"] == 1 | 256, "on every space, beside full screens"


def test_the_window_that_goes_to_full_screen_itself_is_left_alone(window: Window) -> None:
    Night().show()
    assert not {"setLevel_", "setCollectionBehavior_"} & set(dict(window.told))


# -- who is in front --------------------------------------------------------


class Program:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.activated: list[int] = []

    def processIdentifier(self) -> int:  # noqa: N802
        return self.pid

    def activateWithOptions_(self, how: int) -> bool:  # noqa: N802
        self.activated.append(how)
        return True


class Own:
    """A window of Cortex that somebody works in, as in any other."""

    def __init__(self, mac: Mac) -> None:
        self.mac = mac

    def makeKeyWindow(self) -> None:  # noqa: N802
        self.mac.has_keyboard = self


class Mac:
    """Its programs, one of them in front, and Cortex as AppKit knows it."""

    def __init__(self) -> None:
        self.editor, self.cortex = Program(1), Program(os.getpid())
        self.front = self.editor
        self.hidden = False
        self.times_hidden = 0
        self.has_keyboard: object = None
        """The window of Cortex that has it."""
        self.own: Own | None = None

    # NSWorkspace
    def sharedWorkspace(self) -> Mac:  # noqa: N802
        return self

    def frontmostApplication(self) -> Program:  # noqa: N802
        return self.front

    # NSApp
    def keyWindow(self) -> object:  # noqa: N802
        return self.has_keyboard

    def mainWindow(self) -> Own | None:  # noqa: N802
        return self.own

    def isHidden(self) -> bool:  # noqa: N802
        return self.hidden

    def hide_(self, _: object) -> None:
        self.times_hidden += 1
        self.hidden = True


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> Iterator[Mac]:
    mac = Mac()

    class AppKit:
        NSWorkspace = NSApp = mac

    monkeypatch.setattr(mac_native, "appkit", lambda: AppKit)
    monkeypatch.setattr(mac_native, "qt_draws_through_appkit", lambda: True)
    yield mac


def test_the_program_that_was_in_front_is_there_again(mac: Mac) -> None:
    with over_others.given_back():
        mac.front = mac.cortex
        assert mac.editor.activated == []
    assert mac.editor.activated == [0] and not mac.times_hidden


def test_also_when_something_went_wrong(mac: Mac) -> None:
    with pytest.raises(ZeroDivisionError), over_others.given_back():
        mac.front = mac.cortex
        _ = 1 / 0
    assert mac.editor.activated == [0]


def test_whoever_has_gone_somewhere_else_meanwhile_stays_there(mac: Mac) -> None:
    with over_others.given_back():
        mac.front = Program(2)
    assert mac.editor.activated == mac.front.activated == []


def test_if_it_was_cortex_there_is_nothing_to_give_back(mac: Mac) -> None:
    mac.front = mac.cortex
    with over_others.given_back():
        pass
    assert mac.cortex.activated == [] and not mac.times_hidden


def test_a_cortex_that_was_hidden_is_hidden_again(mac: Mac) -> None:
    mac.hidden = True
    with over_others.given_back():
        mac.front, mac.hidden = mac.cortex, False
    assert mac.times_hidden == 1


def test_when_the_card_goes_a_hidden_cortex_stays_hidden(mac: Mac) -> None:
    """macOS shows all windows of a program when the only one goes that was there."""

    with over_others.gone_quietly():
        mac.hidden = False
    assert not mac.times_hidden, "it was not hidden"
    mac.hidden = True
    with over_others.gone_quietly():
        mac.hidden = False
    assert mac.times_hidden == 1


def test_when_the_card_goes_the_window_of_cortex_they_were_in_has_the_keyboard_again(mac: Mac) -> None:
    mac.front, mac.own = mac.cortex, Own(mac)
    mac.has_keyboard = "the card"
    with over_others.gone_quietly():
        mac.has_keyboard = None
    assert mac.has_keyboard is mac.own


def test_a_card_that_had_to_bring_cortex_to_the_front_gives_that_back(mac: Mac, monkeypatch: pytest.MonkeyPatch) -> None:
    """On a macOS that does not know a window that stands apart."""

    opened(monkeypatch, Window(knows=False))
    monkeypatch.setattr(FloatingSheet, "raise_", lambda _: setattr(mac, "front", mac.cortex), raising=False)
    mac.own = Own(mac)
    card = SuggestionCard(clock=lambda: 0)
    for _ in range(2):
        card.apply(SuggestionView.model_validate({**documents("suggestion")["uncertain"], "ends": None}))
        assert mac.front is mac.editor and card.focus_for_review()
        assert mac.front is mac.cortex and card.focus_for_review(), "asked for twice"
        card.hide()
        assert mac.editor.activated.pop() == 0 and mac.editor.activated == [] and mac.has_keyboard is None
        mac.front = mac.editor
    mac.front = mac.cortex
    card.focus_for_review()
    card.hide()
    assert mac.editor.activated == [] and mac.has_keyboard is mac.own, "they came from a window of Cortex"


@pytest.mark.parametrize("somebody_else", ["the editor is in front", "another window has it", "there is none"])
def test_nobody_else_is_given_the_keyboard(mac: Mac, somebody_else: str) -> None:
    has_it = object() if somebody_else == "another window has it" else None
    if somebody_else != "the editor is in front":
        mac.front = mac.cortex
    if somebody_else != "there is none":
        mac.own = Own(mac)
    with over_others.gone_quietly():
        mac.has_keyboard = has_it
    assert mac.has_keyboard is has_it


def test_without_the_macs_own_windows_nothing_is_done(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests, and the check of a release, run without a screen. They must not touch what
    somebody is doing on that Mac."""

    class AppKit:
        def __getattr__(self, name: str) -> Any:
            pytest.fail(f"asked for {name}")

    monkeypatch.setattr(mac_native, "appkit", AppKit)
    window = shown(Text("Today"))
    assert not over_others.stand_apart(window)
    over_others.cover(window)
    with over_others.given_back(), over_others.gone_quietly():
        pass
