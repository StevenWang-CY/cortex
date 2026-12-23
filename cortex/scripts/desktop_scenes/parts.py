"""The parts, each by itself."""

from __future__ import annotations

from collections.abc import Iterator
from functools import partial
from typing import get_args

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QRadioButton,
    QSpinBox,
    QTimeEdit,
    QWidget,
)

from cortex.apps.desktop_shell.theme.typeface import Role
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.breath import Breath, Phase
from cortex.apps.desktop_shell.ui.button import Button, ButtonKind
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.mark import Brand
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.rule import Rule
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.ui.stops import Route
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.ui.window import AppWindow, FloatingSheet
from cortex.scripts.desktop_scenes import CHINESE, LONG, Scene, board


def scenes() -> Iterator[Scene]:
    yield Scene("type", _type, foreign=True)
    yield Scene("buttons", _buttons)
    yield Scene("ask", _ask, view=True)
    yield Scene("ask, open", partial(_ask, open_it=True), view=True)
    yield Scene("fields", _fields, view=True, foreign=True)
    yield Scene("settings", _settings, view=True)
    yield Scene("what the system draws", _native, view=True, foreign=True)
    yield Scene("facts", _facts, view=True)
    yield Scene("notice", _notice, view=True)
    yield Scene("nothing to show", _nothing, view=True)
    yield Scene("places", _places, view=True)
    yield Scene("page that scrolls", _long_page, view=True)
    yield Scene("sheet", _sheet, view=True)
    yield Scene("sheet, too high", partial(_sheet, facts=60), view=True)
    for here in (0, 2, 4):
        yield Scene(f"route, stop {here + 1}", partial(_route, here), view=True)
    for second in (0.0, 2.4, 9.0):
        yield Scene(f"breath, {second:.0f} s", partial(_breath, second), view=True)
    yield Scene("breath, by day too", partial(_breath, 6.0, by_night=False), view=True)


def _stack(*parts: QWidget) -> QWidget:
    """Rows that belong together, one directly under the other."""

    whole = QWidget()
    column = Column(whole)
    for part in parts:
        column.put(part)
    return whole


def _bar(*parts: QWidget, far: QWidget | None = None) -> Bar:
    bar = Bar()
    for part in parts:
        bar.put(part)
    if far is not None:
        bar.put(far, far=True)
    return bar


def _type() -> QWidget:
    parts: list[QWidget] = [Text("The same error, nine times", role) for role in get_args(Role)]
    parts += [
        Text(LONG, "lead", most=3), Text(CHINESE, "lead"), Text(LONG, "body", "ink_2"),
        Text(f"Go to {CHINESE} 🎉", "row", "ink_3"),
    ]
    return board(*parts)


def _buttons() -> QWidget:
    bars = []
    for kind in get_args(ButtonKind):
        rest, over, down, busy, off = (Button("Do it", kind) for _ in range(5))
        over.setAttribute(Qt.WidgetAttribute.WA_UnderMouse)
        down.setDown(True)
        busy.set_busy(True, "Doing it…")
        off.setEnabled(False)
        bars.append(_bar(rest, over, down, busy, off))
    ringed = Button("Reached by Tab", "main")
    window = board(*bars, _bar(ringed), width=480)
    window.show()
    QApplication.processEvents()
    ringed.setFocus(Qt.FocusReason.TabFocusReason)
    return window


def _ask(*, open_it: bool = False) -> QWidget:
    answers = [("15 min", 15), ("1 hour", 60), ("Today", 0), ("Until I say", None)]
    ask = Ask("Pause", "Pause for how long", answers, "Keep going", kind="main")
    stay = Button("Stay on this")
    ask.opened.connect(stay.setHidden)
    window = board(_bar(ask, stay))
    if open_it:
        ask.open()
    return window


def _fields() -> QWidget:
    trouble = Field("Address", "relay.example", label="Relay")
    trouble.refuse("That is not an address. One looks like relay.example.org.")
    typing = Field("Goal", f"{CHINESE}, part two", label="On now", role="head")
    window = board(
        typing, Field("Goal", "finish the failing parser test", label="On now", role="head"),
        Field("Goal", LONG, label="On now", role="head"), Field("Goal", CHINESE, role="title"),
        Field("Code", hint="16 letters"), Field("Token", "secret", label="Token", secret=True), trouble,
    )
    window.show()
    typing.setFocus()
    return window


