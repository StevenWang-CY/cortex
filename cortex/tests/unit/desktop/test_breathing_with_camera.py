"""The person's own breath beside the line, and their pulse before and after."""

from __future__ import annotations

import asyncio
import random
import subprocess
import sys
from collections.abc import Callable, Iterator
from functools import partial

import pytest
from PySide6.QtCore import QEvent, QObject, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPaintEvent, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.application.clock import FakeClock
from cortex.apps.desktop_shell.theme.palette import NIGHT
from cortex.apps.desktop_shell.ui import text as ui_text
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.breathing import with_camera
from cortex.apps.desktop_shell.views.breathing.large import LargeSwitch
from cortex.apps.desktop_shell.views.breathing.model import LASTS, SIT_BACK, where
from cortex.apps.desktop_shell.views.breathing.trail import AHEAD, OVER, Trail
from cortex.apps.desktop_shell.views.breathing.with_camera import ABOUT, NAME
from cortex.apps.desktop_shell.views.keyboard import is_by_key
from cortex.libs.schemas.realtime import Breath, CameraAct
from cortex.services.camera import Followed, Value
from cortex.services.looking import Looking
from cortex.tests.support.clients import FakeClient
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    assert_readable,
    chain,
    picture,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.unit.desktop.breathing_break import BEGAN, Break, words

RATE = 15
ON = {"breathe_with_camera": True}


def along(begin: float, end: float) -> Iterator[tuple[float, float]]:
    """Somebody who breathes exactly as the line does."""

    for step in range(round(begin * RATE), round(end * RATE) + 1):
        yield step / RATE, 2 * where(step / RATE).y - 1


def trail(begin: float, end: float, now: float) -> Trail:
    found = Trail()
    found.hear(along(begin, end))
    found.go_on(now)
    return found


# -- what is to be seen of it -----------------------------------------------


def test_it_needs_no_qt() -> None:
    script = (
        "import sys, cortex.apps.desktop_shell.views.breathing.trail;"
        "assert not [name for name in sys.modules if name.startswith('PySide6')]"
    )
    subprocess.run([sys.executable, "-c", script], check=True, timeout=30)


def test_every_moment_stands_where_the_dot_was_then() -> None:
    """Whoever breathes exactly with the line hides behind it."""

    for piece in trail(20.0, 28.5, now=29.0).pieces:
        there = where(piece.since)
        assert (piece.x, piece.y) == pytest.approx((there.x, there.y))


def test_it_goes_out_at_the_right_edge_and_comes_in_at_the_left() -> None:
    found = Trail()
    found.hear([(9.9, 0.2), (10.3, 0.6)])
    out, back = found.go_on(10.4)
    assert (out.to_x, back.x) == (1.0, 0.0)
    assert out.to_y == back.y == pytest.approx((1 + 0.3) / 2), "a quarter of the way between the two"


def test_the_last_breath_makes_room_for_the_dot() -> None:
    for now in (11.0, 14.2, 19.9, 20.0, 263.7):
        shown = trail(0.0, now - 0.4, now).pieces
        dot = where(now).x
        ahead = [piece for piece in shown if dot < piece.to_x and piece.x < dot + AHEAD / 11]
        assert shown and not ahead, now


def test_it_never_becomes_more_than_one_breath() -> None:
    found = Trail()
    for step in range(round(LASTS * 5)):
        at = step / 5
        found.hear((one, 0.0) for one in (at, at + 0.07, at + 0.14))
        found.go_on(at + 0.5)
    assert len(found.pieces) <= 10 * RATE


def test_what_cannot_be_seen_is_not_drawn() -> None:
    found = Trail()
    found.hear([(1.0, 0.1), (1.1, 0.2), (1.2, None), (1.3, 0.4), (1.4, 0.5), (1.95, 0.6), (2.0, 0.7), (2.45, 0.8)])
    assert [(piece.since, round(piece.to_x * 10, 2)) for piece in found.go_on(3.0)] == [
        (1.0, 1.1), (1.3, 1.4), (1.95, 2.0), (2.0, 2.45),
    ], "neither the hole nor more than half a second without a word is bridged"


def test_a_very_deep_breath_stays_in_the_room_there_is_for_it() -> None:
    found = Trail()
    found.hear([(1.0, 9.0), (1.1, 9.0), (1.2, -9.0)])
    heights = {piece.y for piece in found.go_on(2.0)} | {piece.to_y for piece in found.pieces}
    assert heights == {1 + OVER, -OVER}


