"""The daemon sends a whole document after every change. What it says a second time costs nothing."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.mark import Brand
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.rows import Entries, Item, Row
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.ui.stops import Stop, Stops
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.ui.timetable import Hours, Timetable
from cortex.libs.schemas.views import DayView
from cortex.tests.support.desktop import counted, pump, shown, until

VIEWS = Path(__file__).resolve().parents[4] / "contracts" / "views.json"


def day() -> DayView:
    """Another object each time, as after a message."""

    return DayView.model_validate(json.loads(VIEWS.read_text(encoding="utf-8"))["day"]["two Macs"])


def every_part() -> dict[str, tuple[QWidget, Callable[[], object]]]:
    """Each with what a view tells it."""

    text, live, button, busy = Text(), LiveText(), Button("Undo", "marked"), Button("Undo", "marked")
    state, notice, goal, switch = StateView("One moment."), Notice(), Field("Goal"), Switch()
    row, entries, stops = Row("Goals"), Entries(), Stops("What it changes")
    places, brand = Places(["Today", "Days"], "Places"), Brand("Cortex")
    table, hours, first = Timetable(day().table, "window"), Hours(day().table), FirstLook({FirstLook.KEY: "today"})
    return {
        "Text": (text, lambda: text.setText("Two hours ten")),
        "LiveText": (live, lambda: live.tell("14:26", "fourteen twenty-six")),
        "Button": (button, lambda: (button.setText("Undo both"), button.set_busy(False))),
        "Button, waiting": (busy, lambda: busy.set_busy(True, "Taking back…")),
        "StateView": (state, lambda: state.tell("Nothing yet.", "Your days will be listed here.", "Start")),
        "Notice": (notice, lambda: notice.tell("Cortex can’t reach the other Mac.", "Try again")),
        "Field": (goal, lambda: goal.show_text("finish the failing parser test")),
        "Switch": (switch, lambda: switch.setChecked(True)),
        "Row": (row, lambda: row.set_help("Shared with your other Macs.")),
        "Entries": (entries, lambda: entries.set_items([Item("a", "parser.py", "VS Code")])),
        "Stops": (stops, lambda: stops.set_stops([Stop("a", "Show parser.py", "VS Code", "half")])),
        "Places": (places, lambda: places.go(1)),
        "Brand": (brand, lambda: brand.set_held(True)),
        "Timetable": (table, lambda: (table.set_table(day().table, held=True), table.draw_itself(first, "today"))),
        "Hours": (hours, lambda: hours.set_table(day().table)),
    }


def test_what_a_part_is_told_again_draws_nothing_and_moves_nothing(stillness: None) -> None:
    parts = every_part()
    shown(*(part for part, _ in parts.values()), height=1200)
    for _, tell in parts.values():
        tell()
    # After a moment the button says that it waits. On a busy Mac that came in the middle of what follows.
    waiting = parts["Button, waiting"][0]
    until(lambda: not waiting.isEnabled())
    pump()
    costly = {}
    for name, (_, tell) in parts.items():
        with counted() as count:
            tell()
            pump()
        if count.who:
            costly[name] = count.who
    assert costly == {}
