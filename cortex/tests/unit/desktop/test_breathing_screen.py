"""The breathing screen: opens, goes with the breath, and can be left at any moment."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.palette import NIGHT
from cortex.apps.desktop_shell.ui import text as ui_text
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views import over_others
from cortex.apps.desktop_shell.views.breathing import screen as screen_module
from cortex.apps.desktop_shell.views.breathing.large import share_of
from cortex.apps.desktop_shell.views.breathing.line import Line
from cortex.apps.desktop_shell.views.breathing.model import LASTS, SIT_BACK, where
from cortex.apps.desktop_shell.views.breathing.night import Night
from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen
from cortex.apps.desktop_shell.views.breathing.with_camera import ABOUT
from cortex.apps.desktop_shell.views.breathing.with_camera import NAME as CAMERA
from cortex.apps.desktop_shell.views.breathing.with_sound import NAME as SOUND
from cortex.tests.support.desktop import (
    Painted,
    assert_at_rest,
    assert_nothing_clipped,
    assert_readable,
    counted,
    picture,
    pixels,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.breathing_break import BEGAN, Break, Sound, words

IN_WORDS, OUT_WORDS = "Breathe in as it rises.", "Breathe out as it falls."
FIVE = "About five minutes left."
ALOUD = {"breathe_with_sound": True}


@pytest.fixture
def pause() -> Break:
    return Break()


# -- opening and closing ----------------------------------------------------


def test_it_covers_the_screen_and_says_what_to_do(pause: Break) -> None:
    seen: list[object] = []

    def look() -> None:
        screen = pause.screen
        seen.extend([screen.isFullScreen(), screen.geometry() == screen.screen().geometry(), words(screen)])

    pause.run(look)
    assert seen == [
        True, True,
        [IN_WORDS, "In for four seconds, out for six.", FIVE, SOUND, CAMERA, ABOUT, "Stop, Esc"],
    ]


def test_it_begins_goes_on_and_ends_by_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the timers it really has, and a clock that leaps over most of it."""

    monkeypatch.setattr(screen_module, "SIT_BACK", 0.05)
    ahead, sound, dots = [0.0], Sound(), list[float]()
    screen = BreathingScreen(dict(ALOUD), sound=lambda: sound, clock=lambda: time.monotonic() + ahead[0])

    def look() -> None:
        until(lambda: sound.told == ["play"])
        dots.append(screen.line._place.x)
        until(lambda: screen.line._place.x > dots[0])
        ahead[0] = LASTS - 0.2

    QTimer.singleShot(0, look)
    # Should it not get that far, nobody else would close it.
    QTimer.singleShot(5_000, screen, screen.close)
    lasted, completed = screen.run()
    assert completed and lasted > LASTS and (sound.told[0], sound.told[-1]) == ("play", "stop")


def test_after_five_minutes_it_closes_by_itself(pause: Break) -> None:
    lasted, completed = pause.run(lambda: pause.at(LASTS - 0.1), lambda: pause.at(LASTS))
    assert completed and lasted == SIT_BACK + LASTS
    assert not pause.screen.isVisible()


