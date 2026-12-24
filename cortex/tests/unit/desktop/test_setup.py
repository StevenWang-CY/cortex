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
from cortex.apps.desktop_shell.views.now import STARTING
from cortex.apps.desktop_shell.views.programs.rows import ProgramRows
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, WIDEST, Paragraph
from cortex.apps.desktop_shell.views.setup.example import example_day
from cortex.apps.desktop_shell.views.setup.progress import STOPS, Progress
from cortex.apps.desktop_shell.views.setup.window import SetupWindow
from cortex.libs.utils import platform
from cortex.scripts.desktop_scenes import STOPPED, after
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
    for name, past in zip(NAMES, ["Begin", "Go on", "Go on without it", "Go on", "Only this one"], strict=True):
        assert day.here == name
        day.press(past)
    assert day.ended == [""] and not day.is_open
    assert day.progress.is_over and day.progress.done == (0, 1, 2, 3, 4)
    assert day.sent == [] and day.keys.asked == ["there? direct", "there? bedrock"]
    assert day.programs.standings[0].phase == "apart"


def test_closing_it_answers_nothing_and_leads_on_all_the_same(tmp_path: Path) -> None:
    """Whoever closes it is somewhere in Cortex then, and is asked the rest another time."""

    day = Day(tmp_path)
    day.press("Begin")
    QTest.keyClick(day.window, Qt.Key.Key_Escape)
    assert day.is_open and day.ended == [], "Escape closes no window"
    day.window.close()
    pump()
    assert not day.is_open and day.ended == [""] and not day.progress.is_over
    assert not files_in(tmp_path)[1].exists()
    assert Day(tmp_path).here == "Focus and strain", "it goes on where they were"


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


def test_whoever_knows_an_older_cortex_begins_at_what_is_new(tmp_path: Path) -> None:
    """And reads at once why there is a window like on the first day."""

    used_before(tmp_path)
    day = Day(tmp_path)
    assert day.here == "Focus and strain"
    assert "New in Cortex: it estimates how long you stay with one thing." in " ".join(day.words)
    for name, past in (("Focus and strain", "Go on"), ("Another Mac", "Only this one")):
        assert day.here == name
        day.press(past)
    assert day.ended == [""] and Progress(*files_in(tmp_path)).is_over


def test_it_counts_as_told_only_once_it_was_on_the_screen(tmp_path: Path) -> None:
    """Whoever has seen it is not shown it again at every start, whatever they have pressed. Whoever
    has not, because the window was made and never shown, still is."""

    used_before(tmp_path)
    day = Day(tmp_path, show=False)
    assert not Progress(*files_in(tmp_path)).is_over
    day.window.show()
    assert Progress(*files_in(tmp_path)).is_over
    day.window.close()
    assert day.ended == [""]


def test_to_somebody_new_it_is_no_news(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.press("Begin")
    assert "Cortex can tell how long you stay with one thing." in " ".join(day.words)
    assert "New in Cortex" not in " ".join(day.words) and not day.progress.is_over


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
    for past in ("Begin", "Go on", "Go on without it", "Go on"):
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
    assert "Heavier where you stayed with one thing, underlined where it was hard going" in said
    assert "A ring is where Cortex spoke." in said
    shown_day = example_day()
    assert any(stroke.weight for stroke in shown_day.strokes) and shown_day.underlined and shown_day.marks
    [drawn] = day.window.findChildren(Timetable)
    assert spoken(drawn) == shown_day.spoken


# -- when Cortex is not running ---------------------------------------------


WAITS = {
    "Focus and strain": "What you choose here waits.", "Claude": "What you choose here waits.",
    "Browser and editor": "Nothing can connect until it runs.",
}
"""What it means that Cortex is not there, at the stops where it means anything."""


@pytest.mark.parametrize("name", NAMES)
def test_that_cortex_is_not_there_is_said_where_something_waits_for_it(tmp_path: Path, name: str) -> None:
    """And where somebody can do something about it. Nothing else moves for that."""

    day = Day(tmp_path)
    day.go_to(name)
    both = (day.window.main, day.window.aside)
    parts = (day.window.stops[day.window.here].first_line, *(one for one in both if one.isVisible()))
    before = [place(part, day.window) for part in parts]
    for away in (STARTING, after("taken"), STOPPED):
        day.store.lose(away)
        pump()
        there = name in WAITS and bool(away.remedies)
        assert (f"{away.title} {WAITS.get(name)}" in day.words) is there
        assert day.window.away.isVisible() is there
        assert [place(part, day.window) for part in parts] == before
    if name in WAITS:
        day.press("Start Cortex")
        day.press("Show the log")
        assert day.remedies == ["start", "log"]
    day.store.hear({"settings": {}})
    pump()
    assert not day.window.away.isVisible()


def test_whoever_starts_it_with_return_does_not_press_what_comes_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    day = Day(tmp_path)
    day.go_to("Focus and strain")
    day.store.lose(STOPPED)
    day.window.remedy_wanted.connect(lambda _: day.store.lose(STARTING))
    day.window.remedies.parts["start"].setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(3):
        QTest.keyClick(day.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    assert day.remedies == ["start"] and day.here == "Focus and strain"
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
            day.store.lose(STOPPED)
        for name in NAMES:
            day.go_to(name)
            assert_nothing_clipped(day.window)
            assert day.buttons(), "there is a way on"


def test_in_a_large_window_nothing_runs_away(tmp_path: Path) -> None:
    """440 for a paragraph, 640 for a row with its control, and the example as wide as those."""

    day = Day(tmp_path)
    day.store.lose(STOPPED)
    day.window.resize(1500, 950)
    left = place(day.window.stops[0], day.window).left()
    assert left == 238 - SIDE and place(day.window.route, day.window).top() < 40, "the line stands at the top left"
    for name in NAMES:
        day.go_to(name)
        for part in parts(day.window.stops[day.window.here].content):
            assert part.mapTo(day.window, QPoint(part.width(), 0)).x() <= left + WIDEST, part
            if isinstance(part, Paragraph):
                assert part.block.width <= 440
        for around in (day.window.away, day.window.main.parentWidget()):
            assert around is not None and place(around, day.window).right() <= left + WIDEST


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
    QTest.mouseClick(day.window.findChildren(ProgramRows)[0].rows["chrome"].act, Qt.MouseButton.LeftButton)
    pump(10)
    assert cut() == [True]


# -- the end ----------------------------------------------------------------


def test_once_it_is_over_the_window_is_gone_and_so_are_its_ears(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Another Mac")
    day.press("Only this one")
    assert day.ended == [""] and not shiboken6.isValid(day.window)
    day.store.change("keyboard_and_mouse", False)
    day.store.lose(STOPPED)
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
    day.store.change("look_if_there", True)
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
