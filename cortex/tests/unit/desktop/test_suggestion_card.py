"""The card with the one suggestion there is: comes, waits, answers and goes."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QAccessible, QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from cortex.apps.desktop_shell.theme import focus
from cortex.apps.desktop_shell.theme.metrics import BUTTON_HEIGHT
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import FloatingSheet
from cortex.apps.desktop_shell.views import over_others
from cortex.apps.desktop_shell.views.keyboard import is_by_key
from cortex.apps.desktop_shell.views.suggestion import card as card_module
from cortex.apps.desktop_shell.views.suggestion.card import RINGS, SuggestionCard
from cortex.apps.desktop_shell.views.suggestion.model import SPOKEN, TOO_LATE
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import SuggestionAct, SuggestionView
from cortex.scripts.desktop_scenes import LONG, documents
from cortex.scripts.desktop_scenes.suggestion import scenes
from cortex.tests.support.desktop import (
    assert_at_rest,
    assert_nothing_clipped,
    chain,
    counted,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read

NOW = 1_797_949_680_000
AT_WORK_STATES = ("working", "taking back")
MINUTE = 60_000
JUST_NOW = 400
"""So many milliseconds a button that has just come cannot be pressed."""
CONTRACT = documents("suggestion")
STATES = {**CONTRACT, "both": {
    **CONTRACT["two steps"], **{part: CONTRACT["proposed"][part] for part in ("title", "text", "why", "asides")},
}}
"""And ``both`` has everything a card can have: two steps, and reasons."""


class Desk:
    """The card, its clock, and somebody who writes down what is pressed.

    Every document gets a higher number than the one before, as from Cortex.
    """

    def __init__(self) -> None:
        self.now = NOW
        self.rev = 0
        self.said: list[SuggestionAct] = []
        self.card = SuggestionCard(clock=lambda: self.now)
        self.card.pressed.connect(self.said.append)

    def send(
        self, name: str, *, settled: bool = True, noticed: bool = True, **change: Any
    ) -> SuggestionView:
        """A state of the contract, as if it were from this moment. ``settled``: its buttons
        have been there for a while. ``noticed``: if something is being done, that takes so long
        that somebody waits for it."""

        self.rev += 1
        ends = STATES[name]["ends"]
        change.setdefault("ends", ends and ends + self.now - NOW)
        view = SuggestionView.model_validate({**STATES[name], "rev": self.rev, **change})
        self.card.apply(view)
        if noticed and self.card._slow.isActive():
            self.card._slow.stop()
            self.card._slow.timeout.emit()
        if settled:
            self.now += JUST_NOW
        return view

    def gone(self) -> None:
        self.send("both", phase="gone")

    def passes(self, milliseconds: int) -> None:
        """Time goes by, and the clock of the card rings."""

        self.now += milliseconds
        if self.card._next_look.isActive():
            self.card._next_look.timeout.emit()

    def nobody_answers(self) -> None:
        """Five seconds go by after a press."""

        assert self.card._answer._lost.isActive() and self.card._answer._lost.interval() == 5_000
        self.card._answer.give_up()

    def button(self, words: str) -> Button:
        [found] = [one for one in self.card.choices.buttons if one.words == words and not one.isHidden()]
        return found

    def click(self, words: str) -> None:
        pump()
        QTest.mouseClick(self.button(words), Qt.MouseButton.LeftButton)

    def leaves(self) -> bool:
        """It is on its way out, or gone."""

        return not self.card.isVisible() or self.card._leaving


@pytest.fixture
def desk() -> Iterator[Desk]:
    before = QCursor.pos()
    QCursor.setPos(10, 800)
    yield Desk()
    QCursor.setPos(before)


def point_at(part: QWidget) -> None:
    QCursor.setPos(part.mapToGlobal(part.rect().center()))


def words(window: QWidget) -> list[str]:
    return [one.words for one in read(window)]


# -- drawing ----------------------------------------------------------------


def test_the_browser_says_and_waits_the_same() -> None:
    """It draws the same documents, and has this in its own language."""

    web = Path(__file__).resolve().parents[4] / "cortex/apps/shared/src/ui"
    slip, card, pressed = (
        (web / name).read_text(encoding="utf-8") for name in ("slip.tsx", "card.ts", "pressed.ts")
    )

    def named(name: str, text: str) -> dict[str, str]:
        found = re.search(rf"const {name}\b.*? = \{{(.*?)\}};", text, re.DOTALL)
        assert found, name
        return dict(re.findall(r'(\w+): "(.*?)"', found[1]))

    there = re.search(r"const THERE\b.*? = new Set\(\[(.*?)\]\);", slip)
    lost = re.search(r"const LOST_MS = ([\d_]+);", pressed)
    assert there and lost
    assert named("SPOKEN", slip) == SPOKEN and named("TOO_LATE", card) == TOO_LATE
    assert set(re.findall(r'"(\w+)"', there[1])) == {state for state in RINGS if RINGS[state] == "full"}
    assert int(lost[1]) == Waiting.LOST_MS


def test_every_state_of_the_contract_has_a_scene() -> None:
    assert {f"suggestion, {state}" for state in CONTRACT} <= {scene.name for scene in scenes()}


@pytest.mark.parametrize("name", STATES)
def test_it_says_what_the_document_says_and_nothing_else(desk: Desk, name: str) -> None:
    view = desk.send(name)
    steps = [word for step in view.steps for word in (step.text, step.where) if word]
    main = [view.main.label] if view.main else []
    asides = [choice.label for choice in view.asides]
    expected = [view.title, view.text, *steps, *main, view.note, *asides]
    assert words(desk.card) == [word for word in expected if word]


@pytest.mark.parametrize("name", [name for name in STATES if STATES[name]["main"]])
def test_what_can_still_be_changed_is_marked(desk: Desk, name: str) -> None:
    main = desk.send(name).main
    assert main and desk.button(main.label).kind == ("marked" if main.marked else "main")


def test_only_what_it_is_about_is_loud(desk: Desk) -> None:
    """What stands around that is quieter, and all of it alike: also a note beside a button."""

    desk.send("done", ends=desk.now + 60_000)
    desk.click("Undo both")
    desk.nobody_answers()
    pump()
    seen = {one.part: one.contrast for one in read(desk.card)}
    title, text, note, trouble = desk.card.title, desk.card.text, desk.card.choices.note, desk.card.trouble
    for quiet in (note, trouble):
        assert abs(seen[quiet] - seen[text]) < 0.1 and seen[quiet] < 0.6 * seen[title]
        assert quiet._face == text._face != title._face


def test_the_last_line(desk: Desk) -> None:
    """The way to the facts stands at its end, and a note alone in its middle."""

    line = desk.card.choices
    desk.send("both")
    pump()
    assert desk.button("Why this?").geometry().right() == line.rect().right()
    desk.send("working")
    pump()
    assert abs(line.note.geometry().center().y() - line.rect().center().y()) <= 1
    before = desk.card.height()
    desk.send("working", note="")
    assert desk.card.height() == before - 12 - BUTTON_HEIGHT, "an empty line needs no room"
    desk.send("done")
    assert not line.isHidden()


def test_the_buttons_keep_their_distance_also_without_steps(desk: Desk) -> None:
    """The offer of a break has none."""

    def above_the_buttons() -> int:
        pump()
        *rest, last, _, _, _ = read(desk.card)
        ends = [one.part.mapTo(desk.card, one.box.bottomLeft()).y() for one in (*rest, last)]
        return desk.button("Do both").mapTo(desk.card, QPoint(0, 0)).y() - max(ends)

    step = {"id": "1", "text": "Open it", "where": "", "state": "proposed"}
    desk.send("both", steps=[step])
    usual = above_the_buttons()
    desk.send("both", steps=[], text="Open it", id="a break")
    assert abs(above_the_buttons() - usual) <= 4
    desk.card = SuggestionCard(clock=lambda: desk.now)
    desk.send("both", steps=[], text="Open it")
    assert abs(above_the_buttons() - usual) <= 4, "also if it is the first card there ever was"


def test_the_first_one_of_all_says_whose_it_is(desk: Desk) -> None:
    """It lies over somebody else's window. Whoever has seen one knows it."""

    whose, kept = "This is Cortex. Nothing is done before you press.", dict[str, str]()
    desk.card = SuggestionCard(lambda: desk.now, kept)
    desk.send("both", id="first")
    assert desk.card.who.isVisible() and desk.card.who.text() == whose
    before = [desk.button("Do both").mapTo(desk.card, QPoint(0, 0)).y()]
    desk.click("Why this?")
    assert desk.card.who.isVisible() and desk.card.facts.isVisible()
    desk.send("working", id="first")
    assert not desk.card.who.isVisible(), "they have pressed, and it is being done"
    desk.send("both", id="second")
    assert not desk.card.who.isVisible()
    assert before == [desk.button("Do both").mapTo(desk.card, QPoint(0, 0)).y()]
    # Another process knows that as well.
    desk.card = SuggestionCard(lambda: desk.now, kept)
    desk.send("both", id="third")
    assert not desk.card.who.isVisible()


