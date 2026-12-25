"""The whole app with the real daemon in it: what somebody reads of focus and strain, and what comes
of a press on it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.app import elsewhere
from cortex.apps.desktop_shell.ui.day_line import DayLine
from cortex.apps.desktop_shell.views.said import HowItWas
from cortex.apps.desktop_shell.views.settings.camera import CameraPage
from cortex.apps.desktop_shell.views.settings.focus import FocusPage
from cortex.libs.schemas.views import Part
from cortex.scripts.desktop_scenes.camera import nobodys_face
from cortex.tests.support.app import App
from cortex.tests.support.desktop import passes, pump, until
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME, TERMINAL
from cortex.tests.support.programs import Editor
from cortex.tests.support.settings import button, control_of, row_of

MINUTE = 60.0
Open = Callable[[], App]


@pytest.fixture
def opens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Open]:
    apps: list[App] = []

    def open_it() -> App:
        """The same Mac each time."""

        clock = apps[-1].clock if apps else None
        apps.append(App(tmp_path, monkeypatch, clock=clock))
        return apps[-1].begins()

    yield open_it
    for app in apps:
        if not app.is_over:
            app.goes()


def mac_of(app: App) -> Mac:
    assert app.mac is not None
    return app.mac


def works(app: App, minutes: float) -> None:
    """Somebody writes in one repository, and looks up from it for a minute."""

    mac = mac_of(app)

    async def work() -> None:
        editor = Editor(mac.clock, "/work/shop/parser.py", repository="github.com/a/shop")
        await mac.comes(editor)
        editor.comes_to_the_front()
        await mac.passes(minutes * MINUTE)
        mac.played.front = TERMINAL
        await mac.passes(MINUTE)

    app.there(work())


def told(line: DayLine) -> list[Part]:
    return [part for part in line.parts if part.told]


def one_piece(line: DayLine) -> Part:
    """Once the window has heard of it."""

    until(lambda: any("with one thing" in part.said for part in line.parts))
    [piece] = told(line)
    return piece


def click(line: DayLine, part: Part) -> None:
    """In the middle of this stretch, a little beside the line."""

    [(_, begin, end, y)] = line.places([part])
    QTest.mouseClick(line, Qt.MouseButton.LeftButton, pos=QPoint(round((begin + end) / 2), round(y) + 6))
    pump()


def weights(line: DayLine) -> bool:
    return any(stroke.weight for stroke in line._table.strokes)


def focus(app: App) -> FocusPage:
    """Once Cortex has told the page something: only then there is something to forget."""

    app.window.show_place("settings", "focus")
    page = app.window.settings.findChild(FocusPage)
    assert page is not None
    until(page.forget.isVisible)
    return page


def camera(app: App) -> CameraPage:
    app.window.show_place("settings", "camera")
    page = app.window.settings.findChild(CameraPage)
    assert page is not None
    until(page.at_work.isVisible)
    return page


# -- the press on the line ------------------------------------------------------


def test_a_press_on_the_line_is_heard_and_undo_takes_it_back(opens: Open) -> None:
    app = opens()
    works(app, 45)
    line, slip = app.window.today.timetable, app.window.today.how_it_was
    piece = one_piece(line)
    assert weights(line)
    click(line, piece)
    app.reads(piece.said)
    button(app.window, "It wasn’t").click()
    app.reads("Then it wasn’t.")
    assert told(line) == [] and not weights(line), "and the line has changed with it"
    assert mac_of(app).parts.following.estimate.day(0, app.clock.unix_ms()).pieces == ()
    button(app.window, "Undo").click()
    app.reads(piece.said)
    assert [part.start for part in told(line)] == [piece.start] and weights(line)
    button(app.window, "It was hard going").click()
    app.reads("It was hard going.")
    assert [part.said for part in told(line)][0].endswith("hard going, as you said.")
    button(app.window, "Got it").click()
    pump()
    assert not slip.isVisible() and slip.sentence.text() not in app.words()


def test_the_same_by_the_keyboard_on_a_day_of_the_list(opens: Open) -> None:
    app = opens()
    works(app, 45)
    app.window.show_place("days")
    app.reads("45 min")
    page = app.window.days
    page.open_day(mac_of(app).parts.today.view().day)
    piece = one_piece(page.day.table)
    window = app.window
    for _ in range(12):
        QTest.keyClick(window.focusWidget() or window, Qt.Key.Key_Tab)
        if window.focusWidget() in page.day.table.stretches:
            break
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Return)
    app.reads(piece.said)
    assert window.focusWidget() is page.day.how_it_was.answers[0]
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Return)
    app.reads("Then it wasn’t.")
    assert told(page.day.table) == []
    assert window.focusWidget() is page.day.how_it_was.undo
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Return)
    app.reads(piece.said)
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Escape)
    assert not page.day.how_it_was.isVisible() and page.day.opened, "and the day stays open"
    assert window.focusWidget() in page.day.table.stretches
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Escape)
    assert not page.day.opened


def test_a_day_that_is_over_is_told_anew_as_well(opens: Open) -> None:
    """Nobody asks for it: Cortex sends the days again of which something else is true now."""

    app = opens()
    works(app, 45)
    day = mac_of(app).parts.today.view().day
    app.clock.sleep(20 * 60 * 60_000)
    works(app, 2)
    until(lambda: mac_of(app).parts.today.view().day != day)
    app.window.show_place("days")
    app.reads("46 min")
    page = app.window.days
    page.open_day(day)
    line = page.day.table
    piece = one_piece(line)
    click(line, piece)
    button(app.window, "It wasn’t").click()
    app.reads("Then it wasn’t.")
    assert told(line) == [] and not weights(line)
    button(app.window, "Undo").click()
    app.reads(piece.said)
    assert weights(line)


def test_nobody_presses_on_a_line_while_cortex_is_not_there(opens: Open) -> None:
    app = opens()
    works(app, 45)
    line = app.window.today.timetable
    click(line, one_piece(line))
    slip = app.window.today.findChild(HowItWas)
    assert slip is not None and slip.isVisible()
    app.there(mac_of(app).daemon.stop())
    app.reads("Cortex has stopped.")
    assert not slip.isVisible() and line.parts == () and line.stretches == []


# -- the page ---------------------------------------------------------------------


def test_the_page_says_since_when_and_is_told_only_while_it_is_seen(opens: Open) -> None:
    app = opens()
    pages = mac_of(app).parts.pages
    focus(app)
    app.reads("VS Code doesn’t say what is in it.")
    works(app, 12)
    app.reads("With one thing since")
    assert pages._windows["focus"]
    app.window.show_place("today")
    until(lambda: not pages._windows["focus"])
    app.window.show_place("settings", "focus")
    until(lambda: bool(pages._windows["focus"]))
    app.window.close()
    until(lambda: not pages._windows["focus"])


def test_it_is_hard_going_and_not_any_more(opens: Open) -> None:
    app = opens()
    works(app, 30)
    focus(app)
    app.reads("If it was hard going, Cortex helps sooner")
    going = mac_of(app).parts.following.going
    assert not going().hard
    button(app.window, "Hard going").click()
    app.reads("That holds until about")
    assert going().hard
    button(app.window, "Take it back").click()
    app.reads("If it was hard going, Cortex helps sooner")
    assert not going().hard


def test_switched_off_it_says_so_at_once_and_the_line_is_even(opens: Open) -> None:
    app = opens()
    works(app, 45)
    assert one_piece(app.window.today.timetable)
    page = focus(app)
    control_of(page, "Estimate focus and strain").click()
    app.reads("Switched off.")
    assert not page.usual.isVisible() and not page.how.isVisible() and page.forget.isVisible()
    app.window.show_place("today")
    until(lambda: told(app.window.today.timetable) == [])
    assert not weights(app.window.today.timetable)


def test_forget_what_it_knows(opens: Open) -> None:
    app = opens()
    works(app, 45)
    line, today = app.window.today.timetable, mac_of(app).parts.today
    before = [(stroke.start, stroke.end) for stroke in today.view().table.strokes]
    assert one_piece(line)
    page = focus(app)
    button(page, "Erase what it knows").click()
    app.reads("The days themselves stay.")
    button(page, "Erase it").click()
    app.reads("It is gone.")
    day = mac_of(app).parts.following.estimate.day(0, app.clock.unix_ms() + 1)
    assert (day.fives, day.pieces, day.hard) == ((), (), ())
    app.window.show_place("today")
    until(lambda: told(line) == [])
    assert [(stroke.start, stroke.end) for stroke in line._table.strokes] == before
    app.window.show_place("settings", "focus")
    pump()
    assert "It is gone." not in app.words(), "that was said once"


def test_a_program_that_is_not_connected_leads_to_where_it_is(opens: Open) -> None:
    app = opens()
    mac = mac_of(app)
    mac.played.front = CHROME
    app.there(mac.passes(2 * MINUTE))
    focus(app)
    app.reads("Chrome isn’t connected.")
    button(app.window, "Connect Chrome").click()
    pump()
    assert app.window.settings.here == "programs"


def test_the_camera_is_asked_for_when_it_is_wanted_and_where_to_allow_it_is_said(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []
    monkeypatch.setattr(elsewhere, "show_camera_access", lambda: shown.append("camera"))
    app = opens()
    eyes = mac_of(app).eyes
    eyes.allowed = "not asked"
    page = camera(app)
    app.reads("macOS will ask you first.")
    control_of(page, "Check that you’re there").click()
    until(lambda: eyes.uses == ["look"])
    eyes.allowed = "refused"
    app.loop.call_soon_threadsafe(mac_of(app).parts.pages._news.set)  # type: ignore[union-attr]
    app.reads("macOS doesn’t let Cortex use the camera.")
    button(page, "Open System Settings").click()
    assert shown == ["camera"]
    assert row_of(page, "Check that you’re there").trouble.isVisible()


def test_what_somebody_has_chosen_is_there_after_a_restart(opens: Open) -> None:
    app = opens()
    control_of(camera(app), "Check that you’re there").click()
    until(lambda: mac_of(app).parts.settings.now.look_if_there)
    passes(0.1)
    app.goes()
    again = opens()
    assert control_of(camera(again), "Check that you’re there").isChecked()


def test_whoever_switches_the_long_look_on_sees_their_own_face_as_lines(opens: Open) -> None:
    app = opens()
    mac, page = mac_of(app), camera(app)
    eyes = mac.eyes
    control_of(page, "Look while I work").click()
    until(lambda: mac.parts.settings.now.look_at_work)
    mac.touched = 1.0
    app.there(mac.passes(20))
    until(lambda: eyes.uses == ["work"] and eyes.is_open)
    app.loop.call_soon_threadsafe(mac.parts.pages._news.set)  # type: ignore[union-attr]
    app.reads("The camera is open.")

    def draws() -> None:
        eyes.draws(tuple(nobodys_face()))

    app.loop.call_soon_threadsafe(draws)  # type: ignore[union-attr]
    until(lambda: page.sight.face.is_there)
    app.window.show_place("settings", "general")
    until(lambda: mac.parts.watching.show is None)
