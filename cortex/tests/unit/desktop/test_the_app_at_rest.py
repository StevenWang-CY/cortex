"""What the app costs while nobody does anything with it, and how fast it is when somebody does."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell.views.settings.page import PLACES
from cortex.apps.desktop_shell.window import Place
from cortex.services import diagnostics
from cortex.services.following import pages
from cortex.tests.support.app import App
from cortex.tests.support.desktop import close_all, counted, passes, until
from cortex.tests.support.settings import Glass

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
        # It was there before the first of these tests, so none of them has taken it away.
        close_all()


@pytest.mark.parametrize(
    ("place", "page"),
    [
        ("today", None), ("days", None), ("settings", "general"), ("settings", "interruptions"),
        ("settings", "programs"), ("settings", "focus"), ("settings", "claude"), ("settings", "privacy"),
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


@pytest.mark.parametrize(("place", "page"), [("today", None), ("settings", "diagnostics")])
def test_a_window_in_the_dock_does_nothing_and_asks_for_nothing(
    app: App, monkeypatch: pytest.MonkeyPatch, place: Place, page: str | None
) -> None:
    """Qt goes on calling it visible. macOS says that nobody sees it, and here the test does."""

    app.window.show_place(place, page)
    app.reads("Your day will draw itself here." if place == "today" else "Cortex can’t notice anything yet.")
    glass = Glass(monkeypatch)
    glass.cover(app.window, True)
    assert app.mac is not None
    parts = app.mac.parts
    until(lambda: not parts.diagnostics._windows and not parts.today._seen)
    passes(1.0)
    with counted() as count:
        passes(LONG)
    glass.cover(app.window, False)
    assert (count.paints, count.timers, count.layouts) == (0, 0, 0), count.who
    until(lambda: bool(parts.today._seen if place == "today" else parts.diagnostics._windows))


@pytest.mark.parametrize("page", [name for name, _ in PLACES])
def test_in_a_pause_no_open_page_asks_what_somebody_does(
    app: App, monkeypatch: pytest.MonkeyPatch, page: str
) -> None:
    """Whether others can see it, and whether something listens, has to be known then as well."""

    for loop in (pages, diagnostics):
        monkeypatch.setattr(loop, "EVERY", 0.02)
    mac = app.mac
    assert mac is not None
    app.there(mac.parts.quiet.hold("pause"))
    mac.played.asked.clear()
    app.window.show_place("settings", page)
    passes(0.4)
    asked = set(mac.played.asked)
    app.there(mac.parts.quiet.resume())
    assert asked <= {"others_see_it", "listeners"}


def test_the_same_day_again_is_not_drawn_again(app: App) -> None:
    """Cortex tells the day anew whenever something may be different. Mostly nothing is."""

    app.window.show_place("today")
    passes(0.5)
    assert app.mac is not None and app.loop is not None
    before = app.life.windows._shared.cortex.day.last
    with counted() as count:
        for _ in range(200):
            app.loop.call_soon_threadsafe(app.mac.parts.today.changed)
        passes(0.8)
    after = app.life.windows._shared.cortex.day.last
    assert before is not None and after is not None and after.rev >= before.rev
    assert count.paints == 0, count.who


@pytest.mark.to_the_moment
def test_a_press_is_heard_and_answered_at_once(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cortex hears it within 5 ms, and the answer is on the screen within 20. A Mac that takes longer
    for anything may take longer for this by as much.

    That is so on an idle Mac, and nobody knows how busy this one is. So what counts is the fastest of
    forty, by what the processor has done for it and by the clock. Whatever else the Mac does only
    adds to both: a slower core takes longer for the same work. But if this had become more work, or if
    anybody here waited for anything, not even one would be fast.
    """

    assert app.mac is not None
    goals, heard = app.mac.parts.goals, [Moment()]
    keep = goals.set

    async def set_it(title: str) -> None:
        heard.append(Moment())
        await keep(title)

    monkeypatch.setattr(goals, "set", set_it)
    app.window.show_place("today")
    passes(0.3)
    to_cortex, to_the_screen = [], []
    for number in range(40):
        goal, pressed = f"Goal {number}", Moment()
        app.window.today.goal_set.emit(goal)
        while app.window.today.goal.headline.words != goal:
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 1000)
        to_the_screen.append(Moment() - pressed)
        to_cortex.append(heard[-1] - pressed)
        passes(0.01)
    slower = max(1.0, min(_some_work() for _ in range(10)) / 11.3)
    for took, most in ((to_cortex, 5 * slower), (to_the_screen, 20 * slower)):
        work, by_the_clock = (min(one) for one in zip(*took, strict=True))
        print(f"{work:.1f} ms of work, and {by_the_clock:.1f} ms by the clock, of {most:.1f}")
        assert work < most and by_the_clock < most


def _some_work() -> float:
    """How long this Mac takes for it, in milliseconds. An M4 in Low Power Mode takes 11.3."""

    begun = Moment()
    sum(number * number % 7 for number in range(200_000))
    return (Moment() - begun)[0]


class Moment:
    """What the processor has done for this process by now, and what time it is."""

    def __init__(self) -> None:
        self.work, self.time = time.process_time(), time.perf_counter()

    def __sub__(self, other: Moment) -> tuple[float, float]:
        """In milliseconds."""

        return 1000 * (self.work - other.work), 1000 * (self.time - other.time)