def test_only_what_is_newer_counts() -> None:
    found = Trail()
    found.hear([(-1.0, 0.5), (-0.5, 0.5), (0.5, 0.0), (0.6, 0.0)])
    assert [piece.since for piece in found.go_on(1.0)] == [0.5], "and nothing from before the first breath"
    found.hear([(0.5, 1.0), (0.6, 1.0), (0.55, 1.0)])
    assert found.go_on(1.0) == []


def test_any_order_and_any_height_can_come() -> None:
    chance = random.Random(7)
    found, now = Trail(), 0.0
    for _ in range(4_000):
        now += chance.random() / 4
        found.hear(
            (now + chance.uniform(-2, 0.1), chance.choice([None, chance.uniform(-3, 3)])) for _ in range(3)
        )
        found.go_on(now)
        for piece in found.pieces:
            assert 0 <= piece.x <= piece.to_x <= 1 and now - 10 <= piece.since <= now + 0.1
            assert -OVER <= min(piece.y, piece.to_y) <= max(piece.y, piece.to_y) <= 1 + OVER


# -- the switch -------------------------------------------------------------


def test_nobody_is_looked_at_unless_they_want_it() -> None:
    pause, seen = Break(), list[str]()
    pause.run(lambda: pause.at(12.0), lambda: seen.extend(words(pause.screen)))
    assert pause.wanted == [] and pause.kept == {}
    assert NAME in seen and ABOUT.startswith(seen[seen.index(NAME) + 1])


def test_it_is_remembered() -> None:
    pause = Break()
    pause.run(lambda: pause.at(12.0), pause.press_the_switch)
    assert pause.wanted == [True, False], "and let go of when the screen closes"
    again, at_once = Break(pause.kept), list[bool]()
    again.run(lambda: at_once.extend(again.wanted), again.press_the_switch, lambda: again.at(13.0))
    assert at_once == [True] and again.wanted == [True, False]
    third = Break(pause.kept)
    third.run(lambda: third.at(12.0))
    assert third.wanted == [], "it was switched off the last time"


@pytest.mark.parametrize(("kept", "on"), [(True, True), ("true", True), (False, False), ("false", False), ("", False)])
def test_what_the_settings_of_qt_make_of_a_yes(kept: object, on: bool) -> None:
    pause = Break({"breathe_with_camera": kept})
    pause.run(lambda: pause.at(1.0))
    assert pause.wanted == ([True, False] if on else [])


def test_what_it_does_is_written_there_until_one_can_see_it() -> None:
    pause, seen = Break(), list[list[str]]()
    switch = pause.screen.camera.switch

    def look() -> None:
        seen.append(words(pause.screen))

    pause.run(lambda: pause.at(12.0), pause.press_the_switch, look, pause.press_the_switch, look)
    assert ABOUT not in " ".join(seen[0]) and ABOUT in " ".join(seen[1])
    assert spoken(switch) == NAME and switch.whatsThis() == ABOUT
    assert not switch.isChecked()


def test_whoever_switches_it_off_the_next_time_can_read_all_of_it() -> None:
    """The words have found their place while there were none."""

    pause = Break(dict(ON))
    pause.run(lambda: pause.at(1.0))
    pause.now = BEGAN

    def look() -> None:
        assert_nothing_clipped(pause.screen)
        assert_readable(pause.screen)

    pause.run(pause.press_the_switch, look, pause.press_the_switch, pause.press_the_switch, look)


def test_once_it_is_off_nothing_of_it_is_left() -> None:
    pause, seen = Break(dict(ON)), list[object]()

    def look() -> None:
        seen.append((len(pause.screen.second_line._trail.pieces), pause.screen.camera.pulse))

    pause.run(
        lambda: pause.breathes(along(20.0, 25.0)), lambda: pause.tells(76, 71),
        lambda: pause.at(25.4), look, pause.press_the_switch, look,
        lambda: pause.breathes(along(25.1, 25.3)), lambda: pause.tells(76, 70),
        lambda: pause.at(25.8), look, lambda: pause.at(LASTS), lambda: pytest.fail("there is nothing to tell"),
    )
    assert seen == [(5 * RATE, "Your pulse went from 76 to 71 a minute."), (0, ""), (0, "")]


