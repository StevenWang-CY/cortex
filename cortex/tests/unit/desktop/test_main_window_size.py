"""How large the window of the app is, where it stands, and where it was left."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt

from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.window import MainWindow, Place
from cortex.tests.support.desktop import place, pump, shown, until
from cortex.tests.support.today import day, go, main_window


def room(made: MainWindow) -> QRect:
    return made.screen().availableGeometry()


# -- how large it is --------------------------------------------------------


@pytest.mark.parametrize("state", ["nothing yet", "one Mac", "two Macs", "paused", "day ended"])
def test_at_today_it_is_as_high_as_what_there_is_to_say(state: str) -> None:
    """At the width it has. Nothing scrolls, and nothing is left over."""

    made = main_window()
    made.today.apply_day(day(state, rev=2))
    pump()
    last = place(made.today.foot, made)
    assert last.bottom() + 1 == made.height() and not made.today.page.verticalScrollBar().maximum()
    assert made.minimumHeight() == made.maximumHeight() == made.height()
    above = place(made.today.page.content, made)
    assert last.top() - above.bottom() <= 2, "the buttons stand right below the last words"


def test_it_becomes_higher_or_lower_with_the_words_that_come_and_go_and_never_in_between() -> None:
    """Its upper edge stays. Nobody sees new words in a window that is still too low for them."""

    made = main_window()
    at, before = made.pos(), made.height()
    for rev, state in enumerate(("one Mac", "two Macs", "day ended", "two Macs"), start=2):
        made.today.apply_day(day(state, rev=rev))
        assert made.height() == made.head.height() + made.today.height_at(400), "in the same moment"
        assert made.pos() == at
    assert made.height() == before
    made.today.apply_day(day(rev=9, detail="One hour twenty on it, since 14:08."))
    assert made.height() == before, "a minute more is not another height"


def test_whoever_writes_a_goal_has_the_room_for_it() -> None:
    made = main_window()
    before = made.height()
    made.today.goal.begin()
    pump()
    assert made.height() > before and not made.today.page.verticalScrollBar().maximum()
    made.today.goal.end()
    pump()
    assert made.height() == before


def test_there_somebody_can_make_it_wider_and_not_higher() -> None:
    made = main_window()
    least, most = made.today.WIDE
    assert (made.width(), made.minimumWidth(), made.maximumWidth()) == (400, least, most)
    long = day(rev=2, title="Rewrite the section on failure models so that everybody understands it")
    made.today.apply_day(long)
    pump()
    high = made.height()
    made.resize(most, high)
    pump()
    assert made.width() == most and made.height() < high, "the same words need fewer lines"
    assert place(made.today.foot, made).bottom() + 1 == made.height()


def test_for_the_other_places_it_grows_to_the_right_and_its_corner_stays() -> None:
    made = main_window()
    at, small = made.pos(), made.size()
    for where in ("days", "settings"):
        go(made, where)
        assert made.size() == QSize(860, 640) and made.pos() == at
    assert made.maximumWidth() > 10_000, "here anybody may make it as large as they like"
    go(made, "today")
    assert made.size() == small and made.pos() == at


def test_the_places_stay_under_the_pointer_when_the_window_grows() -> None:
    made = main_window()

    def boxes() -> list[tuple[int, int]]:
        return [(box.left(), box.top()) for box in (place(one, made) for one in made.head.places.places)]

    before = boxes()
    go(made, "days")
    assert boxes() == before
    made.resize(1200, 800)
    pump()
    assert boxes() == before


def test_at_the_edge_of_the_screen_it_makes_room_and_goes_back() -> None:
    made = main_window()
    home = QPoint(room(made).right() - 410, room(made).top() + 30)
    made.move(home)
    for where in ("days", "settings"):
        go(made, where)
        assert room(made).contains(made.geometry()) and made.x() < home.x()
    go(made, "today")
    assert made.pos() == home


def test_at_the_foot_of_the_screen_it_makes_room_for_what_comes_and_goes_back() -> None:
    made = main_window()
    made.today.apply_day(day("one Mac", rev=2))
    home = QPoint(40, room(made).bottom() + 1 - made.height())
    made.move(home)
    made.today.apply_day(day(rev=3))
    assert room(made).contains(made.geometry()) and made.y() < home.y()
    made.today.apply_day(day("one Mac", rev=4))
    assert made.pos() == home


def test_whoever_has_moved_it_meanwhile_wants_it_there() -> None:
    made = main_window()
    made.move(room(made).right() - 410, 60)
    go(made, "days")
    made.move(120, 90)
    go(made, "today")
    assert made.pos() == QPoint(120, 90)


def test_a_size_that_somebody_has_made_is_kept_for_its_place() -> None:
    made = main_window()
    made.resize(520, made.height())
    pump()
    for size in (QSize(1000, 700), QSize(700, 520)):
        go(made, "days")
        made.resize(size)
        go(made, "today")
        assert made.width() == 520
        go(made, "settings")
        assert made.size() == size, "from one wide place to the other nothing changes"
        go(made, "today")


def test_as_large_as_the_screen_is_a_size_like_any_other() -> None:
    """A double click on the title bar makes it so. At Today that is as wide as a row may be."""

    made = main_window()
    go(made, "days")
    made.showMaximized()
    pump()
    assert made.size() == room(made).size()
    go(made, "today")
    assert made.width() == 400 and made.maximumWidth() == made.today.WIDE[1]
    go(made, "days")
    assert made.size() == room(made).size(), "here it was wanted so"


def test_on_a_screen_that_is_lower_than_all_of_it_the_page_scrolls_above_its_buttons(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = main_window()
    monkeypatch.setattr(made, "_room", lambda: QRect(0, 0, 1280, 420))
    made.today.settled.emit()
    pump()
    assert made.height() == 420 and made.today.page.verticalScrollBar().maximum() > 0
    assert place(made.today.foot, made).bottom() + 1 == 420, "whatever there is to press can be reached"


def test_it_never_has_a_screen_for_itself() -> None:
    """A column of 400 px does not fill one. macOS goes by these flags, and leaves the green
    button to make the window as large as the screen."""

    flags, wanted = main_window().windowFlags(), Qt.WindowType
    assert flags & wanted.CustomizeWindowHint and not flags & wanted.WindowFullscreenButtonHint
    for each in (
        wanted.WindowTitleHint, wanted.WindowSystemMenuHint, wanted.WindowCloseButtonHint,
        wanted.WindowMinimizeButtonHint, wanted.WindowMaximizeButtonHint,
    ):
        assert flags & each, "and it has everything else that a window has"


def test_the_title_bar_needs_room_too() -> None:
    """On a real screen the window is higher than what is in it."""

    made, bar = main_window(), 28
    made.frameGeometry = lambda: QRect(made.pos(), made.size() + QSize(0, bar))

    def fits() -> bool:
        return room(made).contains(made.frameGeometry())

    made.move(600, room(made).bottom() - 200)
    assert not fits(), "no program pushes it back by itself"
    go(made, "days")
    assert fits()
    made.resize(room(made).size())
    go(made, "settings")
    go(made, "today")
    go(made, "days")
    assert fits() and made.height() == room(made).height() - bar


# -- two screens ------------------------------------------------------------

TWO_SCREENS = """
import faulthandler
faulthandler.dump_traceback_later(30, exit=True)
import cortex.tests.conftest
from cortex.tests.support.desktop import application, pump
from cortex.tests.support.today import day, go, main_window

