"""The small window that asks how the last half hour was: it comes, waits, and goes with one press."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor

from cortex.apps.desktop_shell.views import question as module
from cortex.apps.desktop_shell.views.question import QuestionSheet
from cortex.apps.desktop_shell.views.sheet import SheetOverOthers
from cortex.libs.schemas.views import QuestionView, SaidAct
from cortex.scripts.desktop_scenes.question import view_of
from cortex.tests.support.desktop import pump, spoken, until
from cortex.tests.support.reading import read


class Desk:
    def __init__(self) -> None:
        self.view = view_of("the first one")
        self.now = self.view.end
        self.sheet = QuestionSheet(clock=lambda: self.now)
        self.acts: list[SaidAct] = []
        self.sheet.said.connect(self.acts.append)

    def asks(self, view: QuestionView | None = None) -> None:
        self.sheet.apply(view or self.view)
        until(lambda: not self.sheet._presence.moving)
        self.now += 1_000

    def rings(self) -> None:
        """Its own clock does."""

        self.sheet._over.stop()
        self.sheet._over.timeout.emit()
        until(lambda: not self.sheet._presence.moving)


@pytest.fixture
def desk() -> Iterator[Desk]:
    desk = Desk()
    yield desk
    desk.sheet.close()


def test_it_says_what_the_document_says(desk: Desk) -> None:
    desk.asks()
    assert [one.words for one in read(desk.sheet)] == [
        desk.view.title, desk.view.text, "Easy", "As usual", "Hard going", "Not now",
    ]
    assert [spoken(button) for button in desk.sheet.answers] == [
        f"{desk.view.title} Easy".replace("? ", "?, "), "How was the last half hour?, As usual",
        "How was the last half hour?, Hard going",
    ]
    desk.sheet.apply(view_of("nothing to ask"))
    until(lambda: not desk.sheet.isVisible())
    desk.asks(view_of("a later one").model_copy(update={"rev": 3}))
    assert desk.view.text not in [one.words for one in read(desk.sheet)]


@pytest.mark.parametrize(("place", "word"), [(0, "easy"), (1, "usual"), (2, "hard")])
def test_one_press_says_it_and_it_is_gone(desk: Desk, place: int, word: str) -> None:
    desk.asks()
    desk.sheet.answers[place].click()
    desk.sheet.answers[place].click()
    assert desk.acts == [SaidAct.model_validate({"word": word, "start": desk.view.start, "end": desk.view.end})]
    until(lambda: not desk.sheet.isVisible())


def test_not_now_and_escape_say_nothing(desk: Desk) -> None:
    for number, leave in enumerate((desk.sheet.not_now.click, desk.sheet.escaped.emit)):
        desk.asks(desk.view.model_copy(update={"rev": number + 1}))
        assert desk.sheet.is_there
        leave()
        until(lambda: not desk.sheet.isVisible())
    assert desk.acts == []


def test_a_click_that_was_meant_for_the_window_behind_it_says_nothing(desk: Desk) -> None:
    desk.sheet.apply(desk.view)
    desk.sheet.answers[2].click()
    assert desk.acts == [] and desk.sheet.is_there
    desk.now += module._JUST_NOW_MS
    desk.sheet.answers[2].click()
    assert len(desk.acts) == 1


def test_it_goes_when_its_time_is_over(desk: Desk) -> None:
    desk.asks()
    desk.now = desk.view.ends or 0
    desk.rings()
    assert not desk.sheet.isVisible() and desk.acts == []


def test_it_does_not_go_from_under_the_pointer_but_nobody_holds_it_for_ever(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.asks()
    monkeypatch.setattr(QCursor, "pos", lambda: desk.sheet.geometry().center())
    desk.now = (desk.view.ends or 0) + 5_000
    desk.rings()
    assert desk.sheet.is_there and desk.sheet._over.isActive()
    desk.now += module._HELD_MS
    desk.rings()
    assert not desk.sheet.isVisible()


def test_one_that_comes_too_late_does_not_come(desk: Desk) -> None:
    desk.now = desk.view.ends or 0
    desk.sheet.apply(desk.view)
    pump()
    assert not desk.sheet.isVisible()


def test_while_others_look_on_it_is_not_there(desk: Desk) -> None:
    desk.asks()
    desk.sheet.hide_words(True)
    until(lambda: not desk.sheet.isVisible())
    desk.sheet.hide_words(False)
    pump()
    assert desk.sheet.is_there, "its time is not over yet"


def test_without_cortex_nobody_asks(desk: Desk) -> None:
    desk.asks()
    desk.sheet.forget()
    until(lambda: not desk.sheet.isVisible())
    desk.asks()
    assert desk.sheet.is_there, "the documents are counted anew"


def test_it_asks_macos_not_to_give_it_the_keyboard(desk: Desk) -> None:
    desk.asks()
    assert desk.sheet.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert isinstance(desk.sheet, SheetOverOthers), "which keeps out of everybody's way"


def test_an_older_document_changes_nothing(desk: Desk) -> None:
    desk.asks(desk.view.model_copy(update={"rev": 7}))
    desk.sheet.apply(QuestionView(rev=6, id=""))
    assert desk.sheet.is_there