@pytest.mark.parametrize("at", [0.0, 0.4, 1.0])
def test_it_is_the_switch_there_is_everywhere(at: float) -> None:
    usual, large = Switch(), LargeSwitch()
    for one in (usual, large):
        shown(one)
        one._knob.jump(at)
        one.resize(one.sizeHint())
    assert usual.size() == large.size() and picture(usual) == picture(large)
    large.grow(2.0)
    assert (large.sizeHint().width(), large.sizeHint().height()) == (68, 40)


def test_it_can_be_reached_and_pressed_without_a_pointer() -> None:
    pause, order = Break(), list[object]()

    def press() -> None:
        until(pause.screen.isActiveWindow)
        order.extend(chain(pause.screen))
        pause.screen.setFocus()
        for _ in range(2):
            QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)

    pause.run(press)
    assert order == [pause.screen.sound.switch, pause.screen.camera.switch, pause.screen.end]
    assert pause.wanted == [True, False]


@pytest.mark.parametrize(
    ("why", "said"),
    [
        ("you are on a call", "You are on a call."), ("You are on a call.", "You are on a call."),
        ("macOS doesn’t let Cortex use the camera", "macOS doesn’t let Cortex use the camera."),
    ],
)
@pytest.mark.parametrize("at", [0.0, 100.0])
def test_if_the_camera_is_closed_it_says_why(why: str, said: str, at: float, monkeypatch: pytest.MonkeyPatch) -> None:
    """It was not opened, or it had to close: the words hold for both."""

    heard: list[str] = []
    monkeypatch.setattr(with_camera, "say", lambda _part, text: heard.append(text))
    pause, seen = Break(dict(ON)), list[str]()
    pause.run(
        lambda: pause.at(at), lambda: pause.tells(refused=why),
        lambda: seen.extend(words(pause.screen)), lambda: pause.at(LASTS),
        lambda: pytest.fail("there is no answer to wait for"),
    )
    assert heard == [f"The camera is closed. {said}"] and heard[0] in " ".join(seen)
    assert not pause.screen.camera.switch.isChecked() and pause.wanted == [True]
    assert pause.kept == ON, "the next time there may be no call"
    pause.now = BEGAN
    pause.run(lambda: heard.append(pause.screen.camera.switch.whatsThis()))
    assert pause.wanted == [True, True, False] and heard[-1] == ABOUT


def test_whoever_answers_at_once_is_heard() -> None:
    """Cortex may run in this very process."""

    pause = Break(dict(ON))
    pause.screen.camera_wanted.connect(lambda _: pause.tells(refused="it is switched off"))
    pause.run(lambda: pause.at(1.0))
    assert not pause.screen.camera.switch.isChecked() and pause.wanted == [True]


def test_after_a_refusal_it_can_be_tried_again() -> None:
    pause, seen = Break(), list[list[str]]()

    def look() -> None:
        seen.append(words(pause.screen))

    pause.run(
        lambda: pause.at(1.0), pause.press_the_switch, lambda: pause.tells(refused="another program has it"),
        pause.press_the_switch, look, pause.press_the_switch, look,
    )
    assert pause.wanted == [True, True, False]
    assert not any("is closed" in " ".join(one) for one in seen), "that was the last time"


class Camera:
    """Opens and closes as it is told, and may refuse or give up at any time."""

    def __init__(self, pause: Break) -> None:
        self.open = False
        self._pause = pause
        pause.screen.camera_wanted.connect(self._told)

    def _told(self, wanted: bool) -> None:
        assert wanted is not self.open, "it was told the same twice"
        self.open = wanted

    def gives_up(self) -> None:
        if self.open:
            self.open = False
            self._pause.tells(refused="you are on a call")


def test_whatever_happens_the_camera_is_closed_at_the_end() -> None:
    chance = random.Random(11)
    pause = Break()
    camera, ends = Camera(pause), set[tuple[bool, bool]]()
    for _ in range(60):
        pause.now, at = BEGAN, 0.0
        steps: list[Callable[[], object]] = []
        for _ in range(chance.randrange(1, 14)):
            at += chance.choice([0.0, 0.03, 1.0, 37.0, 90.0])
            steps.append(chance.choice([
                partial(pause.at, at), pause.press_the_switch, camera.gives_up,
                partial(pause.breathes, list(along(at, at + 1))),
                partial(pause.tells, 76, chance.choice([None, 70])),
                partial(QTest.keyClick, pause.screen, chance.choice([Qt.Key.Key_A, Qt.Key.Key_Escape])),
            ]))
            steps.append(pump)
        lasted, completed = pause.run(*steps)
        assert not camera.open and not pause.screen.isVisible()
        assert completed is (lasted >= SIT_BACK + LASTS)
        ends.add((completed, bool(pause.kept.get("breathe_with_camera"))))
    assert len(ends) == 4, "all of it has happened: to the end or not, with the camera on or off"