def test_nobody_is_asked_to_breathe_in_as_it_closes(pause: Break, monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(ui_text, "say", lambda _part, text: heard.append(text))
    pause.run(lambda: pause.at(LASTS - 0.1), lambda: pause.at(LASTS + 0.02))
    assert heard == ["Breathe out"] and pause.screen.words.text() == OUT_WORDS


def escape(screen: BreathingScreen) -> None:
    QTest.keyClick(screen, Qt.Key.Key_Escape)


def command_w(screen: BreathingScreen) -> None:
    QTest.keySequence(screen, QKeySequence(QKeySequence.StandardKey.Close))


def click(screen: BreathingScreen) -> None:
    QTest.mouseClick(screen.end, Qt.MouseButton.LeftButton)


def tab_and_space(screen: BreathingScreen) -> None:
    for at in (screen, screen.sound.switch, screen.camera.switch):
        QTest.keyClick(at, Qt.Key.Key_Tab)
    assert ring_of(screen.end).around is screen.end
    QTest.keyClick(screen.end, Qt.Key.Key_Space)


@pytest.mark.parametrize("way", [escape, command_w, click, tab_and_space, QWidget.close])
def test_it_can_be_left_at_any_moment(pause: Break, way: Callable[[BreathingScreen], object]) -> None:
    result = pause.run(
        lambda: until(pause.screen.isActiveWindow), lambda: pause.at(40.0), lambda: way(pause.screen),
        lambda: pytest.fail("it is still there"),
    )
    assert result == (SIT_BACK + 40.0, False)
    assert not pause.screen.isVisible()


def plain(window: AppWindow) -> None:
    """Closes on Escape, as all windows of Cortex do."""


def with_a_shortcut(window: AppWindow) -> None:
    """While a goal is being written, or a day is open, Escape means something else there."""

    QShortcut(QKeySequence(Qt.Key.Key_Escape), window, lambda: pytest.fail("that one was not meant"))


@pytest.mark.parametrize("own", [plain, with_a_shortcut])
def test_escape_closes_it_whichever_window_of_cortex_has_the_keyboard(
    pause: Break, own: Callable[[AppWindow], None]
) -> None:
    typing = QLineEdit()
    window = shown(typing)
    own(window)

    def elsewhere() -> None:
        window.activateWindow()
        typing.setFocus()
        until(window.isActiveWindow)
        # The whole way that a key takes, from the window to whoever wants it.
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_Escape)

    pause.run(elsewhere, lambda: pytest.fail("it is still there"))
    assert window.isVisible(), "that one was not meant"


def test_every_other_key_goes_where_it_was_meant(pause: Break) -> None:
    typing = QLineEdit()
    window = shown(typing)

    def elsewhere() -> None:
        window.activateWindow()
        typing.setFocus()
        until(window.isActiveWindow)
        QTest.keyClicks(typing, "a b")
        assert typing.text() == "a b" and pause.screen.isVisible()

    pause.run(elsewhere)


def test_it_listens_to_the_whole_program_only_while_it_has_to(pause: Break, monkeypatch: pytest.MonkeyPatch) -> None:
    """It would be asked about every event there is, and that costs as much as a quarter of the
    pictures."""

    asked: list[bool] = []

    def listens(_self: BreathingScreen, _watched: QObject, _event: QEvent) -> bool:
        asked.append(True)
        return False

    monkeypatch.setattr(BreathingScreen, "eventFilter", listens)

    def look() -> None:
        until(pause.screen.isActiveWindow)
        asked.clear()
        for second in (1.0, 1.1, 1.2):
            pause.at(second)
            pump()
        assert asked == []

    pause.run(look)
    asked.clear()
    shown(QLineEdit())
    assert asked == [], "and not at all once it is closed"


def test_while_it_is_closed_escape_belongs_to_the_other_windows(pause: Break) -> None:
    pause.run(lambda: pause.at(1.0))
    window, heard = shown(QLineEdit()), []
    QShortcut(QKeySequence(Qt.Key.Key_Escape), window, lambda: heard.append(True))
    until(window.isActiveWindow)
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert heard == [True]


def test_other_keys_do_nothing(pause: Break) -> None:
    def type_something() -> None:
        for key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_A, Qt.Key.Key_Down):
            QTest.keyClick(pause.screen, key)
        assert pause.screen.isVisible()

    pause.run(type_something)


def test_there_is_never_a_second_one(pause: Break) -> None:
    second: list[tuple[float, bool]] = []

    def once_more() -> None:
        # Should it open after all, nobody else would end either of them.
        for end in (pause.screen.close, pause.screen._loop.quit):  # type: ignore[union-attr]
            QTimer.singleShot(2_000, pause.screen, end)
        second.append(pause.screen.run())

    lasted, _ = pause.run(lambda: pause.at(5.0), once_more, lambda: pause.at(8.0))
    assert second == [(0.0, False)]
    assert lasted == SIT_BACK + 8.0, "the first one goes on"


