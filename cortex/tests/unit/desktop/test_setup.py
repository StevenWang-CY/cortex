"""The window of the first day: five stops, and any of them can be passed."""

from __future__ import annotations

import threading
from itertools import pairwise
from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.timetable import Timetable
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.settings.leaf import Paragraph
from cortex.apps.desktop_shell.views.setup.example import example_day
from cortex.apps.desktop_shell.views.setup.progress import STOPS, Progress
from cortex.apps.desktop_shell.views.setup.window import SetupWindow
from cortex.libs.utils import platform
from cortex.scripts.desktop_scenes.programs import NOT_THERE, AtOnce, OneMac, talking
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    parts,
    picture,
    place,
    pump,
    spoken,
    until,
)
from cortex.tests.unit.desktop.at_rest import assert_at_rest_for_a_while
from cortex.tests.unit.desktop.drawer import FROM_ANTHROPIC, Drawer
from cortex.tests.unit.desktop.first_day import NAMES, Day, files_in, used_before

# -- from stop to stop ------------------------------------------------------


def test_there_are_five_stops_and_the_first_says_what_cortex_does(tmp_path: Path) -> None:
    day = Day(tmp_path)
    assert [stop.words for stop in day.window.route.stops] == NAMES == [name for _, name in STOPS]
    assert "Cortex keeps your place." in day.words and day.buttons() == ["Begin"]


def test_every_stop_can_be_passed_and_nothing_is_changed_by_it(tmp_path: Path) -> None:
    day = Day(tmp_path)
    for name, past in zip(NAMES, ["Begin", "Go on", "Go on without it", "Go on without it", "Only this one"], strict=True):
        assert day.here == name
        day.press(past)
    assert day.ended == [""] and not day.is_open
    assert day.progress.is_over and day.progress.done == (0, 1, 2, 3, 4)
    assert day.sent == [] and day.keys.asked == ["there? direct", "there? bedrock"]
    assert day.programs.standings[0].phase == "apart"


def test_closing_it_answers_nothing(tmp_path: Path) -> None:
    for key in (Qt.Key.Key_Escape, None):
        day = Day(tmp_path)
        day.press("Begin")
        if key is not None:
            QTest.keyClick(day.window, key)
        else:
            day.window.close()
        pump()
        assert not day.window.isVisible() and day.ended == [] and not day.progress.is_over
        files_in(tmp_path)[0].unlink()
    assert not files_in(tmp_path)[1].exists()