# -- the drawing ------------------------------------------------------------


def thin(pause: Break) -> Callable[[float, float], bool]:
    """Whether the thin line is in the picture at that place of the line to follow."""

    image, line = picture(pause.screen), pause.screen.line
    colour = NIGHT.ink_2

    def there(x: float, level: float) -> bool:
        at = QPointF(x * line.width(), line.y() + line.height_at(level)).toPoint()
        near = [image.pixelColor(at.x(), at.y() + away) for away in range(-2, 3)]
        return any(_like(one, colour) for one in near)

    return there


def _like(one: QColor, other: QColor) -> bool:
    return all(abs(a - b) <= 12 for a, b in zip(one.getRgb(), other.getRgb(), strict=True))


def flat(begin: float, end: float, height: float | None) -> Iterator[tuple[float, float | None]]:
    for step in range(round(begin * RATE), round(end * RATE) + 1):
        yield step / RATE, height


def test_the_own_breath_is_a_thin_line_in_the_same_picture() -> None:
    pause, seen, thick = Break(dict(ON)), list[bool](), list[int]()

    def look() -> None:
        there = thin(pause)
        # Three quarters of the way up, then not to be seen, then up there again, then a breath
        # out that is far deeper than the line.
        seen.extend([there(0.05, 0.75), there(0.15, 0.75), there(0.25, 0.75), there(0.5, -OVER), there(0.62, -OVER)])
        image, line = picture(pause.screen), pause.screen.line
        middle, x = round(line.y() + line.height_at(0.75)), round(0.05 * line.width())
        thick.append(sum(image.pixelColor(x, middle + away) != NIGHT.paper for away in range(-8, 9)))

    pause.run(
        lambda: pause.breathes(flat(0.0, 1.0, 0.5)), lambda: pause.breathes(flat(1.07, 2.0, None)),
        lambda: pause.breathes(flat(2.07, 3.0, 0.5)), lambda: pause.breathes(flat(3.07, 6.0, -1.5)),
        lambda: pause.at(6.3), look,
    )
    assert seen == [True, False, True, True, False]
    assert thick[0] in (2, 3), "1.6 pixels in a window, 1.9 on this screen, and their soft edges"


def test_it_lies_under_the_line_to_follow() -> None:
    pause, colours = Break(dict(ON)), list[QColor]()

    def look() -> None:
        line = pause.screen.line
        at = line._point(where(23.0)).toPoint() + line.pos()
        colours.append(picture(pause.screen).pixelColor(at))

    pause.run(lambda: pause.breathes(along(20.0, 26.0)), lambda: pause.at(26.4), look)
    assert colours == [NIGHT.ink]


