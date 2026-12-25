"""The page "Camera": what it says, the face it draws, and that only a press opens the camera for a
minute."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QHideEvent
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.ui import face as face_module
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.face import SIZE
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.settings import look_now
from cortex.apps.desktop_shell.views.settings.camera import CameraPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.realtime import Face, LookView, Measured
from cortex.libs.schemas.views import CameraView
from cortex.scripts.desktop_scenes import STOPPED, documents
from cortex.scripts.desktop_scenes.camera import nobodys_face, view_of
from cortex.scripts.desktop_scenes.settings import AT, calendar, framed
from cortex.services import looking
from cortex.tests.support.desktop import counted, pump, spoken, until
from cortex.tests.support.settings import Glass, button, control_of, frame_of, row_of

DAY_MS = 86_400_000


class Page:
    """Camera in the frame, and everything it asks for."""

    def __init__(self, state: str = "closed", **settings: Any) -> None:
        self.store = Store()
        self.store.hear({"settings": settings})
        self.now = AT
        self.page = CameraPage(self.store, calendar=calendar, clock=lambda: self.now)
        self.looks: list[bool] = []
        self.access: list[bool] = []
        self.page.look_wanted.connect(self.looks.append)
        self.page.camera_access_wanted.connect(lambda: self.access.append(True))
        self.window: AppWindow = framed("camera", self.page, self.store)
        self.frame = frame_of(self.window)
        self.window.show()
        self.window.activateWindow()
        pump()
        if state:
            self.hear(state)

    def hear(self, state: str, **other: object) -> None:
        self.page.apply(view_of(state, **other))
        pump()

    def look(self, view: LookView | None = None) -> None:
        """Somebody presses, and Cortex says this."""

        self.page.look.button.click()
        if view is not None:
            self.page.apply_look(view)

    @property
    def rows(self) -> list[tuple[str, str]]:
        """What stands beside the face."""

        return [(name, said.text()) for name, (_, said) in self.page.sight._rows.items()]

    @property
    def timers(self) -> list[QTimer]:
        return [timer for timer in self.page.findChildren(QTimer) if timer.isActive()]


# -- what it says -----------------------------------------------------------


@pytest.mark.parametrize("state", documents("camera"))
def test_every_word_is_that_of_the_document(state: str) -> None:
    page, view = Page(state), view_of(state)
    assert (page.page.first_line.text(), page.page.about.text()) == (view.title, view.text)
    assert page.page.sight.isVisible() is view.open
    assert page.rows == [(row.name, row.said) for row in view.seen]


def test_an_older_document_changes_nothing() -> None:
    page = Page("")
    page.hear("it sees them", rev=7)
    page.hear("closed", rev=6)
    assert page.page.first_line.text() == "The camera is open."


def test_what_stands_beside_the_face_stays_in_its_place_while_only_numbers_change() -> None:
    page = Page("it sees them", look_at_work=True)
    before = [row for row, _ in page.page.sight._rows.values()]
    page.hear("looking elsewhere", rev=2)
    assert [row for row, _ in page.page.sight._rows.values()] == before
    assert page.rows == [("You", "looking elsewhere"), ("Pulse", "—"), ("Breathing", "14 a minute")]


def test_whoever_has_the_long_look_needs_neither_the_short_one_nor_the_minute() -> None:
    page = Page()
    assert row_of(page.page, "Check that you’re there").isVisible() and page.page.look.isVisible()
    control_of(page.page, "Look while I work").click()
    assert page.store.value("look_at_work") is True
    page.hear("it opens", rev=2)
    assert not page.page.there.isVisible() and not page.page.look.isVisible()


def test_todays_lines_are_there_once_there_is_something_to_draw() -> None:
    page = Page("it sees them", look_at_work=True)
    today = page.page.today
    assert not today.isVisible()
    page.hear("a day of it", rev=2)
    assert today.isVisible() and today.about.text().startswith("The thin line is your usual.")
    assert spoken(today.curves) == (
        "Pulse: 65 to 78 a minute, usually 70. Breathing: 13 to 16 a minute, usually 14."
        " Eyes closed: 2 to 5% of the time, usually 2%."
    )
    page.hear("a day of the pulse alone", rev=3)
    assert spoken(today.curves) == "Pulse: 65 to 78 a minute, usually 70."
    page.hear("closed", rev=4)
    assert not today.isVisible()


def test_that_macos_forbids_it_stands_at_the_switch_with_what_helps() -> None:
    page = Page("forbidden at work", look_at_work=True)
    row = page.page.at_work
    assert row.trouble.text() == "macOS doesn’t let Cortex use the camera."
    button(page.page, "Open System Settings").click()
    assert page.access == [True]


# -- the face ---------------------------------------------------------------


def drawn(page: Page) -> int:
    """How many of its pixels are not paper."""

    picture = page.page.sight.face.grab().toImage()
    paper = picture.pixel(0, 0)
    return sum(
        picture.pixel(x, y) != paper for x in range(0, picture.width(), 2) for y in range(0, picture.height(), 2)
    )


def test_a_face_is_drawn_and_goes_when_nobody_is_there_any_more(monkeypatch: pytest.MonkeyPatch) -> None:
    page = Page("it sees them", look_at_work=True)
    face = page.page.sight.face
    assert face.size() == SIZE and drawn(page) == 0
    page.page.apply_face(Face(points=nobodys_face()))
    until(lambda: not face._there.moving)
    assert drawn(page) > 100
    face._late.setInterval(10)
    page.page.apply_face(Face(points=nobodys_face(turned=0.3)))
    until(lambda: not face.is_there)
    assert drawn(page) == 0 and not page.timers


def test_it_is_drawn_as_in_a_mirror() -> None:
    page = Page("it sees them", look_at_work=True)
    left = [(x - 60, y) for x, y in nobodys_face()]
    page.page.apply_face(Face(points=left))
    points = page.page.sight.face._to
    assert min(point.x() for point in points) == face_module.WIDE - max(x for x, _ in left)


def test_points_that_come_too_late_draw_nothing() -> None:
    page = Page("closed")
    page.page.apply_face(Face(points=nobodys_face()))
    assert not page.page.sight.face.is_there
    page = Page("it sees them", look_at_work=True)
    page.page.apply_face(Face(points=nobodys_face()))
    page.hear("resting", rev=2)
    until(lambda: not page.page.sight.face.is_there)


def test_nothing_moves_that_nobody_can_see() -> None:
    page = Page("it sees them", look_at_work=True)
    page.page.apply_face(Face(points=nobodys_face()))
    page.frame.open("general")
    pump()
    page.page.apply_face(Face(points=nobodys_face(turned=0.3)))
    assert page.page.sight.face._walk.state() is not page.page.sight.face._walk.State.Running


# -- the switches, and which camera -------------------------------------------------

THERE, AT_WORK = "Check that you’re there", "Look while I work"


@pytest.mark.parametrize(("title", "name", "said"), [
    (THERE, "look_if_there", ("opens for two or three seconds", "twice an hour", "no picture is kept")),
    (AT_WORK, "look_at_work", ("stays open while you are at this Mac", "No picture is kept", "nothing leaves this Mac")),
])
def test_it_is_off_and_it_is_said_what_it_would_do(title: str, name: str, said: tuple[str, ...]) -> None:
    page = Page("never asked")
    row = row_of(page.page, title)
    assert not control_of(page.page, title).isChecked()
    for words in (*said, "macOS will ask you first."):
        assert words in row.help.text().replace("\u00a0", " ")
    control_of(page.page, title).click()
    assert page.store.value(name) is True


def test_that_macos_forbids_it_is_a_trouble_only_for_whoever_wants_it() -> None:
    page = Page("forbidden")
    row = row_of(page.page, THERE)
    assert row.help.text().endswith("macOS doesn’t let Cortex use the camera.") and not row.trouble.isVisible()
    control_of(page.page, THERE).click()
    pump()
    assert row.trouble.text() == "macOS doesn’t let Cortex use the camera."
    assert "doesn’t let" not in row.help.text(), "it is said once"
    button(page.page, "Open System Settings").click()
    assert page.access == [True]
    page.hear("closed", rev=2)
    assert not row.trouble.isVisible()


def test_without_a_camera_there_is_nothing_to_switch_on() -> None:
    page = Page("no camera")
    assert not page.page.at_work.isVisible() and not page.page.there.isVisible() and not page.page.look.isVisible()
    page.hear("closed", rev=2)
    assert page.page.at_work.isVisible(), "somebody has connected one"


def test_which_camera_is_asked_once_it_may_look_and_there_is_a_choice() -> None:
    page = Page("two cameras")
    assert not page.page.cameras.isVisible()
    page.store.hear({"settings": {"look_if_there": True}})
    pump()
    which = control_of(page.page, "Camera")
    assert which.button.words == "MacBook Pro Camera"
    which.button.click()
    assert [spoken(one) for one in which.choices] == [
        "MacBook Pro Camera, chosen", "Studio Display Camera", "Never mind",
    ]
    which.choices[1].click()
    assert page.store.value("camera") == "desk" and which.button.words == "Studio Display Camera"
    page.hear("closed", rev=2)
    assert not page.page.cameras.isVisible(), "the other one was unplugged"


def test_a_camera_that_was_left_at_the_desk_is_not_the_one_it_looks_with() -> None:
    page = Page("two cameras", look_if_there=True, camera="at the office")
    assert control_of(page.page, "Camera").button.words == "MacBook Pro Camera"


def test_a_mac_without_a_camera_of_its_own_has_none_until_somebody_chooses() -> None:
    page = Page("a camera to be chosen", look_if_there=True)
    which = control_of(page.page, "Camera")
    assert which.button.words == "Choose one"
    which.button.click()
    assert [spoken(one) for one in which.choices] == ["Studio Display Camera", "Never mind"]
    which.choices[0].click()
    assert page.store.value("camera") == "desk"


def test_an_open_question_stays_open_while_the_page_is_told_anew() -> None:
    page = Page("two cameras", look_if_there=True)
    control_of(page.page, "Camera").button.click()
    page.hear("two cameras", rev=2, title="The camera is closed.")
    assert control_of(page.page, "Camera").is_open


# -- without Cortex -------------------------------------------------------------------


def test_without_cortex_it_says_so_and_only_the_switches_can_wait() -> None:
    page = Page()
    page.store.lose(STOPPED)
    pump()
    assert page.page.first_line.text() == STOPPED.title and page.page.about.text() == STOPPED.text
    assert page.page.at_work.isVisible() and not page.page.look.isVisible() and not page.page.sight.isVisible()
    page.store.hear({"settings": {}})
    page.hear("closed")
    assert page.page.first_line.text() == "The camera is closed."


def test_the_same_again_paints_nothing() -> None:
    page = Page()
    pump(5)
    with counted() as count:
        page.hear("closed", rev=2)
        page.store.hear({"settings": {}})
        pump()
    assert (count.paints, count.layouts) == (0, 0), count.who


# -- a minute with the camera, on the page ----------------------------------

OPEN = LookView(until=AT + looking.LOOK_MS)
WHOLE = f"{looking.LOOK_MS // 1000} seconds left"
READ = LookView(
    at=AT, pulse=Measured(value=71.6, sure=0.97, witnessed=True), breathing=Measured(why="you moved")
)
BY_MACOS = LookView(refused="macOS doesn’t let Cortex use the camera", by_macos=True)


def values(page: Page) -> tuple[str, str] | None:
    """The two numbers beside their names, if they are there to see."""

    part = page.page.look
    if not part.values.isVisible():
        return None
    assert part.pulse.isVisible() and part.breathing.isVisible()
    return part.pulse.text(), part.breathing.text()


def test_only_a_press_opens_the_camera() -> None:
    page = Page()
    page.frame.open("general")
    page.frame.open("camera")
    pump()
    assert not page.looks
    page.look()
    assert page.looks == [True]


def test_a_look_is_asked_for_counted_down_and_told() -> None:
    page = Page()
    part = page.page.look
    page.look()
    assert (part.when.text(), part.button.words) == ("Opening the camera…", "Stop")
    page.page.apply_look(OPEN)
    assert (part.when.text(), part.button.words) == (WHOLE, "Stop")
    assert part.button.isVisible() and part.when.isVisible()
    page.now = OPEN.until - 41_500
    part.show_now()
    assert part.when.text() == "42 seconds left"
    page.now = OPEN.until
    part.show_now()
    assert part.when.text() == "One moment."
    page.page.apply_look(READ)
    assert values(page) == ("72 a minute, sure", "could not be read: you moved")
    assert part.button.words == "Look for a minute" and part.when.text() == "Read at 15:28. None of it is medical."
    assert page.looks == [True], "it ends by itself"


def test_the_seconds_go_by_themselves_while_somebody_can_see_them(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, page = Glass(monkeypatch), Page()
    part = page.page.look
    page.look(LookView(until=AT + 3_000))
    assert part._second.interval() == 1000
    page.page.apply_look(LookView(until=AT + 3_010))
    assert part.when.text() == "4 seconds left" and part._second.interval() == 10, "when it is one less"
    page.now += 20
    until(lambda: part.when.text() == "3 seconds left")
    glass.cover(page.window, True)
    page.now += 1_000
    part.show_now()
    until(lambda: not part._second.isActive())
    assert part.going and not page.timers, "it goes on, and nobody counts"
    glass.cover(page.window, False)
    assert part.when.text() == "2 seconds left" and part._second.isActive()


@pytest.mark.parametrize("stage", ["opening", "open"])
def test_somebody_can_stop_it_at_any_moment(stage: str) -> None:
    page = Page()
    part = page.page.look
    page.look(READ)
    page.look(OPEN if stage == "open" else None)
    assert values(page) is None, "old numbers do not stand beside a new look"
    part.button.click()
    assert page.looks == [True, True, False]
    assert values(page) == ("72 a minute, sure", "could not be read: you moved"), "the last one counts again"
    assert part.button.words == "Look for a minute" and not part.trouble.isVisible()
    page.page.apply_look(LookView())
    assert values(page) is not None and not part.trouble.isVisible()


def elsewhere(page: Page, where: str) -> None:
    if where == "another page":
        page.frame.open("general")
    elif where == "the window is closed":
        page.window.close()
    elif where == "a pause":
        page.page.apply(view_of("paused"))
    elif where == "Cortex stops":
        page.store.lose(STOPPED)
    else:
        page.page.look.button.click()
    pump()


WAYS = ["another page", "the window is closed", "a pause", "Cortex stops", "it is stopped"]


@pytest.mark.parametrize("where", WAYS)
def test_whoever_goes_elsewhere_has_let_go_of_the_camera(where: str) -> None:
    page = Page()
    page.look(OPEN)
    elsewhere(page, where)
    assert page.looks == [True, False] and not page.page.look.going


@pytest.mark.parametrize("where", WAYS)
def test_a_camera_that_opens_for_nobody_is_let_go_again(where: str) -> None:
    page = Page()
    page.look()
    elsewhere(page, where)
    page.page.apply_look(OPEN)
    pump()
    part = page.page.look
    assert page.looks == [True, False, False] and not part.going
    assert not part._second.isActive() and "left" not in part.when.text()
    page.page.apply_look(READ)
    assert values(page) is None, "and what it saw is told to nobody"


def test_whoever_changes_their_mind_twice_gets_a_look() -> None:
    page = Page()
    page.look()
    elsewhere(page, "it is stopped")
    page.look()
    page.page.apply_look(LookView())  # The end of the first one.
    page.page.apply_look(OPEN)
    assert page.page.look.going and page.looks == [True, False, True]


def test_a_key_that_is_pressed_twice_does_not_stop_what_it_has_begun(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.05)
    page = Page()
    at = page.page.look.button
    at.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(at, Qt.Key.Key_Return)
    assert page.looks == [True] and page.page.look.going
    since = time.monotonic()
    until(lambda: time.monotonic() - since > 0.2)
    QTest.keyClick(at, Qt.Key.Key_Return)
    assert page.looks == [True, False], "a moment later it does"


def test_whoever_puts_the_window_aside_may_come_back(monkeypatch: pytest.MonkeyPatch) -> None:
    glass, page = Glass(monkeypatch), Page()
    page.look(OPEN)
    glass.cover(page.window, True)
    aside = QHideEvent()
    # macOS hides a window that goes into the Dock, and Qt passes that on as not its own doing.
    monkeypatch.setattr(QHideEvent, "spontaneous", lambda event: True)
    page.page.look.hideEvent(aside)
    assert page.looks == [True] and page.page.look.going


def test_what_the_camera_told_is_gone_the_next_day() -> None:
    page = Page()
    page.look(READ)
    page.now += DAY_MS
    page.page.look.show_now()
    assert values(page) is None and page.page.look.when.text() == ""


def test_a_look_that_saw_nothing_does_not_claim_to_have_read() -> None:
    page = Page()
    page.look(LookView(at=AT, pulse=Measured(why="too dark"), breathing=Measured(why="no face")))
    assert page.page.look.when.text() == "Tried at 15:28"
    assert values(page) == (
        "could not be read: it was too dark", "could not be read: your face was not in the picture"
    )


def test_why_the_camera_stays_closed_is_said_with_a_way_out_if_there_is_one() -> None:
    page = Page()
    trouble = page.page.look.trouble
    page.look(LookView(refused="you are on a call"))
    assert trouble.text.text() == "Not now. You are on a call."
    assert not trouble.button.isVisible() and page.page.look.button.words == "Look for a minute"
    page.look(BY_MACOS)
    assert trouble.text.text() == "Not now. macOS doesn’t let Cortex use the camera."
    button(page.page, "Open System Settings").click()
    assert page.access == [True]
    page.look()
    assert not trouble.isVisible(), "what was wrong the last time says nothing about this time"


def test_whoever_has_been_to_system_settings_is_not_told_what_was_so_before() -> None:
    page = Page()
    trouble = page.page.look.trouble
    page.look(BY_MACOS)
    page.page.back.emit()
    assert trouble.isVisible(), "macOS has just asked, and this window comes to the front again"
    trouble.button.click()
    page.page.back.emit()
    assert not trouble.isVisible()


def test_what_was_refused_is_not_there_any_more_when_somebody_comes_back() -> None:
    page = Page()
    page.look(LookView(refused="you are on a call"))
    page.frame.open("general")
    page.frame.open("camera")
    pump()
    assert not page.page.look.trouble.isVisible()


@pytest.fixture
def impatient(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(look_now, "_PATIENCE_MS", 30)
    yield


@pytest.mark.usefixtures("impatient")
def test_while_macos_asks_somebody_can_wait_or_let_go() -> None:
    page = Page()
    part = page.page.look
    page.look()
    until(part.trouble.isVisible)
    assert "allow it there" in part.trouble.text.text()
    assert part.button.words == "Stop" and part.going and page.looks == [True]
    page.page.apply_look(OPEN)
    assert not part.trouble.isVisible() and part.when.text() == WHOLE


@pytest.mark.usefixtures("impatient")
def test_once_the_camera_has_opened_nobody_waits_for_that() -> None:
    page = Page()
    page.look(OPEN)
    since = time.monotonic()
    until(lambda: time.monotonic() - since > 0.1)
    assert page.page.look.going and not page.page.look.trouble.isVisible()


@pytest.mark.usefixtures("impatient")
def test_a_look_that_nobody_tells_about_ends_and_lets_go_of_the_camera() -> None:
    page = Page()
    part = page.page.look
    page.look(LookView(until=AT + 1_000))
    page.now += 1_000
    part.show_now()
    until(part.trouble.isVisible)
    assert part.trouble.text.text().startswith("Cortex has not said") and not part.going
    assert page.looks == [True, False]


@pytest.mark.parametrize(("there", "no_camera"), [
    ("a pause", lambda page: page.page.apply(view_of("paused"))),
    ("no Cortex", lambda page: page.store.lose(STOPPED)),
    ("no camera", lambda page: page.page.apply(view_of("no camera"))),
    ("it looks all the while", lambda page: page.page.apply(view_of("it sees them"))),
])
def test_where_there_is_nothing_to_ask_for_nobody_can(there: str, no_camera: Callable[[Page], None]) -> None:
    page = Page()
    assert page.page.look.isVisible()
    no_camera(page)
    assert not page.page.look.isVisible(), there
    page.store.hear({"settings": {}})
    page.page.apply(view_of("closed"))
    assert page.page.look.isVisible()


def test_whoever_cannot_see_it_hears_that_it_begins_and_what_came_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(look_now, "say", lambda part, words: heard.append(words))
    glass, page = Glass(monkeypatch), Page()
    page.look(OPEN)
    page.page.apply_look(READ)
    assert heard == [
        "Opening the camera…", WHOLE,
        "Pulse 72 a minute, sure. Breathing could not be read: you moved.",
    ]
    page.look(OPEN)
    glass.cover(page.window, True)
    del heard[:]
    page.page.apply_look(READ)
    assert heard == [], "somebody is at work in another window"


def test_it_fits_a_small_window() -> None:
    store = Store()
    store.hear({"settings": {"look_at_work": True}})
    page = CameraPage(store, calendar=calendar)
    window = framed("camera", page, store, (640, 480))
    window.show()
    pump()
    page.apply(CameraView.model_validate(documents("camera")["it sees them"]))
    page.apply_face(Face(points=nobodys_face()))
    pump()
    assert window.size() == QSize(640, 480) and page.content.width() <= page.viewport().width()