def test_somebody_can_go_back_and_forth_on_the_line(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.press("Begin")
    day.go_to("Browser and editor")
    assert day.here == "Browser and editor" and day.progress.done == (0,), "passing by is no answer"
    day.go_to("What it does")
    assert day.buttons() == ["Begin"]
    assert spoken(day.window.route.stops[0]) == "What it does, done"


def test_the_last_stop_can_lead_on_to_settings(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Another Mac")
    day.press("Link another Mac")
    assert day.ended == ["macs"] and day.progress.is_over


def test_whoever_knows_an_older_cortex_sees_what_is_new_and_no_more(tmp_path: Path) -> None:
    used_before(tmp_path)
    day = Day(tmp_path)
    for name, past in (("What it does", "Begin"), ("Focus and strain", "Go on"), ("Another Mac", "Only this one")):
        assert day.here == name
        day.press(past)
    assert day.ended == [""] and Progress(*files_in(tmp_path)).is_over


def test_for_them_closing_it_is_an_answer_too(tmp_path: Path) -> None:
    """They have Cortex, and it does not come back at every start until they have pressed enough."""

    used_before(tmp_path)
    day = Day(tmp_path)
    day.window.close()
    assert Progress(*files_in(tmp_path)).is_over


def test_nothing_is_looked_at_before_somebody_is_there(tmp_path: Path) -> None:
    """The window may be made long before it is shown, or never be shown."""

    for passed in range(3):
        Progress(*files_in(tmp_path)).leave(passed)
    day = Day(tmp_path, show=False)
    pump()
    assert day.here == "Browser and editor" and not day.programs.looked and day.keys.asked == []
    day.window.show()
    pump()
    assert day.programs.looked


def test_nobody_is_asked_to_allow_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cortex counts what the system counts anyway, so no permission of macOS is needed."""

    for name in dir(platform):
        if "permission" in name.lower() and callable(getattr(platform, name)) and name.islower():
            monkeypatch.setattr(platform, name, lambda *_, name=name: pytest.fail(f"{name} was called"))
    day = Day(tmp_path)
    for past in ("Begin", "Go on", "Go on without it", "Go on without it"):
        assert not {"Allow", "System Settings", "permission"} & set(" ".join(day.words).split())
        day.press(past)


# -- the example ------------------------------------------------------------


def _hour(at: int) -> float:
    return at / 3_600_000


def test_the_example_is_told_as_it_is_drawn() -> None:
    """Whoever listens gets the same day as whoever looks."""

    day = example_day()
    first, last = day.strokes[0], day.strokes[-1]
    assert abs(_hour(first.start) - 8.5) < 0.1 and abs(_hour(last.end) - (17 + 40 / 60)) < 0.1
    there, back = [(one, other) for one, other in pairwise(day.strokes) if one.lane != other.lane]
    assert (there[1].lane, back[1].lane) == (1, 0)
    assert abs((_hour(there[0].end) + _hour(there[1].start)) / 2 - 11) < 0.25 and _hour(back[1].start) == 14
    assert [_hour(mark.at) for mark in day.marks] == [12, 15]
    assert day.spoken == (
        "An example: a day on two Macs, from half past eight to twenty to six. It goes over to"
        " the other Mac at eleven and comes back at two. Cortex spoke at twelve and at three."
    )


def test_what_the_example_shows_is_explained_under_it(tmp_path: Path) -> None:
    """Heavier, underlined, a ring: all three are in it, and nothing that is not."""

    day = Day(tmp_path)
    said = " ".join(day.words)
    assert "heavier where you stayed with one thing, underlined where it was hard going" in said
    assert "A ring is a moment when Cortex spoke." in said
    shown_day = example_day()
    assert any(stroke.weight for stroke in shown_day.strokes) and shown_day.underlined and shown_day.marks
    [drawn] = day.window.findChildren(Timetable)
    assert spoken(drawn) == shown_day.spoken


# -- when Cortex is not running ---------------------------------------------


def test_a_cortex_that_is_not_running_is_said_and_can_be_started_at_every_stop(
    tmp_path: Path,
) -> None:
    day = Day(tmp_path)
    assert not day.window.away.isVisible()
    day.store.lose()
    for name in NAMES:
        day.go_to(name)
        waits = "Nothing can connect until it runs." if name == "Browser and editor" else "What you choose here waits."
        assert f"Cortex isn’t running on this Mac. {waits}" in " ".join(day.words)
    day.press("Start Cortex")
    assert day.starts == 1
    day.store.lose("starting")
    pump()
    assert "Starting Cortex. This takes a few seconds." in day.words
    assert not day.window.away.button.isVisible()
    day.store.lose("stopped", "Cortex didn’t start.", "Another program uses its port.")
    pump()
    assert "Cortex didn’t start. Another program uses its port." in day.words
    assert day.window.away.button.isVisible()
    day.store.hear({"settings": {}})
    pump()
    assert not day.window.away.isVisible()


def test_whoever_starts_it_with_return_does_not_press_what_comes_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    day = Day(tmp_path)
    day.store.lose()
    day.window.start_wanted.connect(lambda: day.store.lose("starting"))
    day.window.away.button.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(3):
        QTest.keyClick(day.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    assert day.starts == 1 and day.here == "What it does"
    assert day.window.focusWidget() is day.window.main


# -- size and rest ----------------------------------------------------------


@pytest.mark.parametrize("size", [(640, 480), (820, 560), (1500, 950)])
def test_every_stop_holds_at_every_size(tmp_path: Path, size: tuple[int, int]) -> None:
    mac = OneMac(dict.fromkeys(("chrome", "edge", "vscode", "cursor"), NOT_THERE))
    day = Day(tmp_path, mac)
    day.programs.look()
    day.programs.connect_to("chrome")
    day.window.resize(*size)
    for running in (True, False):
        if not running:
            day.store.lose()
        for name in NAMES:
            day.go_to(name)
            assert_nothing_clipped(day.window)
            assert day.window.main.isVisible()


def test_in_a_large_window_nothing_runs_away(tmp_path: Path) -> None:
    """440 for a paragraph, 640 for a row with its control, and the example as wide as those."""

    day = Day(tmp_path)
    day.store.lose()
    day.window.resize(1500, 950)
    left = place(day.window.stops[0], day.window).left()
    assert left == 226 and place(day.window.route, day.window).top() < 40, "the line stands at the top left"
    for name in NAMES:
        day.go_to(name)
        for part in parts(day.window.stops[day.window.here].content):
            assert part.mapTo(day.window, QPoint(part.width(), 0)).x() <= left + 640, part
            if isinstance(part, Paragraph):
                assert part.block.width <= 440
        for around in (day.window.away, day.window.main.parentWidget()):
            assert around is not None and place(around, day.window).right() <= left + 640


def test_at_every_stop_it_comes_to_rest(tmp_path: Path) -> None:
    day = Day(tmp_path)
    for name in NAMES:
        day.go_to(name)
        assert_at_rest_for_a_while(day.window)


def test_the_example_draws_itself_once_and_then_rests(tmp_path: Path) -> None:
    day = Day(tmp_path, show=False)
    kept: dict[str, str] = {}
    moving = SetupWindow(
        Progress(*files_in(tmp_path)), day.store, day.programs, day.keys, errands=AtOnce(),
        first=FirstLook(kept),
    )
    [drawn] = moving.findChildren(Timetable)
    moving.show()
    pump()
    begins = picture(drawn)
    assert_at_rest_for_a_while(moving)
    assert begins != picture(drawn) and kept == {FirstLook.KEY: "an example"}


def test_there_is_a_line_over_the_buttons_only_if_the_page_goes_on_below_them(
    tmp_path: Path
) -> None:
    day = Day(tmp_path, OneMac(dict.fromkeys(("chrome", "edge", "vscode", "cursor"), NOT_THERE)))

    def cut() -> list[bool]:
        return [edge._cut for edge in day.window._edges if edge.isVisible()]

    assert cut() == [False]
    day.go_to("Browser and editor")
    day.press("Connect Chrome")
    pump(10)
    assert cut() == [True]


# -- the end ----------------------------------------------------------------


def test_once_it_is_over_the_window_is_gone_and_so_are_its_ears(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Another Mac")
    day.press("Only this one")
    assert day.ended == [""] and not shiboken6.isValid(day.window)
    day.store.change("keyboard_and_mouse", False)
    day.store.lose()
    day.programs.look()
    day.programs.hear(talking("chrome"))


def test_a_window_that_goes_in_the_middle_of_it_hears_nothing_more(tmp_path: Path) -> None:
    keys, errands = Drawer(), Errands()
    keys.gate = threading.Event()
    day = Day(tmp_path, keys=keys, errands=errands)
    day.go_to("Claude")
    until(lambda: not errands._asked)
    day.key_line.setText(FROM_ANTHROPIC)
    day.press("Let Claude write")
    day.window.close()
    day.window.deleteLater()
    pump()
    assert not shiboken6.isValid(day.window)
    day.store.change("breaks", True)
    keys.gate.set()
    until(lambda: not errands._asked)
    assert day.key_changed == 0 and not day.store.now.claude, "nobody is there who has asked for it"


def test_whoever_hears_that_it_is_over_can_still_ask_the_window(tmp_path: Path) -> None:
    """It goes only after everybody has been told. By then nobody sees it any more."""

    day = Day(tmp_path)
    seen: list[bool] = []
    day.window.finished.connect(lambda _: seen.append(day.window.isHidden()))
    day.go_to("Another Mac")
    day.press("Link another Mac")
    assert seen == [True]