class Pieces(QObject):
    """Everything that Qt has asked a window to draw again, piece by piece."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.found: list[QRect] = []
        window.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if isinstance(event, QPaintEvent):
            self.found.extend(QRect(piece) for piece in event.region())
        return False


def test_only_what_comes_and_what_goes_is_drawn_again() -> None:
    pause, found = Break(dict(ON)), list[QRect]()

    def look() -> None:
        # The next picture is due by the real clock, and on a slow Mac that is now.
        pause.screen._pictures.stop()
        pump()
        pieces = Pieces(pause.screen)
        pause.breathes(along(26.0, 26.2))
        pump()
        assert pieces.found == [], "there is one clock, and it has not moved"
        pause.at(26.63)
        pump()
        found.extend(pieces.found)

    pause.run(lambda: pause.breathes(along(16.0, 26.0)), lambda: pause.at(26.6), look)
    assert found and sum(piece.width() * piece.height() for piece in found) < 6_000, found
    width = pause.screen.width()
    for second in (6.1, 7.61):  # what has just come, and what the dot comes near to
        assert any(piece.left() <= second / 10 * width <= piece.right() for piece in found), second


def test_drawn_piece_by_piece_it_is_the_same_picture() -> None:
    """Nothing is left behind, no piece is missing, and no seam is to be seen."""

    pause, pictures = Break(dict(ON)), list[QImage]()
    screen = pause.screen

    def low(begin: float, end: float) -> None:
        # Exactly with the line, nobody would see it.
        pause.breathes((at, 0.6 * height - 0.7) for at, height in along(begin, end))

    def three_seconds() -> None:
        kept, pieces = picture(screen), Pieces(screen)
        for step in range(90):
            at = 18.6 + step / 30
            if step % 6 == 0:
                low(at - 0.6, at - 0.4)
            pause.at(at)
            pump()
            again = QRegion()
            for piece in pieces.found:
                again += piece
            screen.render(kept, again.boundingRect().topLeft(), again)
            pieces.found.clear()
        pictures.extend([kept, picture(screen)])

    pause.run(lambda: low(8.0, 18.0), lambda: pause.at(18.5), three_seconds)
    assert pictures[0] == pictures[1]


def test_switching_it_off_wipes_the_line_from_the_screen() -> None:
    pause, found = Break(dict(ON)), list[QRect]()

    def switch_it_off() -> None:
        pump()
        pieces = Pieces(pause.screen)
        pause.press_the_switch()
        pump()
        found.extend(pieces.found)

    pause.run(lambda: pause.breathes(along(20.0, 26.0)), lambda: pause.at(26.4), switch_it_off)
    line = pause.screen.line.geometry()
    assert any(piece.contains(line) for piece in found)


def test_the_next_one_begins_without_the_line_of_the_last_one() -> None:
    pause = Break(dict(ON))
    pause.run(lambda: pause.breathes(along(0.0, 5.0)), lambda: pause.at(5.5))
    before = len(pause.screen.second_line._trail.pieces)
    pause.now = BEGAN
    left: list[int] = []
    pause.run(lambda: left.append(len(pause.screen.second_line._trail.pieces)))
    assert before > 0 and left == [0]


# -- the end ----------------------------------------------------------------


def test_at_the_end_it_tells_the_pulse_and_leaves_time_to_read_it(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(ui_text, "say", lambda _part, text: heard.append(text))
    pause, seen, waits = Break(dict(ON)), list[list[str]](), list[int]()
    screen, said = pause.screen, "Your pulse went from 76 to 70 a minute."

    def look() -> None:
        seen.append(words(screen))
        waits.append(screen._pictures.interval())
        assert_nothing_clipped(screen)

    def look_at_the_last_breath() -> None:
        assert pause.wanted == [True, False]
        assert screen.line._place.x == pytest.approx(1.0)
        look()

    result = pause.run(
        lambda: pause.at(299.0), lambda: pause.at(LASTS), look_at_the_last_breath,
        lambda: pause.tells(76.2, 69.8), lambda: pause.at(LASTS + 1.5), look, lambda: pause.at(LASTS + 11.9), look,
        lambda: pause.at(LASTS + 12.0), lambda: pytest.fail("it is still there"),
    )
    assert "Less than a minute left." in seen[0] and said not in seen[0]
    assert seen[1] == seen[2] == [said, "Close, Esc"], "and nothing else is left to do"
    assert waits == [1500, 10_500, 100], "nothing is drawn while somebody reads"
    assert heard[-1] == said and result == (SIT_BACK + LASTS + 12.0, True)
    assert not any(choice.switch.isVisibleTo(screen) for choice in (screen.sound, screen.camera))


@pytest.mark.parametrize(("at", "told"), [(59.0, True), (200.0, False)])
def test_whoever_switches_it_on_later_has_no_pulse_of_before(at: float, told: bool) -> None:
    pause, seen = Break(), list[str]()
    pause.run(
        lambda: pause.at(at), pause.press_the_switch, lambda: pause.at(LASTS), lambda: pause.tells(76, 70),
        lambda: seen.extend(words(pause.screen)),
    )
    assert ("Your pulse went from 76 to 70 a minute." in seen) is told


def test_the_two_numbers_may_come_one_by_one() -> None:
    pause, seen = Break(dict(ON)), list[str]()
    pause.run(
        lambda: pause.at(60.0), lambda: pause.tells(before=76), lambda: pause.breathes(along(60.0, 61.0)),
        lambda: pause.at(298.0), lambda: pause.tells(after=70), lambda: pause.breathes(along(298.0, 299.0)),
        lambda: pause.at(LASTS), lambda: seen.extend(words(pause.screen)),
    )
    assert seen[0] == "Your pulse went from 76 to 70 a minute."


def test_nobody_is_told_the_pulse_of_the_last_time() -> None:
    pause = Break(dict(ON))
    pause.run(lambda: pause.at(LASTS), lambda: pause.tells(76, 70))
    pause.now = BEGAN
    lasted, _ = pause.run(
        lambda: pause.at(LASTS), lambda: pause.at(LASTS + 1.5), lambda: pytest.fail("there is nothing to tell")
    )
    assert lasted == SIT_BACK + LASTS + 1.5


def test_it_can_be_closed_before_it_is_read() -> None:
    pause = Break(dict(ON))
    result = pause.run(
        lambda: pause.at(LASTS), lambda: pause.tells(76, 70),
        lambda: pause.at(LASTS + 2), lambda: QTest.keyClick(pause.screen, Qt.Key.Key_Escape),
        lambda: pytest.fail("it is still there"),
    )
    assert result == (SIT_BACK + LASTS + 2, True)


@pytest.mark.parametrize(("before", "after"), [(None, None), (76.0, None), (None, 70.0)])
def test_without_both_there_is_nothing_to_say(before: float | None, after: float | None) -> None:
    pause, seen = Break(dict(ON)), list[str]()
    result = pause.run(
        lambda: pause.at(LASTS), lambda: pause.tells(before, after), lambda: seen.extend(words(pause.screen)),
        lambda: pause.at(LASTS + 1.5), lambda: pytest.fail("it is still there"),
    )
    assert "pulse" not in " ".join(seen) and result == (SIT_BACK + LASTS + 1.5, True)


def test_what_was_known_before_a_call_came_is_told_at_the_end() -> None:
    pause, seen = Break(dict(ON)), list[str]()
    pause.run(
        lambda: pause.at(280.0), lambda: pause.tells(80, 75, refused="you are on a call"),
        lambda: seen.append(words(pause.screen)[0]), lambda: pause.at(LASTS), lambda: seen.extend(words(pause.screen)),
    )
    assert seen == ["Breathe in as it rises.", "Your pulse went from 80 to 75 a minute.", "Close, Esc"]


@pytest.mark.parametrize(
    ("at", "by_key", "then"),
    [
        ("camera", True, "end"), ("camera", False, "screen"), ("sound", True, "end"), ("sound", False, "screen"),
        ("end", True, "end"), ("end", False, "end"),
    ],
)
def test_the_keyboard_is_not_left_with_a_switch_that_has_gone(at: str, by_key: bool, then: str) -> None:
    """Whoever came with it finds the one button there is. Nobody else closes this by accident."""

    pause = Break(dict(ON))
    screen, seen = pause.screen, list[object]()
    places = {
        "sound": screen.sound.switch, "camera": screen.camera.switch, "end": screen.end, "screen": screen,
    }

    def arrive() -> None:
        until(screen.isActiveWindow)
        places[at].setFocus(Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.MouseFocusReason)

    pause.run(
        arrive, lambda: pause.at(LASTS), lambda: pause.tells(76, 70),
        lambda: seen.extend([QApplication.focusWidget(), is_by_key(QApplication.focusWidget())]),
    )
    assert seen == [places[then], by_key]


def test_somebody_who_goes_on_talking_does_not_keep_the_screen_dark() -> None:
    pause = Break(dict(ON))

    def goes_on() -> None:
        pause.tells(76, 70)

    pause.run(
        lambda: pause.at(LASTS), goes_on, lambda: pause.at(LASTS + 11), goes_on,
        lambda: pause.at(LASTS + 12), lambda: pytest.fail("it is still there"),
    )


def test_whoever_leaves_early_hears_no_word_about_it() -> None:
    pause = Break(dict(ON))
    result = pause.run(
        lambda: pause.at(250.0), lambda: pause.tells(76, 70),
        lambda: QTest.keyClick(pause.screen, Qt.Key.Key_Escape), lambda: pytest.fail("it is still there"),
    )
    assert result == (SIT_BACK + 250.0, False) and pause.wanted == [True, False]


def test_what_comes_after_the_screen_has_gone_comes_too_late(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(with_camera, "say", lambda _part, _text: pytest.fail("nobody is there"))
    pause = Break(dict(ON))
    pause.run(lambda: pause.at(LASTS + 20))
    pause.tells(76, 70, refused="you are on a call")
    seen: list[str] = []
    pause.now = BEGAN
    pause.run(lambda: seen.extend(words(pause.screen)), lambda: pause.at(LASTS), lambda: seen.extend(words(pause.screen)))
    assert not [one for one in seen if "pulse" in one or "is closed" in one]


def test_the_next_one_begins_with_everything_in_its_place() -> None:
    pause, seen, places = Break(dict(ON)), list[str](), list[list[QRect]]()
    screen = pause.screen

    def look() -> None:
        choices = (screen.sound.name, screen.sound.switch, screen.camera.name, screen.camera.switch)
        places.append([part.geometry() for part in (screen.words, screen.about, screen.left, *choices, screen.end)])

    pause.run(look, lambda: pause.at(LASTS), lambda: pause.tells(76, 70))
    pause.now = BEGAN
    pause.run(look, lambda: seen.extend(words(pause.screen)))
    assert places[0] == places[1]
    assert seen == [
        "Breathe in as it rises.", "In for four seconds, out for six.",
        "About five minutes left.", "With a sound", NAME, "Stop, Esc",
    ]
    assert pause.screen.camera.switch.isVisibleTo(pause.screen)


# -- together with the daemon -----------------------------------------------


def told_by_the_daemon(*what: Callable[[PlayedEyes], object]) -> list[Breath]:
    """What the window hears when the camera sees that. The daemon's part is the real one, the
    camera is played, and this Mac has slept for ten of its last sixteen minutes."""

    clock = FakeClock(mono_ns=round((BEGAN - 600) * 1e9), slept_ns=600 * 10**9)
    assert clock.continuous_ns() == BEGAN * 1e9
    eyes, window, tasks = PlayedEyes(), FakeClient("window", "desktop"), set[asyncio.Task[object]]()

    async def play() -> None:
        looking = Looking(
            eyes, clock, paused=lambda: False, note=lambda _: None,
            spawn=lambda work, _: tasks.add(asyncio.create_task(work)),  # type: ignore[arg-type]
        )
        await looking.press(window, CameraAct(what="breath", on=True))
        for one in what:
            await asyncio.sleep(0)
            one(eyes)
        await asyncio.gather(*tasks)

    asyncio.run(play())
    return [Breath.model_validate(said) for said in window.told("BREATH")]


def test_what_the_camera_sees_stands_where_the_dot_was_then() -> None:
    first = BEGAN + SIT_BACK
    points = [(first + at, height) for at, height in along(20.0, 24.0)]
    heard = told_by_the_daemon(lambda eyes: eyes.breathes(*points), lambda eyes: eyes.ends())
    pause = Break(dict(ON))
    pause.run(lambda: [pause.screen.hear(one) for one in heard], lambda: pause.at(24.4))
    pieces = pause.screen.second_line._trail.pieces
    assert len(pieces) == 4 * RATE
    assert all((piece.x, piece.y) == pytest.approx((where(piece.since).x, where(piece.since).y)) for piece in pieces)


@pytest.mark.parametrize(
    "why", ["You are on a call.", "The camera was unplugged.", "macOS doesn’t let Cortex use the camera."]
)
def test_the_reasons_of_the_camera_are_sentences_here(why: str) -> None:
    heard, pause = told_by_the_daemon(lambda eyes: eyes.refuses(why)), Break(dict(ON))
    pause.run(lambda: pause.at(3.0), lambda: [pause.screen.hear(one) for one in heard])
    assert pause.screen.camera.switch.whatsThis() == f"The camera is closed. {why}"


def test_the_pulse_comes_with_the_last_word_of_the_camera() -> None:
    def ends(eyes: PlayedEyes) -> None:
        eyes.breath = Followed(Value(76.2, 0.95), Value(69.8, 0.95))
        eyes.ends()

    heard, pause, seen = told_by_the_daemon(ends), Break(dict(ON)), list[str]()
    pause.run(
        lambda: pause.at(1.0), lambda: pause.at(LASTS), lambda: [pause.screen.hear(one) for one in heard],
        lambda: seen.extend(words(pause.screen)),
    )
    assert seen[0] == "Your pulse went from 76 to 70 a minute."