def test_the_next_one_begins_at_the_beginning(pause: Break) -> None:
    pause.run(lambda: pause.at(47.0), lambda: tab_and_space(pause.screen))
    seen: list[object] = []
    pause.now = BEGAN
    pause.run(lambda: seen.extend([*words(pause.screen), ring_of(pause.screen.end).isVisible()]))
    assert seen[0] == IN_WORDS and FIVE in seen and seen[-1] is False


def test_whoever_left_with_the_button_does_not_leave_the_next_one_with_a_stray_key(pause: Break) -> None:
    pause.run(lambda: until(pause.screen.isActiveWindow), lambda: tab_and_space(pause.screen))

    def space() -> None:
        until(pause.screen.isActiveWindow)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
        assert pause.screen.isVisible() and pause.screen._loop is not None

    pause.run(space, lambda: pause.at(1.0), lambda: None)


def test_after_one_that_was_open_to_the_end_the_next_one_is_a_new_one(
    pause: Break, monkeypatch: pytest.MonkeyPatch
) -> None:
    heard: list[str] = []
    monkeypatch.setattr(screen_module, "say", lambda _part, text: heard.append(text))
    pause.run(lambda: pause.at(1.0), lambda: pause.at(LASTS))
    pause.now = BEGAN
    assert pause.run(lambda: pause.at(1.0)) == (SIT_BACK + 1.0, False)
    assert heard == ["Breathe in", "Breathe in"]


def test_nothing_runs_when_it_is_closed(pause: Break) -> None:
    pause.run(lambda: pause.at(3.0), lambda: QTest.mouseMove(pause.screen, QPoint(700, 700)), pump)
    assert not pause.screen._pictures.isActive() and not pause.screen._pointer.isActive()
    assert_at_rest(pause.screen)


