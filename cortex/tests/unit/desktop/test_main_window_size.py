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
from cortex.tests.support.today import go, main_window


def room(made: MainWindow) -> QRect:
    return made.screen().availableGeometry()


# -- how large it is --------------------------------------------------------


def test_today_is_narrow_and_the_window_grows_to_the_right_for_the_others() -> None:
    made = main_window()
    at, high = made.pos(), made.height()
    assert (made.width(), made.minimumWidth(), made.maximumWidth()) == (400, 400, 400)
    for where in ("days", "settings"):
        go(made, where)
        assert made.size() == QSize(860, high) and made.pos() == at
    assert made.maximumWidth() > 10_000, "here anybody may make it wider"
    go(made, "today")
    assert made.size() == QSize(400, high) and made.pos() == at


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


def test_whoever_has_moved_it_meanwhile_wants_it_there() -> None:
    made = main_window()
    made.move(room(made).right() - 410, 60)
    go(made, "days")
    made.move(120, 90)
    go(made, "today")
    assert made.pos() == QPoint(120, 90)


def test_a_size_that_somebody_has_chosen_is_kept_for_each_width() -> None:
    made = main_window()
    made.resize(400, 560)
    go(made, "days")
    assert made.height() == 640, "not lower than this place would like to be"
    made.resize(1000, 700)
    go(made, "today")
    assert made.size() == QSize(400, 560)
    go(made, "settings")
    assert made.size() == QSize(1000, 700), "from one wide place to the other nothing changes"


def test_what_somebody_has_made_smaller_stays_smaller() -> None:
    made = main_window()
    go(made, "days")
    for size in (QSize(1000, 760), QSize(700, 520)):
        made.resize(size)
        go(made, "today")
        go(made, "days")
        assert made.size() == size


def test_as_large_as_the_screen_is_a_size_like_any_other() -> None:
    """A double click on the title bar makes it so. It belongs to the place it was done at, and
    keeps no other place from having the width it needs."""

    made = main_window()
    made.showMaximized()
    pump()
    for where, wide, least in (("days", 860, 640), ("today", 400, 400), ("settings", 860, 640)):
        go(made, where)
        assert (made.width(), made.minimumWidth()) == (wide, least)
        assert (made.maximumWidth() == 400) is (where == "today")
    made.resize(1000, 700)
    go(made, "today")
    made = main_window()
    go(made, "days")
    made.showMaximized()
    pump()
    assert made.size() == room(made).size()
    go(made, "today")
    assert (made.size(), made.maximumWidth()) == (QSize(400, 700), 400)
    go(made, "days")
    assert made.size() == room(made).size(), "here it was wanted so"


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

    made.move(600, room(made).bottom() - 700)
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
from cortex.tests.support.today import go, main_window

laptop, large = application().screens()
kept = {}

def look(what):
    pump()
    print(what, made.screen().name(), *made.pos().toTuple(), *made.size().toTuple())

made = main_window(kept)
made.move(1800, 40)
made.resize(400, 1300)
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
        "Today, left as large 1800 40 400 1300",
        "Days, left as large 1800 40 1900 1200",
        "Today, the next day large 1800 40 400 1300",
        "Days, the next day large 1800 40 1900 1200",
        "On the laptop laptop 0 0 1436 896",
    ], ran.stderr[-2000:]


# -- where it was left ------------------------------------------------------


def test_it_opens_the_next_day_where_it_was_left() -> None:
    kept: dict[str, str] = {}
    made = main_window(kept)
    made.move(80, 60)
    made.resize(400, 600)
    go(made, "days")
    made.resize(900, 680)
    made.close()
    again = main_window(kept)
    assert again.place == "today" and (again.pos(), again.size()) == (QPoint(80, 60), QSize(400, 600))
    go(again, "settings")
    assert again.size() == QSize(900, 680)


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
        assert made.width() >= getattr(made, where).LEAST[0] and made.height() >= 480
    assert made.width() == 400
