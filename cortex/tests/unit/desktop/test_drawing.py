"""What all parts have in common: what they are told is there to be read, smooth, and drawn when it changes."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import DAY, theme
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.breath import Breath, Phase
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.mark import WIDTH, Brand
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.rows import Entries, Item, Row
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.ui.stops import Route, Stop, Stops
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Marked, Text
from cortex.apps.desktop_shell.ui.timetable import Hours, Timetable
from cortex.apps.desktop_shell.ui.window import FloatingSheet
from cortex.libs.schemas.views import DayView
from cortex.libs.schemas.views import Timetable as Table
from cortex.tests.support.desktop import (
    Painted,
    assert_nothing_clipped,
    assert_readable,
    inked,
    picture,
    pump,
    shown,
    until,
)
from cortex.tests.support.reading import read

VIEWS = json.loads((Path(__file__).resolve().parents[4] / "contracts" / "views.json").read_text(encoding="utf-8"))
SLOW = [Phase("up", 4), Phase("down", 6)]


def table(name: str) -> Table:
    return DayView.model_validate(VIEWS["day"][name]).table


def stops(*filling: str) -> Stops:
    made = Stops("What it changes")
    made.set_stops([Stop(str(at), "Show parser.py", "VS Code", one) for at, one in enumerate(filling)])  # type: ignore[arg-type]
    return made


def route(here: int) -> Route:
    made = Route(["What it does", "Claude", "Another Mac"], "First steps")
    made.show_at(here, done=range(here))
    return made


def ring_of_the_day(day: QWidget) -> QRect:
    assert isinstance(day, Timetable)
    x, y = day.drawing().marks[0]
    return QRect(round(x) - 8, round(y) - 22, 16, 16)


def dot(breath: QWidget) -> QRect:
    assert isinstance(breath, Breath)
    return breath._around(breath._moment)


def corner(_part: QWidget) -> QRect:
    return QRect(0, 0, 5, 5)


def refused() -> Field:
    made = Field("Relay", "relay.example", label="Relay")
    made.refuse("That is not an address.")
    return made


def notice() -> QWidget:
    """It comes up when it is told something, and a part without a place would be a window."""

    place, made = QWidget(), Notice()
    Column(place).put(made)
    made.tell("Not saved.", "Try again")
    return place


def question() -> Ask:
    made = Ask("4 an hour", "How many in an hour", [("2 an hour", 2)], "Keep it")
    made.open()
    return made


def entries() -> Entries:
    made = Entries()
    made.set_items([Item("a", "parser.py", "VS Code")])
    return made


TOLD: dict[str, tuple[Callable[[], QWidget], set[str]]] = {
    "a setting": (
        lambda: Row("Goals", "Shared with your other Macs.", Switch(True)),
        {"Goals", "Shared with your other Macs."}),
    "a Mac": (
        lambda: Row("MacBook Pro", "Speaks for Cortex", Button("Rename"), role="head", marked="you are here"),
        {"MacBook Pro", "you are here", "Speaks for Cortex", "Rename"}),
    "a fact": (lambda: Row("Sends", "", Text("nothing")), {"Sends", "nothing"}),
    "a state": (
        lambda: StateView("Cortex isn’t running.", "Your day so far is safe.", "Start Cortex"),
        {"Cortex isn’t running.", "Your day so far is safe.", "Start Cortex"}),
    "a notice": (notice, {"Not saved.", "Try again"}),
    "a refused text": (refused, {"Relay", "relay.example", "That is not an address."}),
    "an empty field": (lambda: Field("Code", hint="16 letters"), {"16 letters"}),
    "a stop": (lambda: stops("open"), {"Show parser.py", "VS Code"}),
    "an entry": (entries, {"parser.py", "VS Code"}),
    "a way": (lambda: route(1), {"What it does", "Claude", "Another Mac"}),
    "places": (lambda: Places(["Today", "Days"], "Places", across=True), {"Today", "Days"}),
    "a question": (question, {"2 an hour", "Keep it"}),
    "the head": (lambda: Brand("Cortex"), {"Cortex"}),
}


@pytest.mark.parametrize("what", TOLD)
def test_all_that_a_part_is_told_can_be_read(what: str) -> None:
    """In the picture of the window, and nothing besides."""

    make, words = TOLD[what]
    window = shown(make(), height=200)
    assert {one.words for one in read(window)} == words
    assert_nothing_clipped(window)
    assert_readable(window)


def test_what_stands_on_a_sheet_has_the_sheet_behind_it() -> None:
    sheet, step, goal = FloatingSheet("Suggestion"), stops("open"), Field("Goal", "finish")
    sheet.column.put(step)
    sheet.column.put(goal, 20)
    sheet.appear()
    until(lambda: sheet.windowOpacity() == 1)
    ring = picture(step.steps[0]).copy(0, 0, 11, step.steps[0].height())
    centre = inked(ring).center()
    assert ring.pixelColor(5, centre.y()) == DAY.sheet, "in the ring"
    assert picture(goal.line).pixelColor(goal.line.width() - 2, 2) == DAY.sheet, "behind the words"


def test_the_mark_stands_in_the_middle_of_the_capital_beside_it() -> None:
    brand = Brand("H")
    shown(brand)
    for held in (False, True):
        brand.set_held(held)
        image = picture(brand)
        mark, letter = inked(image.copy(0, 0, WIDTH, image.height())), inked(image.copy(WIDTH, 0, 40, image.height()))
        assert abs(mark.center().y() - letter.center().y()) <= 1
        assert abs(letter.bottom() + 1 - brand.baseline) <= 1, "and the capital on its line"


@pytest.mark.parametrize(("make", "where"), [
    (lambda: Button("Pause", "main"), corner), (lambda: Button("Undo", "marked"), corner),
    (lambda: Marked("you are here"), corner), (lambda: Switch(True), corner),
    (lambda: Brand("Cortex"), lambda brand: QRect(0, 0, 19, brand.height())),
    (lambda: stops("full"), lambda list_: QRect(0, 0, 11, list_.height())),
    (lambda: route(1), lambda _way: QRect(0, 46, 24, 46)),
    (lambda: Timetable(table("two Macs"), "window", margin=24), ring_of_the_day),
    (lambda: Breath(SLOW, "One breath"), dot),
    (lambda: Breath(SLOW, "One breath"), lambda breath: QRect(breath.width() // 5, 0, 12, breath.height())),
], ids=["main", "marked", "highlighter", "switch", "mark", "stop", "route", "day", "dot", "breath"])
def test_what_is_round_is_smooth(make: Callable[[], QWidget], where: Callable[[QWidget], QRect]) -> None:
    """On a screen with one pixel for each point it would look like stairs."""

    part = make()
    shown(part, height=300)
    piece = picture(part).copy(where(part))
    seen = {piece.pixel(x, y) for x in range(piece.width()) for y in range(piece.height())}
    known = {colour.rgb() for one in fields(DAY) if isinstance(colour := getattr(DAY, one.name), QColor)}
    assert seen & known and seen - known, "nothing between the colours: there are only hard edges"


@pytest.mark.parametrize(("make", "down"), [
    (lambda: Button("Undo", "marked"), lambda button: (button.width() // 2, range(0, 4))),
    (lambda: Marked("you are here"), lambda words: (words.width() // 2, range(0, 2))),
    (lambda: route(0), lambda _way: (12, range(8, 15))),
    (lambda: Breath(SLOW, "One breath"), lambda breath: (dot(breath).center().x(), range(dot(breath).top(), dot(breath).center().y() - 4))),
], ids=["button", "words", "route", "dot"])
def test_the_highlighter_has_no_outline(
    make: Callable[[], QWidget], down: Callable[[QWidget], tuple[int, range]]
) -> None:
    """Qt begins every drawing with a pen of ink in its hand."""

    part = make()
    shown(part, height=300)
    if isinstance(part, Breath):
        part.go_to(5.0)
    image, (x, rows) = picture(part), down(part)
    seen = [image.pixelColor(x, y) for y in rows]
    assert DAY.mark in seen and min(colour.lightness() for colour in seen) >= DAY.mark.lightness()


CHANGES: dict[str, tuple[Callable[[], QWidget], Callable[..., object]]] = {
    "a button that waits": (lambda: Button("Undo", "marked"), lambda one: one.set_busy(True)),
    "a stop with other words": (
        lambda: stops("full"), lambda one: one.set_stops([Stop("0", "Show another", "VS Code", "full")])),
    "a stop that is done": (
        lambda: stops("open"), lambda one: one.set_stops([Stop("0", "Show parser.py", "VS Code", "full")])),
    "a question that is answered": (lambda: route(0), lambda one: one.show_at(0, done=(2,))),
    "a day some minutes later": (
        lambda: Timetable(table("two Macs"), "window"), lambda one: one.set_table(table("the day after"))),
    "a day on hold": (
        lambda: Timetable(table("two Macs"), "window"), lambda one: one.set_table(table("two Macs"), held=True)),
    "other hours": (lambda: Hours(table("two Macs")), lambda one: one.set_table(table("day ended"))),
    "the mark on hold": (lambda: Brand("Cortex"), lambda one: one.set_held(True)),
    "a switch": (lambda: Switch(False), lambda one: one.setChecked(True)),
    "a place": (lambda: route(0), lambda one: one.stops[2].click()),
}


@pytest.mark.parametrize("what", CHANGES)
def test_a_change_is_drawn(what: str, stillness: None) -> None:
    """Of the same size as before, so that nothing else has it drawn."""

    make, change = CHANGES[what]
    part = make()
    window = shown(part, height=300)
    pump()
    painted = [Painted(one) for one in (part, *part.findChildren(QWidget)) if one.isVisible()]
    before = window.size()
    change(part)
    pump()
    assert any(one.boxes for one in painted) and window.size() == before


def test_the_line_under_a_field_is_drawn_when_the_keyboard_comes_and_goes() -> None:
    goal, elsewhere = Field("Goal"), Button("One")
    shown(goal, elsewhere)
    painted = Painted(goal._rule)
    for part in (goal.line, elsewhere, goal.line):
        painted.boxes.clear()
        part.setFocus()
        pump()
        assert painted.boxes


def test_everything_is_drawn_anew_when_the_day_ends() -> None:
    row = Row("Sounds", "When it speaks.", Switch(True))
    parts = [
        Text("Today"), Button("Pause"), Field("Goal", "finish"), entries(), row, stops("full"), route(1),
        Timetable(table("two Macs"), "window"), Hours(table("two Macs")), Brand("Cortex"),
    ]
    shown(*parts, height=700)
    painted = [Painted(one) for part in parts for one in (part, *part.findChildren(QWidget)) if one.isVisible()]
    theme().show("night")
    pump()
    asleep = [type(one.parent()).__name__ for one in painted if not one.boxes]
    assert asleep == [] and len(painted) > 15


def test_a_ring_of_the_keyboard_is_drawn_where_it_comes() -> None:
    one, two = Button("One"), Button("Two")
    window = shown(one, two)
    painted = Painted(window)
    for part in (one, two):
        painted.boxes.clear()
        part.setFocus(Qt.FocusReason.TabFocusReason)
        pump()
        around = part.geometry().adjusted(-5, -5, 5, 5)
        assert any(box.contains(around) for box in painted.boxes)