def test_what_goes_wrong_while_it_opens_leaves_no_dark_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    pause = Break(dict(ALOUD))

    def fails(self: BreathingScreen) -> None:
        raise RuntimeError("no such screen")

    monkeypatch.setattr(BreathingScreen, "showFullScreen", fails)
    with pytest.raises(RuntimeError):
        pause.screen.run()
    assert not pause.screen.isVisible() and not pause.screen._pictures.isActive()
    assert pause.sound.told == ["stop"]
    monkeypatch.undo()
    monkeypatch.setattr(screen_module, "display_on", lambda _why: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        pause.screen.run()
    assert not pause.screen.isVisible(), "it was there already"
    monkeypatch.undo()
    assert pause.run(lambda: pause.at(1.0)) == (SIT_BACK + 1.0, False), "and it opens again"


def test_the_display_stays_on_while_it_is_open(pause: Break, monkeypatch: pytest.MonkeyPatch) -> None:
    on: list[str] = []

    @contextmanager
    def display_on(why: str) -> Iterator[None]:
        on.append(why)
        yield
        on.clear()

    monkeypatch.setattr(screen_module, "display_on", display_on)
    seen: list[str] = []
    pause.run(lambda: seen.extend(on))
    assert seen == ["Breathing"] and on == []


def test_everything_is_as_it_was_once_it_is_over(pause: Break, monkeypatch: pytest.MonkeyPatch) -> None:
    """The program that was in front gets the keyboard back when no dark window lies over it any
    more, and before anybody is told that the break is over."""

    seen: list[tuple[str, bool]] = []

    @contextmanager
    def given_back() -> Iterator[None]:
        seen.append(("before", pause.screen.isVisible()))
        yield
        seen.append(("after", pause.screen.isVisible()))

    monkeypatch.setattr(over_others, "given_back", given_back)
    pause.run(lambda: pause.at(1.0))
    assert seen == [("before", False), ("after", False)]


# -- the breath -------------------------------------------------------------


def test_there_is_a_moment_to_arrive_before_the_first_breath(pause: Break) -> None:
    seen: list[float] = []

    def look() -> None:
        seen.append(round(pause.screen.line._place.x, 2))

    pause.run(lambda: pause.at(-0.1), look, lambda: pause.at(0.0), look, lambda: pause.at(1.9), look)
    assert seen == [0.0, 0.0, 0.19]


def test_the_words_follow_the_line(pause: Break) -> None:
    seen: list[str] = []
    steps: list[Callable[[], object]] = []
    for second in (0.0, 3.9, 4.1, 9.9, 10.1, 14.1):
        steps += [lambda at=second: pause.at(at), lambda: seen.append(pause.screen.words.text())]  # type: ignore[misc]
    pause.run(*steps)
    assert seen == [IN_WORDS, IN_WORDS, OUT_WORDS, OUT_WORDS, IN_WORDS, OUT_WORDS]


def test_those_who_listen_are_told_when_to_breathe(pause: Break, monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    for module in (screen_module, ui_text):
        monkeypatch.setattr(module, "say", lambda _part, text: heard.append(text))
    pause.run(lambda: pause.at(0.0), lambda: pause.at(4.1), lambda: pause.at(10.1))
    assert heard == ["Breathe in", "Breathe out", "Breathe in"]
    assert spoken(pause.screen.left) == FIVE
    assert pause.screen.whatsThis().endswith("Escape ends it.")


def test_only_the_dot_is_drawn_again(pause: Break) -> None:
    boxes: list[QRect] = []

    def look() -> None:
        pause.at(2.10)
        pump()
        # What the window has to paint is what all its parts have to.
        painted = Painted(pause.screen)
        pause.at(2.13)
        pump()
        boxes.extend(painted.boxes)
        pixel = pixels(picture(pause.screen), NIGHT.mark)
        assert pixel and pause.screen.line.geometry().contains(pixel[0])

    pause.run(look)
    assert boxes and all(box.width() <= 40 and box.height() <= 40 for box in boxes), boxes


def exposed(screen: BreathingScreen) -> bool:
    window = screen.windowHandle()
    return window is not None and window.isExposed()


def test_it_shows_thirty_pictures_a_second_and_none_before_the_first_breath(pause: Break) -> None:
    waits: list[int] = []

    def look() -> None:
        waits.append(pause.screen._pictures.interval())

    pause.run(
        lambda: until(lambda: exposed(pause.screen)), lambda: pause.at(-1.5), look, lambda: pause.at(1.0), look,
    )
    assert waits == [1500, 33]


@pytest.mark.parametrize(
    ("size", "often"),
    [((1470, 956), 30), ((1728, 1117), 30), ((2560, 1440), 30), ((3440, 1440), 60), ((5120, 2160), 60)],
)
def test_the_dot_never_jumps_by_more_than_a_quarter_of_itself(
    pause: Break, size: tuple[int, int], often: int
) -> None:
    def look() -> None:
        screen = pause.screen
        until(lambda: exposed(screen))
        screen.resize(*size)
        pause.at(1.0)
        wait = screen._pictures.interval() / 1000
        assert round(1 / wait / 10) * 10 == often
        assert size[0] / 10 * wait <= 2 * screen.line.dot / 4

    pause.run(look)


def dot(screen: BreathingScreen) -> QRect:
    """The box around it, in the picture."""

    there = pixels(picture(screen), NIGHT.mark)
    across, down = [pixel.x() for pixel in there], [pixel.y() for pixel in there]
    return QRect(QPoint(min(across), min(down)), QPoint(max(across), max(down)))


@pytest.mark.parametrize("size", [(1190, 745), (3440, 1440)])
def test_the_dot_is_never_cut_in_half(pause: Break, size: tuple[int, int]) -> None:
    seen: list[QRect] = []
    left: list[float] = []

    def look() -> None:
        seen.append(dot(pause.screen))

    def look_at_the_end() -> None:
        """It goes out there, and has another colour in every picture."""

        line = pause.screen.line
        left.extend(line.width() - line._centre(where(at)).x() - line.dot for at in (9.95, 9.999))

    steps: list[Callable[[], object]] = [
        lambda: until(lambda: exposed(pause.screen)), lambda: pause.screen.resize(*size),
    ]
    for second in (1.5, -1.0, 0.0, 0.05, 4.0, 9.6):
        steps += [lambda at=second: pause.at(at), look]  # type: ignore[misc]
    pause.run(*steps, look_at_the_end)
    wide = seen[0].width()
    assert wide > 20 and all(abs(side - wide) <= 1 for box in seen for side in box.size().toTuple()), seen
    assert seen[1].left() <= 1 and left == pytest.approx([0, 0]), "but it goes up to the edges"


def test_with_less_motion_the_dot_takes_a_step_a_second(pause: Break, stillness: None) -> None:
    """One sees how much is left of this way, and nothing goes by."""

    seen: list[tuple[float, str, int]] = []

    def look() -> None:
        screen = pause.screen
        seen.append((round(screen.line._place.x, 2), screen.words.text(), screen._pictures.interval()))

    steps: list[Callable[[], object]] = []
    for second in (-1.0, 0.0, 3.25, 4.0, 4.75, 9.0):
        steps += [lambda at=second: pause.at(at), look]  # type: ignore[misc]
    pause.run(*steps)
    assert seen == [
        (0.05, IN_WORDS, 1000), (0.05, IN_WORDS, 1000), (0.35, IN_WORDS, 750),
        (0.45, OUT_WORDS, 1000), (0.45, OUT_WORDS, 250), (0.95, OUT_WORDS, 1000),
    ]


def test_a_screen_that_nobody_can_see_costs_next_to_nothing_and_still_ends(pause: Break) -> None:
    """Somebody has hidden the app, or gone to another space."""

    waits: list[int] = []

    def hide() -> None:
        pause.screen.hide()
        pause.at(20.0)
        waits.append(pause.screen._pictures.interval())
        QTimer.singleShot(0, lambda: pause.at(LASTS))

    assert pause.run(hide) == (SIT_BACK + LASTS, True)
    assert waits == [1000]


def test_a_lid_that_was_closed_was_a_break_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """The ordinary clock of a process stands still while the Mac sleeps. This one does not."""

    screen, clock = BreathingScreen(sound=Sound), time.clock_gettime_ns
    before = screen._clock()
    monkeypatch.setattr(time, "clock_gettime_ns", lambda which: clock(which) + 3_600 * 10**9)
    assert 3_600 <= screen._clock() - before < 3_610


# -- the pointer ------------------------------------------------------------


def test_the_pointer_is_there_only_for_those_who_move_it(pause: Break) -> None:
    def look() -> None:
        screen, blank = pause.screen, Qt.CursorShape.BlankCursor
        assert screen.cursor().shape() is blank
        QTest.mouseMove(screen, QPoint(700, 700))
        pump()
        QTest.mouseMove(screen, QPoint(705, 705))
        pump()
        assert screen.cursor().shape() is not blank and screen._pointer.isActive()
        assert screen._pointer.interval() == 2_000 and screen.end.cursor().shape() is not blank
        screen._pointer.timeout.emit()
        assert screen.cursor().shape() is blank

    pause.run(look)


def test_the_pointer_is_seen_over_the_words_and_the_line_too(pause: Break) -> None:
    def look() -> None:
        screen = pause.screen
        for part in (screen.words, screen.line, screen.sound.name, screen.camera.name, screen.camera.about):
            assert screen.childAt(part.geometry().center()) is None

    pause.run(look)


# -- on every screen --------------------------------------------------------


SIZES = [(1024, 640), (1190, 745), (1728, 1117), (3440, 1440), (1080, 1920), (5120, 2880)]


@pytest.mark.parametrize("size", SIZES)
def test_it_is_composed_for_the_screen_it_is_on(size: tuple[int, int]) -> None:
    pause = Break()
    screen = pause.screen
    screen.show_at(2.0)
    screen.resize(*size)
    screen.show()
    pump()
    assert_nothing_clipped(screen)
    assert_readable(screen)
    width, height = size
    line, first, last = screen.line, screen.words.geometry(), screen.end.geometry()
    assert (line.x(), line.width()) == (0, width), "from edge to edge"
    assert line.height() < height / 3 and first.bottom() < line.y()
    assert line.geometry().bottom() < last.top()
    assert line.height() < width / 5, "no steeper than one can breathe"
    assert first.left() == width - 1 - last.right() == screen.left.x(), "one margin"
    for choice, words_there in ((screen.sound, screen.words), (screen.camera, screen.about)):
        name, box = choice.name, choice.switch.geometry()
        assert name.y() + name.baseline == words_there.y() + words_there.baseline, "in one line with the words"
        assert box.right() == last.right() and abs(box.center().y() - name.geometry().center().y()) <= 1
    assert screen.sound.name.x() == screen.camera.name.x() == screen.camera.about.x()
    assert screen.camera.switch.y() - screen.sound.switch.geometry().bottom() > 8, "room for a ring"
    assert screen.camera.about.geometry().bottom() < screen.second_line.geometry().top(), "also of a deep breath"
    foot = [one for one in read(screen) if one.part in (screen.left, screen.end)]
    baselines = {one.part.y() + one.part.baseline for one in foot}  # type: ignore[attr-defined]
    assert len(foot) == 2 and len(baselines) == 1
    sizes = screen.words._face.size, screen.about._face.size, screen.left._face.size
    assert sizes[0] <= 84 and sizes[0] > sizes[1] > sizes[2] >= 14
    assert screen.end._face.size == sizes[2], "the button grows as well"
    switch = screen.camera.switch
    assert abs(switch.width() - 34 * sizes[2] / 14) <= 2, "and so does the switch"
    drawn = picture(switch)
    edge = {drawn.pixelColor(drawn.width() - 2, y).name() for y in range(drawn.height())}
    assert edge != {NIGHT.paper.name()}, "up to its edge"
    # The soft edge of the dot has another colour.
    assert dot(screen).width() / sizes[0] == pytest.approx(22 / 33, abs=0.07), "and what one looks at"
    assert strokes(line) == [round(7 * share_of(*size))]


def strokes(line: Line) -> list[int]:
    """How thick everything is that one meets on the way down from its highest point."""

    drawn = picture(line)
    at = round(0.4 * drawn.width())
    column = "".join("x" if drawn.pixelColor(at, y) == NIGHT.ink else " " for y in range(drawn.height()))
    return [len(stroke) for stroke in column.split()]


def test_a_line_that_grows_is_drawn_anew() -> None:
    """Also where its own place stays what it was."""

    night, line = Night(), Line()
    line.setParent(night)
    line.setGeometry(0, 100, 720, 190)
    night.show()
    assert strokes(line) == [7]
    line.grow(2.0)
    assert strokes(line) == [14]


def test_a_dark_window_lies_where_it_is_told_to() -> None:
    """The other windows of the app open in the middle of a screen."""

    night = Night()
    night.move(10, 20)
    night.show()
    assert night.pos() == QPoint(10, 20)


BEGIN = """
import faulthandler
faulthandler.dump_traceback_later(20, exit=True)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication
app = QApplication([])
from cortex.apps.desktop_shell.font_assets import install_application_fonts
install_application_fonts()
from cortex.apps.desktop_shell.views.breathing.night import Night
from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen

left, right = app.screens()
QCursor.setPos(right.geometry().center())
"""

THE_OTHER_ONE = BEGIN + """
screen = BreathingScreen()

def dark():
    return [(one.isVisible(), one.geometry() == left.geometry(), one.grab().toImage().pixelColor(9, 9).name())
            for one in screen._others.dark]

def look():
    app.processEvents()
    print("where the pointer is:", screen.geometry() == right.geometry(), app.activeWindow() is screen)
    print("the other one:", dark())
    [one] = screen._others.dark
    print("lies on top and asks for nothing:", bool(one.windowFlags() & Qt.WindowType.WindowStaysOnTopHint),
          bool(one.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus),
          one.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
    for what, happens in (("come", app.screenAdded), ("gone", app.screenRemoved)):
        for one in screen._others.dark:
            one.close()
        happens.emit(left)
        # Qt has yet to move the windows that were there.
        too_early = any(one.isVisible() for one in screen._others.dark)
        app.processEvents()
        print(f"after a screen has {what}:", "too early" if too_early else dark())
    app.quit()

def breathe():
    QTimer.singleShot(0, look)
    lasted, completed = screen.run()
    print("closed:", completed, lasted < 5, screen._others.dark, screen.isVisible())

QTimer.singleShot(0, breathe)
app.exec()
app.screenAdded.emit(left)
app.processEvents()
print("a screen that comes later:", screen._others.dark)
"""


def with_two_screens(script: str, folder: Path) -> list[str]:
    """What it prints. Qt reads which screens there are as it starts."""

    screens = [
        {"name": name, "x": x, "y": 0, "width": 1000, "height": 700, "logicalDpi": 72, "logicalBaseDpi": 72, "dpr": 1}
        for name, x in (("left", 0), ("right", 1000))
    ]
    kept = folder / "screens.json"
    kept.write_text(json.dumps({"screens": screens}), encoding="utf-8")
    ran = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=60,
        env={**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={kept}"},
    )
    assert ran.returncode == 0, ran.stderr[-2000:]
    return ran.stdout.splitlines()


def test_the_other_screens_are_dark_and_quitting_cortex_closes_them_all(tmp_path: Path) -> None:
    dark = f"[(True, True, '{NIGHT.paper.name()}')]"
    assert with_two_screens(THE_OTHER_ONE, tmp_path) == [
        "where the pointer is: True True", f"the other one: {dark}",
        "lies on top and asks for nothing: True True True",
        f"after a screen has come: {dark}", f"after a screen has gone: {dark}",
        "closed: False True [] False", "a screen that comes later: []",
    ]


A_LID_THAT_OPENS = BEGIN + """
now = [1000.0]

def leaves(*what):
    now[0] = 1000.0
    screen = BreathingScreen(clock=lambda: now[0])
    def wakes():
        now[0] += 3600
        for one in what:
            one(screen)
    QTimer.singleShot(20, wakes)
    print(screen.run()[1], end=" ")
    for _ in range(9):
        app.processEvents()
    print([one.isVisible() for one in app.topLevelWidgets() if isinstance(one, Night) and one.isVisible()])

def counts(screen):
    app.screenAdded.emit(left)

QTimer.singleShot(0, lambda: (leaves(counts, BreathingScreen._go_on), leaves(BreathingScreen._go_on, counts), app.quit()))
app.exec()
"""


def test_no_dark_window_is_left_over(tmp_path: Path) -> None:
    """An hour later the lid opens: macOS counts its screens again, and the break is over. One
    does not know which comes first."""

    assert with_two_screens(A_LID_THAT_OPENS, tmp_path) == ["True []", "True []"]


def test_it_is_night_there_whatever_the_day(pause: Break) -> None:
    pause.screen.show_at(5.0)
    pause.screen.show()
    assert picture(pause.screen).pixelColor(5, 5) == NIGHT.paper
    with counted() as count:
        pump()
    assert count.timers == 0
    assert QApplication.focusWidget() is not pause.screen.end