def _settings() -> QWidget:
    off = Switch()
    off.setEnabled(False)
    return board(
        _stack(
            Row(
                "MacBook Pro", "Speaks for Cortex until you move", Button("Rename"),
                role="head", marked="you are here",
            ),
            Row("Mac Studio", "Away, last here at 14:02", Button("Unlink"), role="head"),
        ),
        Text("What they share", "head"),
        _stack(
            Row("Pause and quiet hours", "Pausing one pauses all. Always on.", Switch(True)),
            Row("Goals", "", Switch(True)),
            Row("Open tabs and file, so you can carry on elsewhere", "Kept for one day.", Switch(False)),
            Row("Not on this Mac", "The other one has no browser connected.", off),
            Row("At most", LONG, Ask("4 an hour", "How many in an hour", [("2", 2), ("4", 4)], "Keep it")),
        ),
        gap=6,
    )


def _native() -> QWidget:
    """Times, numbers and long lists. People know these controls, so they stay as they are."""

    often = QComboBox()
    often.addItems(["Every day", "On weekdays", "Never"])
    off = QSpinBox()
    off.setEnabled(False)
    return board(_stack(
        Row("Quiet from", "Until the next morning.", QTimeEdit(QTime(22, 30))),
        Row("On", "", often), Row("Days to keep", "", QSpinBox(value=30)), Row("Not here", "", off),
        QCheckBox("Start with this Mac"), QRadioButton("By the hour"),
    ))


def _facts() -> QWidget:
    facts = {
        "Sees": "your face, while Cortex is running", "Keeps": "numbers, no pictures", "Sends": "nothing",
    }
    return board(
        Text("The camera is optional.", "lead"),
        Text("Without it, everything else works the same.", "body", "ink_2"),
        _stack(*(Row(name, "", Text(fact, "body", "ink_3"), role="row") for name, fact in facts.items())),
        width=480,
    )


def _notice() -> QWidget:
    short, long = Notice(), Notice()
    window = board(short, Text("The page goes on under it.", "body", "ink_2"), long)
    short.tell("Saved.")
    long.tell("Cortex can’t reach the other Mac. What you change waits here until then.", "Try again")
    window.set_size((400, 200))
    return window


def _nothing() -> QWidget:
    return board(
        StateView("Nothing yet.", "Your days will be listed here."),
        StateView("One moment."),
        StateView("Cortex isn’t running on this Mac.", "Your day so far is safe. Start it to carry on.", "Start Cortex", kind="main"),
        gap=28,
    )


def _places() -> QWidget:
    settings = Places(
        ["General", "Interruptions", "Your Macs", "Browser and editor", "Camera", "Claude", "Privacy", "Diagnostics"],
        "Settings",
    )
    settings.go(2)
    held = Brand("Cortex")
    held.set_held(True)
    return board(
        _bar(Brand("Cortex"), far=Places(["Today", "Days", "Settings"], "Places", across=True)),
        held, Rule("edge"), settings, Rule(),
    )


def _long_page() -> QWidget:
    window = AppWindow("Gallery", (400, 320))
    whole = Column(window)
    page = Page(side=24, top=20, bottom=20)
    whole.put(page, takes_the_rest=True)
    page.column.put(Text("A page with more than fits", "lead"))
    for number in range(1, 9):
        page.column.put(Row(f"Setting {number}", "What it does.", Switch(number % 2 == 0)), 0 if number > 1 else 16)
    return window


def _sheet(facts: int = 2) -> QWidget:
    sheet = FloatingSheet("Suggestion")
    sheet.column.put(Text("The same error, nine times in ten minutes.", "title"))
    sheet.column.put(Text("TypeError in test_parser.py, line 212.", "body", "ink_2"), 7)
    sheet.column.put(_bar(Button("Do both", "main"), Button("Not now"), far=Button("Why this?")), 16)
    sheet.column.put(Rule("edge"), 12)
    for number in range(facts):
        sheet.column.put(Text(f"Reason {number + 1}.", "body", "ink_2"), 4)
    sheet.fit()
    return sheet


def _route(here: int) -> QWidget:
    names = ["What it does", "Keyboard and mouse", "Claude", "Browser and editor", "Another Mac"]
    route = Route(names, "First steps")
    route.show_at(here, done=range(here))
    return board(route, width=280)


def _breath(second: float, *, by_night: bool = True) -> QWidget:
    window = AppWindow("Gallery", (720, 420), palette="night" if by_night else None)
    column = Column(window, side=40, top=36, bottom=28)
    column.put(Text("Breathe in as it rises.", "lead"))
    column.put(Text("Three minutes. Both Macs are quiet.", "head", "ink_2"), 8)
    breath = Breath([Phase("up", 4), Phase("level", 7), Phase("down", 8)], "One breath: in, hold, out")
    column.put(breath, 24, side=0, takes_the_rest=True)
    column.put(_bar(LiveText("2:14 left", "row", "ink_2"), far=Button("End early")), 24)
    breath.go_to(second)
    return window