def test_it_is_as_high_as_each_document_needs_at_once(desk: Desk) -> None:
    for name in [*STATES, *reversed(STATES)]:
        desk.send(name, id=name)
        at_once = desk.card.height()
        pump(10)
        assert desk.card.height() == at_once, f"{name}: it had to be corrected"
        assert desk.card.page.verticalScrollBar().maximum() == 0, f"{name}: it scrolls"
        assert_nothing_clipped(desk.card)


def test_every_part_is_in_its_place_when_macos_draws_the_card(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """That is at the very moment it gets another height. Qt would arrange a line inside it one
    turn later, and for one picture its buttons would lie in a heap."""

    def places() -> set[tuple[object, ...]]:
        parts = [part for part in desk.card.findChildren(QWidget) if part.isVisible()]
        return {
            (part, *part.mapTo(desk.card, QPoint(0, 0)).toTuple(), *part.size().toTuple()) for part in parts
        }

    drawn: list[set[tuple[object, ...]]] = []
    fit = FloatingSheet.fit

    def draw(card: FloatingSheet) -> None:
        before = card.height()
        fit(card)
        if card.height() != before:
            drawn.append(places())

    desk.send("both")
    pump()
    monkeypatch.setattr(FloatingSheet, "fit", draw)
    times = 0
    for name in [*STATES, *reversed(STATES), "why"]:
        desk.click("Why this?") if name == "why" else desk.send(name, id=name)
        at_once = list(drawn)
        drawn.clear()
        pump()
        assert all(parts <= places() for parts in at_once), name
        assert not drawn, "once is enough"
        times += len(at_once)
    assert times > len(STATES)


COURSE = ("proposed", "working", "one step done", "taking back", "undone")
"""One step, agreed to and taken back."""


@pytest.mark.parametrize("noticed", [False, True])
def test_within_one_suggestion_it_never_gets_lower_and_no_button_moves_up(desk: Desk, noticed: bool) -> None:
    """Whoever has just pressed something looks at that place."""

    one = {"steps": STATES["proposed"]["steps"], "id": "the same"}
    before, stood = 0, 0
    for name in COURSE:
        desk.send(name, noticed=noticed, **(one if name in AT_WORK_STATES else {"id": "the same"}))
        pump()
        line = desk.card.choices.mapTo(desk.card, QPoint(0, 0)).y()
        assert desk.card.height() >= before and line >= stood, name
        before, stood = desk.card.height(), line


def test_what_is_done_at_once_is_never_seen_being_done(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Else every press would be a flicker of words and buttons."""

    # However busy this Mac is: nobody has noticed a wait yet.
    monkeypatch.setattr("cortex.apps.desktop_shell.ui.button.SLOW_MS", 3_600_000)
    desk.card._slow.setInterval(3_600_000)

    def stands_still() -> bool:
        """The card has come in, and the rings show what was before."""

        return not (desk.card._presence.moving or any(step.ring.moving for step in desk.card.stops.steps))

    for asks, works, then, answer in (
        ("Open it", "working", "one step done", "Undo"), ("Undo", "taking back", "undone", "Got it"),
    ):
        if asks == "Open it":
            desk.send("proposed")
        desk.click(asks)
        until(stands_still)
        before = desk.card.grab().toImage()
        desk.send(works, noticed=False, note="One moment")
        pump()
        assert desk.card.grab().toImage() == before, "nothing has changed yet"
        desk.click(asks)
        assert len(desk.said) == (1 if asks == "Open it" else 2), "and yet it is deaf"
        desk.send(then)
        pump()
        assert "One moment" not in words(desk.card) and desk.button(answer).isVisible()


def test_what_takes_longer_is_said(desk: Desk) -> None:
    desk.send("proposed")
    desk.click("Open it")
    desk.send("working", noticed=False)
    assert "One moment" not in words(desk.card)
    until(lambda: "One moment" in words(desk.card))


def test_what_was_agreed_to_in_the_browser_does_not_flicker_here_either(desk: Desk) -> None:
    desk.send("proposed")
    desk.send("working", noticed=False)
    assert "Open it" in words(desk.card)
    desk.send("one step done")
    assert "Undo" in words(desk.card)


def test_the_rings_fill_in_order_and_empty_in_the_opposite_order(desk: Desk) -> None:
    def rings() -> list[tuple[float, ...]]:
        seen: list[tuple[float, ...]] = []

        def rest() -> bool:
            seen.append(tuple(step.ring.at for step in desk.card.stops.steps))
            return not any(step.ring.moving for step in desk.card.stops.steps)

        until(rest)
        return seen

    desk.send("both")
    desk.send("done")
    filling = rings()
    assert all(second == 0 or first == 1 for first, second in filling) and filling[-1] == (1, 1)
    desk.send("undone")
    emptying = rings()
    assert all(first == 1 or second == 0 for first, second in emptying) and emptying[-1] == (0, 0)


@pytest.mark.parametrize(
    ("name", "rings"),
    [
        ("both", ["open", "open"]), ("working", ["full", "half"]), ("done", ["full", "full"]),
        ("undone", ["open", "open"]), ("left after a failure", ["full", "failed"]),
        ("uncertain", ["full", "unsure"]),
    ],
)
def test_a_ring_shows_how_its_step_stands(desk: Desk, name: str, rings: list[str]) -> None:
    """Full if the change is there, whoever it belongs to by now. One that did not work does not
    look like one that has not begun, nor does one of which nobody can tell."""

    desk.send(name)
    assert [step.stop.filling for step in desk.card.stops.steps] == rings


def test_the_state_of_a_step_is_said_in_words(desk: Desk) -> None:
    said = {}
    for name in ("working", "done", "left after a failure", "undone"):
        desk.send(name)
        until(lambda: not desk.card._slow.isActive())
        said[name] = [spoken(step) for step in desk.card.stops.steps]
    assert said == {
        "working": ["re.match in the Python docs, docs.python.org, done", "Show parser.py, line 88, VS Code, in progress"],
        "done": ["re.match in the Python docs, docs.python.org, done", "parser.py, line 88, VS Code, done"],
        "left after a failure": ["re.match in the Python docs, stays open", "parser.py, line 88, didn’t work"],
        "undone": ["re.match in the Python docs, closed again", "parser.py, line 88, back as it was"],
    }


@pytest.mark.parametrize(("name", "asks_why"), [("done", False), ("both", True)])
def test_the_same_again_costs_nothing(desk: Desk, name: str, asks_why: bool) -> None:
    desk.send(name)
    if asks_why:
        desk.click("Why this?")
    until(lambda: not desk.card._presence.moving)
    pump(10)
    with counted() as count:
        desk.send(name)
        pump()
    assert count.paints == count.layouts == 0, count.who


def test_it_does_not_grow_with_the_documents(desk: Desk) -> None:
    def parts() -> int:
        pump()
        return len(desk.card.findChildren(QWidget))

    for name in STATES:
        desk.send(name)
    before = parts()
    for _ in range(20):
        for name in STATES:
            desk.send(name)
    assert parts() == before


# -- coming -----------------------------------------------------------------


@pytest.mark.parametrize("at", [(1000, 40), (800, 300), (1040, 25), (700, 5)])
def test_beside_a_window_of_cortex_that_lies_there(desk: Desk, at: tuple[int, int]) -> None:
    """It may be about what stands in it, and it would look like a mistake to cover half of it."""

    window = shown(QWidget(), width=400, height=300)
    window.move(*at)
    pump()
    desk.send("both")
    until(lambda: not desk.card._presence.moving)
    card, frame = desk.card.frameGeometry(), window.frameGeometry()
    corner = QRect(QPoint(1440 - 16 - 380, 16), card.size())
    assert not card.intersects(frame)
    if frame.intersects(corner):
        assert (card.right() + 1 + 16, card.top()) == (frame.left(), max(16, frame.top()))
    before = card
    window.move(20, 20)
    desk.send("done")
    assert desk.card.frameGeometry().topLeft() == before.topLeft(), "one that is there stays there"


def test_where_there_is_no_room_beside_it_it_comes_where_it_always_comes(desk: Desk) -> None:
    window = shown(QWidget(), width=1200, height=700)
    window.move(120, 60)
    pump()
    desk.send("both")
    until(lambda: not desk.card._presence.moving)
    assert desk.card.pos() == QPoint(1440 - 16 - 380, 16)


def test_a_window_in_the_dock_is_not_in_its_way(desk: Desk) -> None:
    window = shown(QWidget(), width=400, height=300)
    window.move(1000, 40)
    window.showMinimized()
    pump()
    desk.send("both")
    until(lambda: not desk.card._presence.moving)
    assert desk.card.pos() == QPoint(1440 - 16 - 380, 16)


def test_it_comes_at_the_top_right(desk: Desk) -> None:
    desk.send("both")
    until(lambda: not desk.card._presence.moving)
    room = desk.card.screen().availableGeometry()
    assert desk.card.geometry().topRight() == room.topRight() + QPoint(-16, 16)


def test_it_leaves_the_keyboard_where_it_is(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The offscreen platform gives it to any new window, also to one that does not want it.
    So it is seen to that the card never asks, and takes it from nobody afterwards."""

    asked: list[bool] = []
    monkeypatch.setattr(SuggestionCard, "activateWindow", lambda _: asked.append(True))
    desk.send("both")
    assert desk.card.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    typing = QLineEdit()
    window = shown(typing)
    typing.setFocus()
    until(window.isActiveWindow)
    for name in ("working", "done", "undone", "uncertain"):
        desk.send(name)
        pump(6)
        assert window.isActiveWindow() and QApplication.focusWidget() is typing, name
    assert asked == []


def test_an_older_document_is_not_drawn(desk: Desk) -> None:
    late = desk.send("working")
    desk.send("done")
    desk.card.apply(late)
    assert desk.card.title.text() == "Done. One tab opened, one file shown."


def test_a_click_that_was_meant_for_the_window_behind_it_agrees_to_nothing(desk: Desk) -> None:
    desk.send("both", settled=False)
    desk.now += JUST_NOW - 1
    desk.click("Do both")
    assert desk.said == [] and desk.button("Do both").isEnabled()
    desk.now += 1
    desk.click("Do both")
    assert [act.act for act in desk.said] == ["do"]


def test_a_card_that_comes_back_may_come_under_a_click_too(desk: Desk) -> None:
    desk.send("both")
    desk.card.hide_words(True)
    until(lambda: not desk.card.isVisible())
    desk.now += 60_000
    desk.card.hide_words(False)
    desk.click("Do both")
    assert desk.said == []
    desk.now += JUST_NOW
    desk.click("Do both")
    assert [act.act for act in desk.said] == ["do"]


def test_return_pressed_twice_does_not_take_it_back(desk: Desk) -> None:
    """The answer can be there before the finger is up again, with the keyboard at Undo."""

    desk.send("both")
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    QTest.keyClick(desk.button("Do both"), Qt.Key.Key_Return)
    desk.send("done", settled=False)
    desk.now += 120
    QTest.keyClick(desk.button("Undo both"), Qt.Key.Key_Return)
    assert [act.act for act in desk.said] == ["do"]


# -- those who listen -------------------------------------------------------


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    said: list[str] = []
    monkeypatch.setattr(card_module, "say", lambda _part, text: said.append(text) if text else None)
    return said


def test_those_who_listen_are_told(desk: Desk, heard: list[str]) -> None:
    desk.send("both")
    desk.send("done")
    desk.send("done", note="for three more minutes")
    assert [one.split(".")[0] for one in heard] == ["The same error for eight minutes", "Done"]


@pytest.mark.parametrize("name", [name for name, view in STATES.items() if view["phase"] == "proposed" and view["main"]])
def test_nobody_is_offered_what_they_have_not_heard(desk: Desk, heard: list[str], name: str) -> None:
    """Every step and its place, and the way there: the card never takes the keyboard by itself."""

    view = desk.send(name)
    [said] = heard
    assert said.startswith(view.title) and said.endswith("It is under Show the suggestion, in the menu of Cortex.")
    for step in view.steps:
        assert step.text[1:] in said and step.where in said
    assert view.steps or view.text in said


def test_whoever_comes_with_the_keyboard_hears_from_the_button_what_it_does(desk: Desk, heard: list[str]) -> None:
    view = desk.send("both")
    heard.clear()
    desk.card.focus_for_review()
    assert heard == [], "the button has the keyboard now, and its name says it"
    name = spoken(desk.button("Do both"))
    assert name.endswith("Do both")
    for step in view.steps:
        assert step.text[1:] in name and step.where in name


def test_the_facts_are_heard_when_they_open_and_not_when_they_close(desk: Desk, heard: list[str]) -> None:
    desk.send("both")
    heard.clear()
    desk.click("Why this?")
    desk.click("Why this?")
    assert heard == [" ".join(STATES["both"]["why"])]


def test_whether_the_facts_are_open_is_not_only_to_be_seen(desk: Desk) -> None:
    desk.send("both")
    assert spoken(desk.button("Why this?")) == "Why this?"
    desk.click("Why this?")
    assert spoken(desk.button("Why this?")) == "Why this?, expanded"
    desk.send("both", note="another word")
    assert spoken(desk.button("Why this?")) == "Why this?, expanded", "they are still there"
    desk.send("both", id="another")
    assert spoken(desk.button("Why this?")) == "Why this?"


@pytest.mark.parametrize(("name", "main"), [("both", "Do both"), ("done", "Undo both")])
def test_a_button_that_waits_is_not_offered_to_those_who_listen(desk: Desk, name: str, main: str) -> None:
    def disabled() -> bool:
        return bool(QAccessible.queryAccessibleInterface(desk.button(main)).state().disabled)

    desk.send(name)
    assert not disabled()
    desk.click(main)
    desk.button(main).notice()
    assert disabled()
    desk.nobody_answers()
    assert not disabled()


def test_the_keyboard_waits_with_a_button_that_waits(desk: Desk) -> None:
    """Qt would hand it to the next one, and Return means "Not now" there."""

    desk.send("both")
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    do = desk.button("Do both")
    QTest.keyClick(do, Qt.Key.Key_Return)
    for _ in range(2):
        assert QApplication.focusWidget() is do and focus.ring_of(do).around is do
        QTest.keyClick(do, Qt.Key.Key_Return)
        do.notice()
    desk.nobody_answers()
    assert QApplication.focusWidget() is do and focus.ring_of(do).around is do
    assert [said.act for said in desk.said] == ["do"]


def test_why_there_is_no_button_any_more_is_heard(desk: Desk, heard: list[str]) -> None:
    desk.send("both")
    heard.clear()
    desk.send("both", main=None, note="VS Code isn’t connected.")
    assert heard == ["VS Code isn’t connected."]


def test_what_came_while_others_saw_the_screen_is_heard_when_it_is_shown(desk: Desk, heard: list[str]) -> None:
    desk.card.hide_words(True)
    desk.send("both")
    assert heard == []
    for _ in range(2):
        desk.card.hide_words(False)
        [said] = heard
        assert said.startswith("The same error")
        desk.card.hide_words(True)
        heard.clear()


def test_whoever_asks_for_one_without_a_button_hears_what_it_is_about(desk: Desk, heard: list[str]) -> None:
    """Also if they have heard it before: that may be some minutes ago."""

    desk.send("done", main=None)
    for put_away in (True, False):
        if put_away:
            QTest.keyClick(desk.card, Qt.Key.Key_Escape)
        heard.clear()
        assert desk.card.focus_for_review()
        assert [one.split(".")[0] for one in heard] == ["Done"]


# -- why --------------------------------------------------------------------


def test_why_opens_the_facts_and_closes_them(desk: Desk) -> None:
    desk.send("both")
    before = desk.card.height()
    desk.click("Why this?")
    at_once = desk.card.height()
    assert at_once > before and words(desk.card)[-2:] == STATES["both"]["why"]
    pump(10)
    assert desk.card.height() == at_once
    desk.click("Why this?")
    assert desk.card.height() == before and STATES["both"]["why"][0] not in words(desk.card)
    assert desk.said == [], "Cortex need not know"


def test_the_facts_stand_apart_from_the_line_over_them_and_from_one_another(desk: Desk) -> None:
    desk.send("both")
    desk.click("Why this?")
    pump()
    first, second = (one.box.translated(one.part.pos()) for one in read(desk.card)[-2:])
    assert first.top() >= 15 and second.top() - first.bottom() >= 10


def test_the_facts_stay_open_while_it_is_the_same_question(desk: Desk) -> None:
    desk.send("both")
    desk.click("Why this?")
    desk.send("both", main=None, note="VS Code isn’t connected.")
    assert not desk.card.facts.isHidden()
    desk.send("working")
    assert desk.card.facts.isHidden(), "nobody could close them any more"
    desk.send("both")
    assert desk.card.facts.isHidden()


def test_the_facts_follow_the_document(desk: Desk) -> None:
    desk.send("both")
    desk.click("Why this?")
    desk.send("both", why=["Something else."])
    pump()
    assert words(desk.card)[-2:] == ["Why this?", "Something else."]


def test_another_suggestion_begins_with_its_facts_closed(desk: Desk) -> None:
    desk.send("both")
    desk.click("Why this?")
    desk.send("both", id="another")
    assert desk.card.facts.isHidden()


# -- pressing ---------------------------------------------------------------


def test_a_press_is_reported_once_and_waits_for_the_next_document(desk: Desk) -> None:
    view = desk.send("both")
    desk.click("Do both")
    assert desk.button("Do both").busy
    desk.click("Do both")
    [said] = desk.said
    assert (said.id, said.act, said.manifest_sha256, said.step_ids) == (
        view.id, "do", view.manifest_sha256, view.step_ids,
    )
    desk.send("both", main=None, note="VS Code isn’t connected.")
    desk.send("both")
    assert desk.button("Do both").isEnabled()
    desk.click("Do both")
    assert len(desk.said) == 2 and desk.said[1].request_id != said.request_id


def test_a_press_that_was_lost_says_so_and_can_be_made_again(desk: Desk, heard: list[str]) -> None:
    desk.send("done")
    desk.click("Undo both")
    heard.clear()
    places = [button.mapTo(desk.card, QPoint(0, 0)) for button in desk.card.choices.buttons]
    desk.nobody_answers()
    pump()
    assert heard == ["Cortex didn’t answer."] and heard[0] in words(desk.card)
    assert [button.mapTo(desk.card, QPoint(0, 0)) for button in desk.card.choices.buttons] == places
    assert desk.button("Undo both").isEnabled()
    desk.click("Undo both")
    first, second = desk.said
    assert first == second, "it is the same press"
    desk.send("done")
    assert "Cortex didn’t answer." not in words(desk.card), "now it has"


def test_it_waits_already_when_the_press_is_told(desk: Desk) -> None:
    """Whoever is told may take a while: a break opens a window and comes back after it."""

    seen: list[bool] = []
    desk.card.pressed.connect(lambda _: seen.append(desk.button("Do both").busy))
    desk.send("both")
    desk.click("Do both")
    assert seen == [True]


def test_an_answer_that_comes_while_the_press_is_reported_is_not_overlooked(desk: Desk) -> None:
    """Cortex may run in this very process."""

    desk.card.pressed.connect(lambda _: desk.send("done"))
    desk.send("both")
    desk.click("Do both")
    assert desk.button("Undo both").isEnabled() and not desk.card._answer.on


@pytest.mark.parametrize(("name", "words", "act"), [("both", "Not now", "not_now"), ("undone", "Got it", "close")])
def test_a_way_out_is_one_press_and_the_card_goes_at_once(desk: Desk, name: str, words: str, act: str) -> None:
    desk.send(name)
    until(lambda: not desk.card._presence.moving)
    way = desk.button(words)
    point_at(way)
    QTest.mouseClick(way, Qt.MouseButton.LeftButton)
    assert desk.leaves(), "also from under the pointer"
    QTest.mouseClick(way, Qt.MouseButton.LeftButton)
    assert [said.act for said in desk.said] == [act]
    until(lambda: not desk.card.isVisible())


@pytest.mark.parametrize("answered", [True, False])
@pytest.mark.parametrize("way", ["Not now", "Escape"])
def test_a_way_out_of_what_they_agreed_to_only_puts_the_card_aside(desk: Desk, way: str, answered: bool) -> None:
    """It is on its way. "Not now" would be done all the same, without a card and without Undo."""

    desk.send("both")
    desk.click("Do both")
    if not answered:
        desk.nobody_answers()
    if way == "Escape":
        QTest.keyClick(desk.card, Qt.Key.Key_Escape)
    else:
        desk.click(way)
    assert [said.act for said in desk.said] == ["do"] and desk.leaves()
    desk.send("working")
    assert desk.leaves(), "there is nothing to see yet"
    desk.send("done")
    assert not desk.leaves() and desk.button("Undo both").isEnabled()


def test_whoever_listens_hears_for_how_long_it_is_quiet_after_not_now(desk: Desk, heard: list[str]) -> None:
    """The others read it at Today, and in the menu."""

    desk.send("both")
    heard.clear()
    desk.click("Not now")
    assert heard == ["Quiet for fifteen minutes."]
    desk.send("both", id="another")
    desk.click("Do both")
    heard.clear()
    desk.click("Not now")
    assert heard == [], "that only puts away what they have agreed to"


def test_ask_claude_is_a_press_like_the_others_and_the_card_steps_aside(
    desk: Desk, heard: list[str]
) -> None:
    """The window with the request comes. Once that is gone the card is there again, with whatever
    there is on it by then, and says so."""

    view = desk.send("Claude can be asked")
    desk.click("Ask Claude")
    [said] = desk.said
    assert (said.act, said.id) == ("ask", view.id) and desk.card._answer.on
    desk.click("Ask Claude")
    assert len(desk.said) == 1 and not desk.leaves()
    desk.send("Claude can be asked")
    assert not desk.card._answer.on
    desk.card.step_aside(view.id)
    assert desk.leaves()
    heard.clear()
    desk.send("Claude can be asked", title="HEADER did not match this line.")
    assert desk.leaves() and heard == []
    desk.card.step_aside("")
    assert not desk.leaves() and "HEADER did not match this line." in words(desk.card)
    assert heard and heard[0].startswith("HEADER did not match this line. Cortex can open ")
    desk.click("Open it")
    assert len(desk.said) == 1, "it has come by itself, perhaps under a click"


def test_a_document_that_was_on_its_way_does_not_bring_it_back(desk: Desk) -> None:
    desk.send("both")
    desk.click("Not now")
    desk.send("both", main=None, note="VS Code isn’t connected.")
    assert desk.leaves()


def test_the_offer_of_a_break_goes_when_it_is_taken(desk: Desk) -> None:
    """Something else covers the screen then, and this card would lie on top of it."""

    desk.send("both", steps=(), main={"act": "do", "label": "Breathe for five"})
    until(lambda: not desk.card._presence.moving)
    point_at(desk.button("Breathe for five"))
    desk.click("Breathe for five")
    desk.gone()
    assert desk.leaves()


# -- going ------------------------------------------------------------------


def test_it_goes_when_its_time_is_over(desk: Desk) -> None:
    desk.send("undone", ends=desk.now + 10_000)
    desk.passes(9_000)
    assert not desk.leaves()
    desk.passes(1_000)
    assert desk.leaves() and desk.said == [], "nobody has decided anything"
    until(lambda: not desk.card.isVisible())
    assert not desk.card._next_look.isActive()


def test_a_document_that_comes_too_late_does_not_come_because_a_pointer_is_there(desk: Desk) -> None:
    """The pointer holds a card, not the place where one would be."""

    QCursor.setPos(desk.card.geometry().center())
    desk.send("undone", ends=desk.now)
    assert not desk.card.isVisible()


def test_its_own_clock_rings_by_itself(desk: Desk) -> None:
    desk.send("undone", settled=False, ends=desk.now + 40)
    desk.now += 40
    until(desk.leaves)


def test_a_night_with_the_lid_closed_does_not_keep_it_on_the_screen(desk: Desk) -> None:
    """The timers of Qt stand still while the Mac sleeps."""

    desk.send("done", ends=desk.now + 260_000)
    assert desk.card._next_look.isActive() and desk.card._next_look.interval() <= 60_000


def test_it_does_not_go_from_under_the_pointer(desk: Desk) -> None:
    desk.send("done", ends=desk.now + 10_000)
    until(lambda: not desk.card._presence.moving)
    point_at(desk.button("Undo both"))
    desk.passes(10_000)
    assert not desk.leaves(), "the click would land behind it"
    QCursor.setPos(10, 800)
    desk.passes(500)
    assert desk.leaves() and desk.said == []


@pytest.mark.parametrize(
    ("name", "main", "way_out", "said"),
    [
        ("done", "Undo both", "Got it", "Too late to undo."),
        ("one step done", "Undo", "Got it", "Too late to undo."),
        ("both", "Do both", "Not now", "Too late."),
        ("proposed", "Open it", "Not now", "Too late."),
    ],
)
def test_when_its_time_is_over_a_word_stands_where_the_button_was(
    desk: Desk, heard: list[str], name: str, main: str, way_out: str, said: str
) -> None:
    """And nothing else moves: somebody's pointer is there. The word is no wider than the least
    that it can stand for."""

    note = "until 9:15" if "done" in name else ""
    desk.send(name, ends=desk.now + 10_000, note=note)
    until(lambda: not desk.card._presence.moving)
    pump()
    high, at = desk.card.height(), desk.button(way_out).geometry()
    point_at(desk.button(main))
    heard.clear()
    desk.passes(10_000)
    pump()
    assert main not in words(desk.card) and said in words(desk.card) and heard == [said]
    assert (desk.card.height(), desk.button(way_out).geometry()) == (high, at)
    QTest.mouseClick(desk.card, Qt.MouseButton.LeftButton, pos=desk.card.mapFromGlobal(QCursor.pos()))
    assert desk.said == []
    desk.passes(500)
    assert heard == [said], "once"
    desk.send("done", id="another")
    pump()
    note = desk.card.choices.note.geometry()
    assert note.x() - desk.button("Undo both").geometry().right() - 1 == 18
    assert desk.button("Got it").x() - note.right() - 1 == 18, "all as usual"


def test_nobody_holds_it_for_ever(desk: Desk) -> None:
    """A pointer that was left there, perhaps."""

    desk.send("undone", ends=desk.now + 10_000, settled=False)
    until(lambda: not desk.card._presence.moving)
    point_at(desk.card)
    desk.passes(10_000 + MINUTE - 1)
    assert not desk.leaves()
    desk.passes(1)
    assert desk.leaves()


def test_it_does_not_go_from_under_somebody_who_is_there_with_the_keyboard(desk: Desk) -> None:
    """The Return that is on its way would land behind it as well."""

    desk.send("undone", ends=desk.now + 10_000)
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    desk.passes(10_000)
    assert not desk.leaves()
    desk.passes(MINUTE)
    assert desk.leaves()


@pytest.mark.parametrize("clicks", [False, True])
def test_nor_when_its_button_has_gone_from_under_them(desk: Desk, clicks: bool) -> None:
    """A click in between takes the ring away, and not the keyboard."""

    desk.send("both", ends=desk.now + 10_000)
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    if clicks:
        desk.click("Why this?")
    assert is_by_key(desk.button("Do both")) is not clicks
    desk.passes(10_000)
    desk.passes(500)
    assert not desk.leaves() and QApplication.focusWidget() is desk.card


def test_somebody_who_works_elsewhere_does_not_hold_it(desk: Desk) -> None:
    window = shown(QLineEdit())
    desk.send("undone", ends=desk.now + 10_000)
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    window.activateWindow()
    until(window.isActiveWindow)
    desk.passes(10_000)
    assert desk.leaves()


def test_what_is_gone_goes(desk: Desk) -> None:
    desk.send("both")
    desk.gone()
    assert desk.leaves() and desk.said == []


def test_what_is_gone_under_the_pointer_cannot_be_agreed_to(desk: Desk) -> None:
    desk.send("both")
    until(lambda: not desk.card._presence.moving)
    point_at(desk.button("Do both"))
    desk.gone()
    assert not desk.leaves() and "Do both" not in words(desk.card) and "Too late." in words(desk.card)
    desk.click("Not now")
    assert desk.leaves()


def test_when_cortex_is_gone_so_is_the_card(desk: Desk) -> None:
    desk.send("done")
    desk.click("Undo both")
    desk.card.forget()
    assert desk.leaves() and not desk.card._answer.on
    desk.rev = 0
    desk.send("both")
    assert not desk.leaves() and desk.card.title.text().startswith("The same error"), (
        "another Cortex counts its documents anew"
    )


@pytest.mark.parametrize("close", [QWidget.close, QWidget.hide])
def test_a_card_that_was_closed_from_outside_stays_closed(desk: Desk, close: Any) -> None:
    """The app does that when it ends. No timer brings the card back, and nothing is reported."""

    desk.send("both")
    desk.click("Do both")
    close(desk.card)
    assert not desk.card._next_look.isActive()
    desk.nobody_answers()
    assert not desk.card.isVisible()
    desk.send("both")
    QTest.keyClick(desk.card, Qt.Key.Key_Escape)
    assert not desk.card.isVisible() and [said.act for said in desk.said] == ["do"]
    desk.send("done")
    assert desk.card.isVisible(), "that is news"


def test_a_card_that_was_closed_while_it_waited_does_not_wait_for_ever(desk: Desk) -> None:
    desk.send("both")
    desk.click("Do both")
    desk.card.close()
    desk.nobody_answers()
    assert desk.card.focus_for_review() and "Cortex didn’t answer." in words(desk.card)
    desk.click("Do both")
    assert [said.act for said in desk.said] == ["do", "do"]


def test_nothing_is_shown_while_others_see_the_screen(desk: Desk) -> None:
    desk.send("done")
    desk.card.hide_words(True)
    assert desk.leaves()
    until(lambda: not desk.card.isVisible())
    desk.send("undone")
    assert not desk.card.isVisible() and not desk.card.focus_for_review()
    desk.card.hide_words(False)
    assert desk.card.isVisible() and desk.card.title.text() == "Undone."


def test_it_rests_while_it_is_there_and_after_it_has_gone(desk: Desk) -> None:
    desk.send("done", ends=desk.now + 260_000)
    until(lambda: not (desk.card._presence.moving or desk.card.stops.steps[-1].ring.moving))
    assert_at_rest(desk.card)
    desk.card.forget()
    until(lambda: not desk.card.isVisible())
    assert_at_rest(desk.card)


# -- the keyboard -----------------------------------------------------------


def test_it_can_be_asked_for_and_operated_without_a_pointer(desk: Desk) -> None:
    window = shown(QLineEdit())
    until(window.isActiveWindow)
    desk.send("both")
    assert desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    assert QApplication.focusWidget() is desk.button("Do both")
    assert focus.ring_of(desk.button("Do both")).isVisible()
    assert [one.words for one in chain(desk.card)] == ["Do both", "Not now", "Why this?"]  # type: ignore[attr-defined]
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert [said.act for said in desk.said] == ["do"]


@pytest.mark.parametrize("by_key", [True, False])
def test_whoever_is_here_with_the_keyboard_stays_here(desk: Desk, by_key: bool) -> None:
    """From one phase to the next, also through one that has nothing to press."""

    desk.send("both")
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    if by_key:
        QTest.keyClick(desk.button("Do both"), Qt.Key.Key_Space)
    else:
        desk.click("Do both")
    desk.send("working")
    assert QApplication.focusWidget() not in desk.card.choices.buttons
    desk.send("done")
    undo = desk.button("Undo both")
    assert QApplication.focusWidget() is undo
    assert (focus.ring_of(undo).around is undo) is by_key
    desk.send("done", note="for three more minutes")
    assert QApplication.focusWidget() is undo


def test_nobody_else_is_brought_to_the_buttons(desk: Desk) -> None:
    desk.send("both")
    desk.send("done")
    assert desk.card.focusWidget() in (None, desk.card)


def test_the_keyboard_does_not_land_on_the_opposite(desk: Desk) -> None:
    """It was at "Do both", and VS Code goes away. The next Return is not a "Not now"."""

    desk.send("both")
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    desk.send("both", main=None, note="VS Code isn’t connected.")
    at = QApplication.focusWidget()
    assert at is desk.card
    QTest.keyClick(at, Qt.Key.Key_Return)
    assert desk.said == [] and not desk.leaves()
    QTest.keyClick(at, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is desk.button("Not now"), "now they have gone there themselves"
    desk.send("both")
    assert QApplication.focusWidget() is desk.button("Not now"), "and stay"


def test_it_comes_back_to_the_main_button_when_that_comes_back(desk: Desk) -> None:
    desk.send("both")
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    desk.send("both", main=None, note="VS Code isn’t connected.")
    desk.send("both")
    do = desk.button("Do both")
    assert QApplication.focusWidget() is do and focus.ring_of(do).around is do


def test_whoever_asks_while_cortex_is_at_work_arrives_when_there_is_a_button(desk: Desk) -> None:
    desk.send("working")
    assert desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    desk.send("done")
    undo = desk.button("Undo both")
    assert QApplication.focusWidget() is undo and focus.ring_of(undo).isVisible()


def test_the_keyboard_goes_to_the_main_button_when_its_own_means_something_else(desk: Desk) -> None:
    desk.send("both")
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    desk.button("Not now").setFocus(Qt.FocusReason.TabFocusReason)
    desk.send("uncertain")
    assert QApplication.focusWidget() is desk.button("Undo"), "and not “Got it”"


def test_there_is_nothing_to_ask_for_without_a_suggestion(desk: Desk) -> None:
    card = desk.card
    assert not card.can_be_asked_for and not card.focus_for_review() and not card.isVisible()
    desk.send("both")
    assert card.can_be_asked_for
    card.hide_words(True)
    assert not card.can_be_asked_for
    card.hide_words(False)
    desk.gone()
    assert not card.can_be_asked_for and not card.focus_for_review()


@pytest.mark.parametrize(("name", "acts"), [("both", ["not_now"]), ("undone", ["close"]), ("done", []), ("working", [])])
def test_escape_puts_it_away(desk: Desk, name: str, acts: list[str]) -> None:
    desk.send(name)
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    QTest.keyClick(desk.card, Qt.Key.Key_Escape)
    assert desk.leaves() and [said.act for said in desk.said] == acts


def test_escape_on_a_card_that_is_going_says_nothing_more(desk: Desk) -> None:
    desk.send("both")
    until(lambda: not desk.card._presence.moving)
    desk.click("Not now")
    assert desk.card.isVisible(), "it still fades"
    QTest.keyClick(desk.card, Qt.Key.Key_Escape)
    assert [said.act for said in desk.said] == ["not_now"]


def test_what_escape_has_put_away_can_still_be_undone(desk: Desk) -> None:
    desk.send("done")
    QTest.keyClick(desk.card, Qt.Key.Key_Escape)
    until(lambda: not desk.card.isVisible())
    desk.send("done", note="for three more minutes")
    assert not desk.card.isVisible()
    assert desk.card.focus_for_review() and "for three more minutes" in words(desk.card)
    until(desk.card.isActiveWindow)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert [said.act for said in desk.said] == ["undo"], "at once: they have asked for it"


def test_it_begins_anew_for_the_next_one_who_asks(desk: Desk) -> None:
    """The keyboard was at "Not now" when the last one went."""

    window = shown(QLineEdit())
    desk.send("both")
    desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    desk.button("Not now").setFocus()
    desk.click("Not now")
    until(lambda: not desk.card.isVisible())
    window.activateWindow()
    until(window.isActiveWindow)
    desk.send("both", id="another")
    assert desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    assert QApplication.focusWidget() is desk.button("Do both")


# -- over other programs' windows --------------------------------------------


@pytest.mark.parametrize("apart", [True, False])
def test_it_takes_the_keyboard_without_bringing_cortex_to_the_front(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, apart: bool
) -> None:
    """Qt brings the whole program there with a window that is raised. Where macOS does not know
    a window that stands apart, that is the only way to the keyboard."""

    raised: list[bool] = []
    monkeypatch.setattr(over_others, "stand_apart", lambda _sheet: apart)
    monkeypatch.setattr(FloatingSheet, "raise_", lambda _: raised.append(True), raising=False)
    desk.send("both")
    assert desk.card.focus_for_review()
    until(desk.card.isActiveWindow)
    assert raised == ([] if apart else [True])


def test_it_goes_quietly(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """What macOS has to be told lies around the moment in which the window goes, after the fade."""

    seen: list[tuple[str, bool]] = []

    @contextmanager
    def gone_quietly(before: object) -> Iterator[None]:
        assert before is None
        seen.append(("before", desk.card.isVisible()))
        yield
        seen.append(("after", desk.card.isVisible()))

    monkeypatch.setattr(over_others, "gone_quietly", gone_quietly)
    desk.send("both")
    assert seen == []
    desk.gone()
    until(lambda: not desk.card.isVisible())
    assert seen == [("before", True), ("after", False)]


def test_a_click_takes_the_keyboard_from_nobody(desk: Desk) -> None:
    """Not from another window of Cortex either. Qt would hand it to whatever is clicked."""

    typing = QLineEdit()
    window = shown(typing)
    typing.setFocus()
    until(window.isActiveWindow)
    desk.send("both")
    window.activateWindow()
    until(window.isActiveWindow)
    for words_on_it in ("Why this?", "Do both"):
        desk.click(words_on_it)
        assert window.isActiveWindow() and QApplication.focusWidget() is typing
        assert desk.card.focusWidget() not in desk.card.choices.buttons
    assert [said.act for said in desk.said] == ["do"]


# -- more than fits ---------------------------------------------------------


def test_what_is_higher_than_the_screen_scrolls_and_the_next_one_begins_at_the_top(desk: Desk) -> None:
    steps = [{"id": str(number), "text": LONG, "where": "", "state": "proposed"} for number in range(20)]
    desk.send("both", steps=steps)
    room, bar = desk.card.screen().availableGeometry(), desk.card.page.verticalScrollBar()
    pump()
    assert desk.card.height() == room.height() - 32 and bar.maximum() > 0
    assert_nothing_clipped(desk.card)
    bar.setValue(bar.maximum())
    desk.send("both", steps=steps, note="x")
    assert bar.value() > 0, "the same one stays where it was read"
    desk.send("both", steps=steps, id="another")
    assert bar.value() == 0


def test_the_facts_are_brought_into_view(desk: Desk) -> None:
    steps = [{"id": str(number), "text": LONG, "where": "", "state": "proposed"} for number in range(20)]
    desk.send("both", steps=steps)
    pump()
    bar = desk.card.page.verticalScrollBar()
    bar.setValue(bar.maximum())
    before = bar.value()
    desk.card.choices.why.click()
    pump()
    facts = desk.card.facts
    bottom = facts.mapTo(desk.card, QPoint(0, facts.height())).y()
    assert bar.value() > before and bottom <= desk.card.height()
    bar.setValue(0)
    desk.card.choices.why.click()
    pump()
    assert bar.value() == 0, "and nothing moves when they go"
