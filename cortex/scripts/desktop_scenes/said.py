"""A stretch of the day's line was pressed, on Today and on a day of the list."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from functools import partial
from typing import Final

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views.keyboard import give_keyboard
from cortex.apps.desktop_shell.views.said import HowItWas
from cortex.apps.desktop_shell.views.today.page import TodayPage
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import DaysView
from cortex.scripts.desktop_scenes import CHINESE, LONG, Scene, documents
from cortex.scripts.desktop_scenes import days as of_days
from cortex.scripts.desktop_scenes import today as of_today
from cortex.scripts.generate_view_contracts import CALENDAR, ORDINARY
from cortex.services.presentation.day import compose_day, compose_days

Then = Callable[[HowItWas], object]
_ERROR, _PIECE, _HOURS = 0, 2, 3
"""Which part of the day of the contract."""
_NOT_ONE_THING: Final = replace(
    ORDINARY, pieces=ORDINARY.pieces[:1],
    readings=[one for one in ORDINARY.readings if one.at <= ORDINARY.pieces[-1].start],
)
"""The same day once somebody has said so of its last piece."""


def scenes() -> Iterator[Scene]:
    def nothing(slip: HowItWas) -> None:
        pass

    ways: tuple[tuple[str, int, Then], ...] = (
        ("in one piece", _PIECE, nothing), ("the same error", _ERROR, nothing), ("the hours", _HOURS, nothing),
        ("waiting", _PIECE, _wait), ("not taken", _PIECE, _in_vain),
    )
    for name, part, then in ways:
        yield Scene(f"said, {name}", partial(_today, "two Macs", part, then), view=True)
        yield Scene(f"said, {name}, on a day", partial(_day, part, then), view=True)
    yield Scene("said, heard", partial(_today, "two Macs", _PIECE, nothing, heard=True), view=True)
    yield Scene("said, heard, on a day", partial(_day, _PIECE, nothing, heard=True), view=True)
    yield Scene("said, with the keyboard on the line", partial(_with_the_keyboard, "two Macs", 0), view=True)
    yield Scene("said, with the keyboard on the evening", partial(_with_the_keyboard, "day ended", 2), view=True)
    yield Scene("said, on one Mac", partial(_today, "one Mac", _PIECE, nothing), view=True)
    for language, words in (("long", LONG), ("Chinese", CHINESE)):
        yield Scene(f"said, {language} words", partial(_in, words), view=True)
    yield Scene("said, while paused", partial(_today, "paused", _PIECE, nothing), view=True)
    yield Scene("said, on a narrow day", partial(_day, _PIECE, nothing, size=of_days.NARROW), view=True)


def _wait(slip: HowItWas) -> None:
    slip.answers[0].click()
    for button in slip.answers:
        button.notice()


def _in_vain(slip: HowItWas) -> None:
    slip.answers[0].click()
    for waiting in slip.findChildren(Waiting):
        waiting.give_up()


def _with_the_keyboard(state: str, steps: int) -> QWidget:
    """It has come to the line by Tab, and so many stretches further by the arrows."""

    def go(made: TodayPage) -> None:
        stop = next(stretch for stretch in made.timetable.stretches if stretch.is_the_stop)
        give_keyboard(stop, by_key=True)
        for _ in range(steps):
            made.timetable.go(1)

    return of_today._after(state, go)


def _in(words: str) -> QWidget:
    """Every sentence as long as it could be, or in another script."""

    view = of_today.day("two Macs")
    parts = list(view.table.parts)
    parts[_PIECE] = parts[_PIECE].model_copy(update={
        "said": words, "words": tuple(word.model_copy(update={"label": words}) for word in parts[_PIECE].words),
    })
    made = of_today.page(view.model_copy(update={"table": view.table.model_copy(update={"parts": tuple(parts)})}))
    made.timetable.press(made.timetable.parts[_PIECE])
    return of_today.shown(made)


def _today(state: str, part: int, then: Then, *, heard: bool = False) -> QWidget:
    def press(made: TodayPage) -> None:
        made.timetable.press(made.timetable.parts[part])
        then(made.how_it_was)
        if heard:
            made.how_it_was.answers[0].click()
            made.apply_day(compose_day(_NOT_ONE_THING, CALENDAR, rev=2))

    return of_today._after(state, press)


def _day(
    part: int, then: Then, *, heard: bool = False, size: tuple[int, int] = of_days.DaysPage.SIZE
) -> QWidget:
    window, page = of_days._window(DaysView.model_validate(documents("days")["some days"]), size)
    page.open_day("2026-12-22")
    page.apply_day_report("2026-12-22", of_days.TODAY)
    page.day.table.press(page.day.table.parts[part])
    then(page.day.how_it_was)
    if heard:
        page.day.how_it_was.answers[0].click()
        page.apply_days(compose_days(_NOT_ONE_THING, CALENDAR, limit=4))
    return window
