"""The list of days: it stays quick however long it is, and every row can be read and heard."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QAccessible, QImage
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.days import drawing
from cortex.apps.desktop_shell.views.days.drawing import Columns
from cortex.apps.desktop_shell.views.days.line import Row, quiet_hours, ruler
from cortex.apps.desktop_shell.views.days.model import Days
from cortex.apps.desktop_shell.views.days.rows import DayList, DayRow
from cortex.services.presentation.facts import MacLane
from cortex.services.presentation.words import HOUR_MS, Calendar
from cortex.tests.support.desktop import counted, picture, pixels, place, plain, pump, shown
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.days_daemon import (
    BERLIN,
    CALENDAR,
    FIRST,
    KEPT,
    Daemon,
    back,
    moment,
)
from cortex.tests.unit.desktop.days_life import TODAY, YESTERDAY, Life


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The dates of the rows that were drawn, one after the other."""

    dates: list[str] = []
    draw = drawing.draw_row

    def note(painter, view, row: Row, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        dates.append(row.day.date)
        draw(painter, view, row, *args, **kwargs)

    monkeypatch.setattr(drawing, "draw_row", note)
    return dates


def rows_of(daemon: Daemon, limit: int = 400) -> tuple[Row, ...]:
    days = Days()
    days.ask("")
    days.take(daemon.answer(limit=limit), CALENDAR)
    return days.rows


def all_of(many: int) -> Life:
    """Somebody has been to the end of the list."""

    life = Life(Daemon.with_days(many)).opened().to_the_end()
    assert len(life.dates) == many
    return life


# -- quick, however long ----------------------------------------------------


def test_only_the_rows_that_can_be_seen_are_there(drawn: list[str]) -> None:
    life = all_of(400)
    rows, page = life.page.list.days, life.page.list.page
    bar, height = page.verticalScrollBar(), rows.sizeHint().height() // 400
    many = page.viewport().height() // height + 2
    for at in (200, 203, 60, 390, 0):
        bar.setValue(at * height)
        pump()
        drawn.clear()
        picture(page)
        assert drawn and set(drawn) <= set(life.dates[max(0, at - many) : at + many])
        assert set(rows.shown) == {*set(drawn), life.dates[0]}, "and the one where the keyboard is"
        assert len(rows.findChildren(DayRow)) <= many + 1, "however far somebody has been"


def test_wherever_somebody_scrolls_no_day_is_missing_and_each_is_at_its_place() -> None:
    life = all_of(60)
    rows, page = life.page.list.days, life.page.list.page
    bar, view = page.verticalScrollBar(), page.viewport()
    high = rows.sizeHint().height() // 60
    for value in (*range(0, 300, 37), bar.maximum() // 2, bar.maximum(), bar.maximum() - 500, 5, 0):
        bar.setValue(value)
        for y in range(0, min(view.height(), rows.height() - value), 20):
            inside = rows.mapFrom(view, QPoint(400, y))
            under = rows.childAt(inside)
            assert isinstance(under, DayRow) and under.date == life.dates[inside.y() // high], (value, y)


def test_the_same_days_again_draw_nothing() -> None:
    life = Life(Daemon.with_days(30)).opened()
    life.tell_day()
    with counted() as count:
        life.page.apply_days(life.daemon.answer())
        life.page.apply_day(life.daemon.day(rev=1))
        pump()
    assert count.paints == count.layouts == 0, count.who


def test_that_time_goes_by_draws_nothing_in_the_list() -> None:
    """The marker is on the large line only."""

    life = Life(Daemon.with_days(30)).opened()
    with counted() as count:
        life.now += 60_000
        life.page.apply_day(life.daemon.day(rev=1))
        pump()
    assert count.paints == count.layouts == 0, count.who


def test_when_today_goes_on_the_days_out_of_sight_are_left_alone(drawn: list[str]) -> None:
    """Also when it needs later hours, and all days move under them."""

    life = Life(Daemon.with_days(60)).opened()
    seen = life.page.list.page.viewport().height() // life.row(TODAY).height() + 1
    drawn.clear()
    life.daemon.days[FIRST], life.now = 23, moment(FIRST, 23)
    life.tell_day(rev=2)
    assert {TODAY, YESTERDAY} < set(drawn) <= set(life.dates[:seen])


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ((0, 1, 2), (1, 2)), ((0, 1, 2), (0, 2)), ((0, 1, 2), (0, 1)), ((0, 1, 2), ()), ((), (0, 1, 2)),
        ((1, 2), (0, 1, 2)), ((0, 2), (0, 1, 2)), ((0, 5), (1, 2, 3, 4)), ((2, 3), (0, 1, 4, 5)),
        ((0, 3, 6), (1, 3, 5, 7)), ((0, 1, 2), (0, 1, 2)),
    ],
)
def test_the_list_becomes_what_it_is_told_and_whoever_is_at_a_day_stays_there(
    before: Sequence[int], after: Sequence[int]
) -> None:
    every = {row.day.date: row for row in rows_of(Daemon.with_days(9))}
    window, page = AppWindow("Test", (860, 640), (1, 1)), Page()
    view = DayList(page)
    page.column.put(view)
    Column(window).put(page, takes_the_rest=True)
    window.show()
    here = back(2)[0]
    for some in (before, after):
        rows = [every[date] for date in back(*some)]
        view.show_rows(rows, ruler(rows, CALENDAR))
        view.go_to(here)
    pump()
    assert [row.day.date for row in view.rows] == back(*after) == list(view.shown)
    if 2 in after:
        assert view.here == here
    elif 2 in before and after:
        earlier = [ago for ago in after if ago > 2] or after[-1:]
        assert view.here == back(earlier[0])[0], "the one before it"
    assert view.isVisible() == bool(after)
    boxes = [view.shown[date].geometry() for date in back(*after)]
    assert all(above.bottom() + 1 == below.top() for above, below in zip(boxes, boxes[1:], strict=False))


def test_all_days_are_drawn_anew_when_others_begin_to_look_on(drawn: list[str]) -> None:
    life = Life(Daemon.with_days(30, eventful=True)).opened()
    drawn.clear()
    life.others_look_on(rev=1)
    assert len(set(drawn)) >= 8 and set(drawn) == set(life.dates[: len(set(drawn))])


def test_when_a_mac_is_linked_all_days_make_room_for_it() -> None:
    life = Life(Daemon.with_days(6)).opened()
    view = life.page.list.days
    before = view.height()
    names = ("MacBook Pro", "Mac Studio", "Mac mini", "iMac", "Mac Pro")
    life.daemon.macs = tuple(MacLane(name if at else "here", name, here=at == 0) for at, name in enumerate(names))
    life.page.apply_days(life.daemon.answer())
    pump()
    boxes = [life.row(date).geometry() for date in life.dates]
    assert boxes[0].height() > 61 and boxes[-1].bottom() + 1 == view.height() > before
    assert len({box.height() for box in boxes}) == 1


def test_a_window_that_grows_asks_for_the_days_it_now_has_room_for() -> None:
    life = Life(Daemon.with_days(90), size=(860, 420)).opened()
    there = len(life.dates)
    life.window.resize(860, 1500)
    pump()
    assert life.questions == [life.dates[-1]]
    life.answer()
    assert len(life.dates) > there


def test_there_is_an_edge_where_the_days_go_on_behind_the_foot() -> None:
    life = Life(Daemon.with_days(14)).opened()
    edge, bar = life.page.list.edge, life.page.list.page.verticalScrollBar()

    def there() -> bool:
        return picture(edge).pixelColor(edge.width() // 2, 0) == DAY.rule

    assert bar.maximum() > 0 and there()
    before = life.page.list.foot.geometry()
    bar.setValue(bar.maximum())
    assert not there() and life.page.list.foot.geometry() == before, "this was the last one"
    bar.setValue(bar.maximum() - 1)
    assert there()


# -- what a row says --------------------------------------------------------


def test_the_rows_are_heard_in_the_order_in_which_they_are_read() -> None:
    """Also after somebody has scrolled down and up, and buttons are at other places than before."""

    life = all_of(40)
    bar = life.page.list.page.verticalScrollBar()
    heard = QAccessible.queryAccessibleInterface(life.page.list.days)
    for value in (bar.maximum(), 700, 640, 300, 0):
        bar.setValue(value)
        pump()
        rows = [heard.child(at) for at in range(heard.childCount())]
        named = [
            one.text(QAccessible.Text.Name).split(". ")[0].split(", ")[1] for one in rows
            if not one.state().invisible
        ]
        wanted = [life.page.list.days.shown[date] for date in sorted(life.page.list.days.shown, reverse=True)]
        assert named == [CALENDAR.short_date(FIRST - timedelta(days=life.dates.index(row.date))) for row in wanted]


def test_which_line_is_which_mac_is_told_beside_the_pointer() -> None:
    life = Life(Daemon.with_days(3)).opened()
    assert life.row(YESTERDAY).toolTip() == "", "there is only one"
    life.daemon.macs = (*life.daemon.macs, MacLane("studio", "Tom & Ann's <b>Mac</b>"))
    life.page.apply_days(life.daemon.answer())
    assert plain(life.row(YESTERDAY).toolTip()) == "From the top: MacBook Pro, Tom & Ann's <b>Mac</b>."


# -- the hours at the head --------------------------------------------------


def head_of(life: Life) -> list[str]:
    """The names of the hours at the head. Those in ink come first."""

    return [one.words for one in read(life.page.list.head)]


def test_the_hours_that_are_kept_quiet_stand_in_ink_above_the_days() -> None:
    life = Life(Daemon.with_days(5))
    life.daemon.finding, life.daemon.quiet = KEPT, (9, 11)
    life.opened()
    head, finding = life.page.list.head, life.page.list.finding
    columns = Columns.at(head.width())

    def inked() -> list[int]:
        return sorted({at.x() - columns.line for at in pixels(picture(head), DAY.ink)})

    hour = columns.wide / 10
    there = inked()
    assert min(there) > hour - 8 and max(there) < 3 * hour + 10, "from nine to eleven, of eight to six"
    assert head_of(life) == ["9", "10", "11", "8", "12", "14", "16", "18"]
    finding.close_it.click()
    assert not finding.isVisible() and inked() == there, "Cortex goes on saying nothing then"
    life.daemon.finding = None
    life.answer()
    assert inked() == there
    life.others_look_on(rev=1)
    assert inked() == [] and head_of(life) == ["8", "10", "12", "14", "16", "18"], "it is about the person"
    life.others_look_on(rev=2, watched=False)
    life.answer()
    assert inked() == there
    life.daemon.quiet = None
    life.page.apply_days(life.daemon.answer())
    assert inked() == []


@pytest.mark.parametrize("quiet", [None, (9, 11), (13, 15)])
@pytest.mark.parametrize("hours24", [True, False], ids=["by twenty-four", "by twelve"])
@pytest.mark.parametrize(("begins", "until"), [(9, 17), (6, 20), (6, 23), (4, 28)])
def test_the_names_of_the_hours_have_room_at_every_width(
    begins: int, until: int, hours24: bool, quiet: tuple[int, int] | None
) -> None:
    calendar = Calendar(BERLIN, hours24=hours24)
    (row, *_) = rows_of(Daemon.with_days(1))
    stroke = row.line.strokes[0].model_copy(update={"start": begins * HOUR_MS, "end": until * HOUR_MS})
    even = {"start": min(8, begins) * HOUR_MS, "end": (max(18, until) + 1) // 2 * 2 * HOUR_MS, "strokes": (stroke,)}
    wide = Row(row.day, row.line.model_copy(update=even), bare=False)
    head = Life(Daemon()).page.list.head
    window = shown(head)
    table = ruler([wide], calendar)
    head.show_hours(table, quiet_hours(quiet, calendar))
    for width in range(480, 1000, 26):
        window.resize(width, 200)
        pump(2)
        words = sorted(read(head), key=lambda one: place(one.part, head).x() + one.box.x())
        boxes = [one.box.translated(place(one.part, head).topLeft()) for one in words]
        assert all(one.whole for one in words) and len(boxes) >= 3
        apart = [right.left() - left.right() for left, right in zip(boxes, boxes[1:], strict=False)]
        assert min(apart) >= 4, (width, [one.words for one in words])


def test_in_a_narrow_window_only_every_fourth_hour_has_its_name() -> None:
    """The lines under them are as many as before."""

    life = Life(Daemon.with_days(3), size=(480, 420))
    life.page._calendar = lambda: Calendar(BERLIN, hours24=False)
    life.daemon.days[FIRST - timedelta(days=1)] = 20
    life.opened()
    assert head_of(life) == ["8 am", "12 pm", "4 pm", "8 pm"]
    life.window.resize(860, 420)
    assert head_of(life) == ["8 am", "10 am", "12 pm", "2 pm", "4 pm", "6 pm", "8 pm"]


# -- how it is drawn --------------------------------------------------------


def test_the_highlighter_is_on_today_and_on_nothing_else() -> None:
    life = Life(Daemon.with_days(3)).opened()
    view = life.page.list
    marked, first = pixels(picture(view), DAY.mark), place(life.row(TODAY), view)
    assert marked and all(first.contains(at) and at.x() < Columns.at(view.width()).line for at in marked)
    life.now = moment(FIRST + timedelta(days=1), 9)
    life.tell_day(rev=2)
    assert not pixels(picture(view), DAY.mark), "nothing was done yet on the new day"


def test_every_row_has_its_own_name_date_and_total() -> None:
    life = Life(Daemon.with_days(3)).opened()
    life.daemon.days[FIRST - timedelta(days=1)] = 13
    life.page.apply_days(life.daemon.answer())
    assert [[one.words for one in read(life.row(date))] for date in life.dates] == [
        ["Today", "22 Dec", "8 h 00"], ["Monday", "21 Dec", "4 h 00"], ["Sunday", "20 Dec", "8 h 00"],
    ]


def ink(image: QImage, inside: QRect) -> list[tuple[int, int]]:
    """Where a line of work runs."""

    return [(at.x(), at.y()) for at in pixels(image, DAY.ink) if inside.contains(at)]


def lines_in(life: Life, date: str) -> QRect:
    """The place for the lines in this row, as part of the window."""

    columns, box = Columns.at(life.page.width()), place(life.row(date), life.window)
    return QRect(columns.line, box.top() + 4, columns.wide, box.height() - 8)


def test_a_line_runs_under_the_hours_it_is_about() -> None:
    """Also when today goes on, and is told on a scale of its own by then."""

    life = Life(Daemon.with_days(4)).opened()
    life.daemon.days[FIRST] = 23
    life.now = moment(FIRST, 23)
    life.tell_day()
    assert len({row.line.end for row in life.page.list.days.rows}) == 2 and not life.questions
    head, table = life.page.list.head, ruler(life.page.list.days.rows, CALENDAR)
    columns = Columns.at(life.page.width())
    names = read(head)
    assert [one.words for one in names] == ["8", "12", "16", "20", "0"]

    def across(hour: int) -> float:
        return columns.line + columns.wide * (hour * HOUR_MS - table.start) / (table.end - table.start)

    for one, hour in zip(names[1:-1], (12, 16, 20), strict=True):
        assert abs(one.part.mapTo(head, one.box.center()).x() - across(hour)) < 4
    image = picture(life.window)
    for date, until in zip(life.dates, (23, 17, 17, 17), strict=True):
        line = ink(image, lines_in(life, date))
        for found, hour in ((min(line)[0], 9), (max(line)[0], until)):
            assert abs(found - across(hour)) < 3, (date, hour, found)


@pytest.mark.parametrize("macs", [1, 2, 3, 8])
def test_every_mac_has_a_line_of_its_own_and_none_runs_into_another(macs: int) -> None:
    """Counted in the picture. The last Mac is the one on which somebody worked."""

    names = [MacLane(str(at), f"Mac {at}") for at in range(1, macs)]
    daemon = Daemon.with_days(3)
    daemon.macs = (*names, *daemon.macs)
    life = Life(daemon).opened()
    image = picture(life.window)
    for date in life.dates:
        box = lines_in(life, date)
        free = box.left() + box.width() - 6
        ruled = [y for y in range(box.top(), box.bottom()) if image.pixelColor(free, y) == DAY.rule]
        assert len(ruled) == macs
        assert all(below - above >= 6 for above, below in zip(ruled, ruled[1:], strict=False)), ruled
        work = [y for _, y in ink(image, box)]
        assert work and abs((min(work) + max(work)) / 2 - ruled[-1]) <= 1.5
        assert box.top() < ruled[0] and ruled[-1] < box.bottom()


# -- the mouse over it ------------------------------------------------------


def marked(life: Life) -> list[str]:
    """The days whose names are underlined."""

    pump()
    image, found = picture(life.window), []
    for date, row in life.page.list.days.shown.items():
        box = place(row, life.window)
        under = QRect(box.left(), box.top() + 26, 60, 6)
        if life.page.list.page.isVisible() and len(ink(image, under & image.rect())) > 25:
            found.append(date)
    return found


def test_the_row_under_the_mouse_shows_that_it_can_be_opened() -> None:
    life = Life(Daemon.with_days(5)).opened()
    for date in (life.dates[1], life.dates[3]):
        QTest.mouseMove(life.row(date))
        assert marked(life) == [date]
        assert life.row(date).cursor().shape() == Qt.CursorShape.PointingHandCursor
    QTest.mouseMove(life.other)
    assert marked(life) == []


def test_when_the_page_is_scrolled_the_row_that_comes_under_the_mouse_shows_it() -> None:
    life = Life(Daemon.with_days(14)).opened()
    bar, high = life.page.list.page.verticalScrollBar(), life.row(TODAY).height()
    bar.setValue(4 * high)
    pump()
    QTest.mouseMove(life.row(life.dates[8]))
    assert marked(life) == [life.dates[8]]
    bar.setValue(bar.value() - 2 * high)
    assert marked(life) == [life.dates[6]]
    QTest.mouseMove(life.row(life.dates[5]))
    assert marked(life) == [life.dates[5]], "and no other, though Qt has not heard of the sixth"
    bar.setValue(bar.value() + high)
    QTest.mouseMove(life.other)
    assert marked(life) == []


def half_seen(life: Life) -> str:
    """The day of which only the upper half is above the lower edge of the page, if there is one."""

    page = life.page.list.page
    high = page.viewport().height()
    middles = {date: place(row, page).center().y() for date, row in life.page.list.days.shown.items()}
    return next((date for date, middle in middles.items() if middle == high), "")


def test_a_row_that_is_half_out_of_sight_does_not_move_away_under_a_press() -> None:
    life = Life(Daemon.with_days(30)).opened()
    bar = life.page.list.page.verticalScrollBar()
    while not (date := half_seen(life)):
        bar.setValue(bar.value() + 1)
    before = bar.value()
    QTest.mousePress(life.row(date), Qt.MouseButton.LeftButton, pos=QPoint(200, 3))
    pump()
    assert bar.value() == before
    QTest.mouseRelease(life.row(date), Qt.MouseButton.LeftButton, pos=QPoint(200, 3))
    pump()
    assert life.is_open and life.reports == [date]


def test_a_press_that_ends_elsewhere_opens_nothing() -> None:
    life = Life(Daemon.with_days(5)).opened()
    first, other = life.row(life.dates[1]), life.row(life.dates[3])
    QTest.mousePress(first, Qt.MouseButton.LeftButton)
    QTest.mouseMove(other)
    QTest.mouseRelease(first, Qt.MouseButton.LeftButton, pos=first.mapFrom(life.window, place(other, life.window).center()))
    pump()
    assert not life.is_open and life.reports == []


def test_a_button_that_is_used_again_says_nothing_of_the_day_it_had() -> None:
    life = all_of(40)
    bar, rows = life.page.list.page.verticalScrollBar(), life.page.list.days
    bar.setValue(bar.maximum())
    pump()
    for date, row in rows.shown.items():
        assert row.date == date and CALENDAR.short_date(FIRST - timedelta(days=life.dates.index(date))) in row.accessibleName()
    life.window.resize(860, 300)
    pump()
    spare = [row for row in rows.findChildren(DayRow) if row not in rows.shown.values()]
    assert spare and not any(row.isVisible() or row.date or row.accessibleName() or row.toolTip() for row in spare)