laptop, large = application().screens()
kept = {}

def look(what):
    pump()
    high = made.height() if made.place != "today" else "its own height"
    print(what, made.screen().name(), *made.pos().toTuple(), made.width(), high)

made = main_window(kept)
made.move(1800, 40)
made.resize(500, made.height())
look("Today, left as")
go(made, "days")
made.resize(1900, 1200)
look("Days, left as")
made.close()
made = main_window(kept)
look("Today, the next day")
go(made, "days")
look("Days, the next day")
made.move(100, 40)
go(made, "today")
go(made, "settings")
look("On the laptop")
"""


def test_on_a_second_and_larger_screen_it_keeps_its_size(tmp_path: Path) -> None:
    """Qt opens every window on the first screen, and reads which there are as it starts. Each
    window has a frame here, two pixels on every side."""

    screens = [
        {"name": name, "x": x, "y": 0, "width": wide, "height": high,
         "logicalDpi": 72, "logicalBaseDpi": 72, "dpr": 1}
        for name, x, wide, high in (("laptop", 0, 1440, 900), ("large", 1440, 2560, 1440))
    ]
    kept = tmp_path / "screens.json"
    kept.write_text(json.dumps({"screens": screens, "windowFrameMargins": True}), encoding="utf-8")
    ran = subprocess.run(
        [sys.executable, "-c", TWO_SCREENS], capture_output=True, text=True, timeout=60,
        env={**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={kept}"},
    )
    assert ran.stdout.splitlines() == [
        "Today, left as large 1800 40 500 its own height",
        "Days, left as large 1800 40 1900 1200",
        "Today, the next day large 1800 40 500 its own height",
        "Days, the next day large 1800 40 1900 1200",
        "On the laptop laptop 0 0 1436 896",
    ], ran.stderr[-2000:]


# -- where it was left ------------------------------------------------------


def test_it_opens_the_next_day_where_it_was_left() -> None:
    kept: dict[str, str] = {}
    made = main_window(kept)
    made.move(80, 60)
    made.resize(480, made.height())
    go(made, "days")
    made.resize(900, 680)
    made.close()
    again = main_window(kept)
    assert again.place == "today" and (again.pos(), again.width()) == (QPoint(80, 60), 480)
    go(again, "settings")
    assert again.size() == QSize(900, 680)


def test_only_what_somebody_has_done_is_written_down() -> None:
    """Else a better size of a later Cortex would never be seen by whoever knows this one."""

    kept: dict[str, str] = {}
    made = main_window(kept)
    for where in ("days", "settings", "today"):
        go(made, where)
    made.close()
    assert set(json.loads(kept["window"])) == {"at"}


@pytest.mark.parametrize("where", ["today", "days"])
def test_it_is_kept_whatever_place_somebody_was_at(where: Place) -> None:
    kept: dict[str, str] = {}
    made = main_window(kept)
    go(made, "days")
    go(made, where)
    until(shown(Text("the editor")).isActiveWindow)
    made.move(80, 60)
    made.close()
    assert main_window(kept).pos() == QPoint(80, 60)


@pytest.mark.parametrize("moved", [False, True])
def test_from_the_edge_it_is_kept_where_somebody_has_put_it_and_not_where_it_made_room(moved: bool) -> None:
    kept: dict[str, str] = {}
    made = main_window(kept)
    home = QPoint(room(made).right() - 410, 60)
    made.move(home)
    go(made, "days")
    assert made.pos() != home
    if moved:
        made.move(home := QPoint(120, 90))
    made.close()
    assert main_window(kept).pos() == home


def test_it_is_kept_as_soon_as_another_window_is_in_front_and_when_it_is_closed_from_there() -> None:
    """Whoever switches the Mac off does not close everything first."""

    kept: dict[str, str] = {}
    made = main_window(kept)
    made.move(90, 70)
    until(shown(Text("the editor")).isActiveWindow)
    pump()
    assert json.loads(kept["window"])["at"] == [90, 70]
    made.move(110, 80)
    made.close()
    assert json.loads(kept["window"])["at"] == [110, 80]


def test_on_a_screen_that_is_gone_it_would_never_be_found() -> None:
    kept: dict[str, str] = {}
    made = main_window(kept)
    centre = made.pos()
    made.close()
    kept["window"] = json.dumps({**json.loads(kept["window"]), "at": [5000, 3000]})
    assert main_window(kept).pos() == centre


def test_half_beside_the_screen_it_comes_in_again() -> None:
    kept: dict[str, str] = {}
    made = main_window(kept)
    made.close()
    kept["window"] = json.dumps({**json.loads(kept["window"]), "at": [-150, 500]})
    again = main_window(kept)
    assert room(again).contains(again.geometry())


@pytest.mark.parametrize("nonsense", [
    "", "null", "[]", "{", '{"at": 3}', '{"at": [1], "narrow": [400, 700], "wide": [860, 700]}',
    '{"at": ["a", "b"], "narrow": [400, 700], "wide": [860, 700]}',
    '{"at": [100, 100], "narrow": [0, 0], "wide": [-5, 1e9]}',
    '{"at": [100, 100], "narrow": [90000, 90000], "wide": [90000, 90000]}',
    '{"at": [99999999999999, 0], "narrow": [400, 700], "wide": [860, 700]}',
    '{"at": [100, 100], "narrow": [400, 700], "wide": [860, 1e400]}',
    '{"at": [NaN, 0], "narrow": [400, 700], "wide": [860, 700]}',
    '{"at": [-2147483600, 2147483600], "narrow": [400, 700], "wide": [860, 700]}',
    "[" * 100_000,
])
def test_what_makes_no_sense_does_not_keep_it_from_opening(nonsense: str) -> None:
    """Nothing at all, somebody else's words, and a size from a screen that was much larger."""

    made = main_window({"window": nonsense})
    for where in ("days", "today"):
        made.show_place(where)
        pump()
        assert made.isVisible() and room(made).contains(made.geometry())
    assert made.width() == 400
