"""What the app costs while nobody does anything with it, and how fast it is when somebody does."""

from __future__ import annotations

import time
from collections.abc import Iterator
from statistics import median

import pytest
from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell.window import Place
from cortex.tests.support.app import App
from cortex.tests.support.desktop import counted, passes, pump

LONG = 1.5
"""Seconds. Whatever moves by itself does so more often than that, except for the day's line, which
goes on by a minute each minute."""


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    with pytest.MonkeyPatch.context() as patch:
        app = App(tmp_path_factory.mktemp("rest"), patch).begins()
        app.reads("What are you working on?")
        yield app
        app.goes()


@pytest.mark.parametrize(
    ("place", "page"),
    [
        ("today", None), ("days", None), ("settings", "general"), ("settings", "interruptions"),
        ("settings", "programs"), ("settings", "claude"), ("settings", "privacy"),
    ],
)
def test_a_page_that_nobody_touches_does_nothing(app: App, place: Place, page: str | None) -> None:
    app.window.show_place(place, page)
    passes(1.0)
    with counted() as count:
        passes(LONG)
    assert (count.paints, count.timers, count.layouts) == (0, 0, 0), count.who


def test_a_window_that_was_closed_does_nothing_whatever_it_showed(app: App) -> None:
    app.window.show_place("settings", "diagnostics")
    app.reads("Cortex can’t notice anything yet.")
    app.window.close()
    passes(1.0)
    with counted() as count:
        passes(LONG)
    app.life.comes_back()
    assert (count.paints, count.timers, count.layouts) == (0, 0, 0), count.who


def test_the_same_day_again_is_not_drawn_again(app: App) -> None:
    """Cortex tells the day anew whenever something may be different. Mostly nothing is."""

    app.window.show_place("today")
    passes(0.5)
    assert app.mac is not None and app.loop is not None
    before = app.life.windows._shared.cortex.day.now
    with counted() as count:
        for _ in range(200):
            app.loop.call_soon_threadsafe(app.mac.parts.today.changed)
        passes(0.8)
    after = app.life.windows._shared.cortex.day.now
    assert before is not None and after is not None and after.rev >= before.rev
    assert count.paints == 0, count.who


def test_a_press_is_heard_and_answered_at_once(app: App) -> None:
    """The median of twenty goals, from the press to the letters on the screen. On an idle Mac it
    is a few milliseconds. A hundred is what nobody notices."""

    app.window.show_place("today")
    pump()
    took: list[float] = []
    for number in range(20):
        goal, began = f"Goal {number}", time.perf_counter()
        app.window.today.goal_set.emit(goal)
        while app.window.today.goal.headline.words != goal:
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 1000)
        took.append(1000 * (time.perf_counter() - began))
    assert median(took) < 100, [round(one, 1) for one in took]
    print("a press and its answer, in milliseconds:", round(median(took), 1), round(max(took), 1))
