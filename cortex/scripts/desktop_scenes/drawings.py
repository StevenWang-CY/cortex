"""The two drawings, in every state of ``contracts/views.json``: the day as lines, a change as stops."""

from __future__ import annotations

from collections.abc import Iterator
from functools import partial

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.rows import Entries, Item
from cortex.apps.desktop_shell.ui.stops import Stop, Stops
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.timetable import Hours, Timetable
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.suggestion.card import RINGS
from cortex.libs.schemas.views import DaysView, DayView, SuggestionView
from cortex.scripts.desktop_scenes import Scene, board, documents


def scenes() -> Iterator[Scene]:
    for name, document in documents("day").items():
        day = DayView.model_validate(document)
        yield Scene(f"timetable, {name}", partial(_day, day), view=True)
        yield Scene(f"timetable as a page, {name}", partial(_wide_day, day), view=True)
    for name, document in documents("days").items():
        days = DaysView.model_validate(document)
        yield Scene(f"days, {name}", partial(_days, days), view=True)
    for name, document in documents("suggestion").items():
        suggestion = SuggestionView.model_validate(document)
        yield Scene(f"stops, {name}", partial(_stops, suggestion), view=True)


def _day(view: DayView) -> QWidget:
    """A window's timetable, the rows under it, and the week."""

    held = view.quieted is not None and view.quieted.kind != "quiet"
    window = AppWindow("Gallery", (400, 100))
    column = Column(window, side=24, top=12, bottom=20)
    column.put(Timetable(view.table, "window", margin=24, held=held), side=0)
    rows = Entries()
    column.put(rows, 12)
    if not view.hide_words:
        rows.set_items([
            Item(row.id, row.title, row.note or row.detail, opens=row.note is None)
            for row in view.pick_up
        ])
    for past in view.week:
        column.put(Text(f"{past.label}, {past.total}", "label", "ink_2"), 12)
        column.put(Timetable(past.table, "small"), 2)
    window.set_size((400, column.heightForWidth(400)))
    return window


def _wide_day(view: DayView) -> QWidget:
    held = view.quieted is not None and view.quieted.kind != "quiet"
    return board(Timetable(view.table, "page", margin=56, held=held), width=1200, side=0)


def _days(view: DaysView) -> QWidget:
    parts: list[QWidget] = [Hours(view.days[0].table)]
    for day in view.days:
        parts += [Text(f"{day.label}, {day.total}", "row"), Timetable(day.table, "small")]
    return board(*parts, width=560, gap=8)


def _stops(view: SuggestionView) -> QWidget:
    stops = Stops("What it changes")
    stops.set_stops([
        Stop(step.id, step.text, step.where, RINGS[step.state], step.state)
        for step in view.steps
    ])
    return board(stops, width=380, side=22)
