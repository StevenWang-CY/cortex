"""The place "Days" by keyboard, by mouse and by ear: a day, a finding, a file."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QStandardPaths, Qt
from PySide6.QtGui import QAccessible, QKeyEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QStyleFactory, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.metrics import GUTTER
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.views.days import foot, page
from cortex.apps.desktop_shell.views.days.model import LATEST
from cortex.apps.desktop_shell.views.keyboard import is_by_key
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import Finding, FindingAct
from cortex.tests.support.desktop import passes, pump, role, spoken, until
from cortex.tests.unit.desktop.days_daemon import FOUND, KEPT, Daemon
from cortex.tests.unit.desktop.days_life import TODAY, YESTERDAY, Life, report


@pytest.fixture(params=["Fusion", "macOS"], autouse=True)
def look(request: pytest.FixtureRequest) -> Iterator[None]:
    """Qt asks the look what a key does. The app has that of the Mac, all other tests have not."""

    if request.param not in QStyleFactory.keys():
        pytest.skip("only a Mac has this look")
    QApplication.setStyle(request.param)
    yield
    QApplication.setStyle("Fusion")


@pytest.fixture
def life() -> Life:
    return Life(Daemon.with_days(5))


@pytest.fixture
def found() -> Life:
    """Somebody comes to the days, and Cortex has found something."""

    life = Life(Daemon.with_days(5))
    life.daemon.finding = FOUND
    return life.opened()


def go_to(part: QWidget) -> None:
    part.setFocus(Qt.FocusReason.TabFocusReason)


# -- without a mouse --------------------------------------------------------


def test_tab_arrows_and_return_lead_into_a_day_and_escape_back_to_it(life: Life) -> None:
    life.opened()
    dates, back_button = life.dates, life.page.day.back
    for _ in range(2):
        life.press(Qt.Key.Key_Tab)
    assert life.at == dates[0] and is_by_key(life.keyboard)
    for key, row in ((Qt.Key.Key_Down, 1), (Qt.Key.Key_Down, 2), (Qt.Key.Key_End, 4), (Qt.Key.Key_Up, 3), (Qt.Key.Key_Home, 0)):
        life.press(key)
        assert life.at == dates[row] and life.ringed == [dates[row]]
    life.press(Qt.Key.Key_Down)
    life.press(Qt.Key.Key_Return)
    assert life.is_open and life.reports == [YESTERDAY]
    assert life.keyboard is back_button and is_by_key(back_button)
    life.press(Qt.Key.Key_Escape)
    assert not life.is_open and life.ringed == [YESTERDAY]
    life.press(Qt.Key.Key_Space)
    assert life.is_open and life.reports == [YESTERDAY, YESTERDAY]
    life.press(Qt.Key.Key_Return)
    assert not life.is_open, "the way back is where the keyboard is"
    assert life.window.isVisible()
    life.press(Qt.Key.Key_Escape)
    assert not life.window.isVisible(), "with no day open, Escape is for the window"


def test_tab_stops_once_at_the_list_wherever_somebody_is_in_it() -> None:
    life = Life(Daemon.with_days(40)).opened()
    life.press(Qt.Key.Key_Tab)
    life.press(Qt.Key.Key_Tab)
    life.press(Qt.Key.Key_Down)
    life.press(Qt.Key.Key_Tab)
    assert life.keyboard is life.page.list.foot.export.button
    life.press(Qt.Key.Key_Backtab)
    assert life.at == YESTERDAY


def test_the_key_for_the_way_back_works_as_in_every_browser(life: Life) -> None:
    life.opened().click(YESTERDAY)
    QTest.keySequence(life.window, QKeySequence(QKeySequence.StandardKey.Back))
    pump()
    assert not life.is_open and life.window.isVisible()


def test_whoever_presses_a_row_has_put_the_keyboard_away(life: Life) -> None:
    """Also if the list had it before. Coming back, no row has a ring until the next key."""

    go_to(life.opened().page.list.days)
    life.press(Qt.Key.Key_Down)
    assert life.ringed == [YESTERDAY]
    life.click(YESTERDAY)
    assert life.is_open and ring_of(life.page.day.back).around is None
    life.press(Qt.Key.Key_Escape)
    assert life.at == YESTERDAY and life.ringed == []
    life.press(Qt.Key.Key_Up)
    assert life.ringed == [TODAY]


def test_after_the_last_day_the_keys_scroll_to_what_is_said_below() -> None:
    life = Life(Daemon.with_days(40)).opened()
    go_to(life.page.list.days)
    life.press(Qt.Key.Key_End)
    life.never_answers()
    pump()
    bar = life.page.list.page.verticalScrollBar()
    assert bar.value() < bar.maximum()
    for _ in range(5):
        life.press(Qt.Key.Key_Down)
    assert bar.value() == bar.maximum()
    life.press(Qt.Key.Key_Tab)
    assert life.keyboard is life.page.list.why.button


def test_a_day_that_was_opened_from_elsewhere_is_where_the_keys_go_on() -> None:
    """Also if somebody would have to scroll to it."""

    life = Life(Daemon.with_days(40)).opened()
    far = life.dates[20]
    go_to(life.page.list.days)
    life.page.open_day(far)
    life.page.close_day()
    assert life.ringed == [far]
    life.page.open_day("2020-01-01")
    assert not life.is_open


def test_a_key_that_is_held_down_opens_one_day_and_leaves_it_open(life: Life) -> None:
    go_to(life.opened().page.list.days)
    for repeated in (True, False, True, True):
        held = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "", repeated)
        QApplication.sendEvent(life.keyboard or life.window, held)
        assert life.is_open != (life.reports == [])
    assert life.is_open and life.reports == [TODAY]


def test_a_day_that_opens_is_announced(life: Life, monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []
    monkeypatch.setattr(page, "say", lambda _part, words: said.append(words))
    life.opened()
    assert said == []
    life.click(YESTERDAY)
    assert said == ["Monday, 21 Dec"]


def test_whoever_walks_down_the_list_sees_where_they_are() -> None:
    life = Life(Daemon.with_days(60)).opened()
    view = life.page.list.page.viewport()
    go_to(life.page.list.days)
    for key in (*[Qt.Key.Key_Down] * 12, Qt.Key.Key_PageDown, Qt.Key.Key_PageDown, Qt.Key.Key_End, Qt.Key.Key_PageUp, Qt.Key.Key_Home):
        life.press(key)
        life.answer()
        row = life.row(life.at)
        top = row.mapTo(view, QPoint(0, 0)).y()
        assert top >= 0 and top + row.height() <= view.height(), key
        assert life.ringed == [life.at]
    before = life.dates.index(life.at)
    life.press(Qt.Key.Key_PageDown)
    assert 5 <= life.dates.index(life.at) - before <= 8, "as many as can be seen, less one or two"


def test_a_mouse_leaves_no_ring_and_space_scrolls_the_day(life: Life) -> None:
    life = Life(life.daemon, size=(480, 420)).opened()
    life.click(YESTERDAY)
    day = life.page.day
    assert life.is_open and ring_of(day.back).around is None
    life.page.apply_day_report(YESTERDAY, tuple(report(f"goal {hour}", hour, YESTERDAY) for hour in range(6, 14)))
    pump()
    life.press(Qt.Key.Key_Space)
    assert life.is_open and day.verticalScrollBar().value() > 0, "not back, but on"
    QTest.mouseClick(day.back, Qt.MouseButton.LeftButton)
    pump()
    assert not life.is_open and life.ringed == []
    life.press(Qt.Key.Key_Down)
    assert life.ringed == [life.dates[2]], "from the day they were at"


def test_whoever_asks_for_all_days_where_they_are_keeps_the_keyboard_where_it_is(found: Life) -> None:
    button = found.page.list.finding.close_it
    go_to(button)
    found.page.close_day()
    assert found.keyboard is button


def test_a_document_never_takes_the_keyboard(life: Life) -> None:
    """Also when the day somebody had opened is gone."""

    life.opened().click(YESTERDAY)
    go_to(life.other)
    life.back_after(erased=Daemon())
    assert not life.is_open and life.keyboard is life.other


def test_when_the_day_at_which_somebody_was_is_erased_they_are_at_the_one_before_it() -> None:
    life = Life(Daemon.with_days(5)).opened()
    go_to(life.page.list.days)
    life.press(Qt.Key.Key_Down)
    before = life.dates
    life.daemon.days = {day: hour for day, hour in life.daemon.days.items() if day.isoformat() != before[1]}
    life.page.apply_days(life.daemon.answer())
    assert life.at == before[2] and life.ringed == [before[2]]
    life.daemon = Daemon()
    life.tell_day(rev=2)
    life.answer()
    assert life.dates == [] and life.keyboard is life.window


def test_escape_leaves_the_day_wherever_the_keyboard_is(life: Life) -> None:
    life.opened().click(YESTERDAY)
    go_to(life.other)
    life.press(Qt.Key.Key_Escape)
    assert not life.is_open and life.window.isVisible() and life.keyboard is life.other


def test_the_wheel_over_the_list_scrolls_the_page() -> None:
    life = Life(Daemon.with_days(60)).opened()
    over = life.row(YESTERDAY).mapTo(life.window, QPoint(300, 10))
    QTest.wheelEvent(life.window.windowHandle(), QPointF(over), QPoint(0, -240))
    pump()
    assert life.page.list.page.verticalScrollBar().value() > 0


def test_a_screen_reader_hears_every_day_as_a_button_and_can_press_it(life: Life) -> None:
    life.opened()
    rows = QAccessible.queryAccessibleInterface(life.page.list.days)
    heard = [rows.child(at) for at in range(rows.childCount())]
    assert spoken(life.page.list.days) == "Days"
    assert [one.text(QAccessible.Text.Name) for one in heard] == [
        f"{name}, {date} Dec. 8 h 00 of work: 9:00 to 17:00."
        for name, date in (("Today", 22), ("Monday", 21), ("Sunday", 20), ("Saturday", 19), ("Friday", 18))
    ]
    assert {one.role() for one in heard} == {QAccessible.Role.Button}
    assert {one.text(QAccessible.Text.Description) for one in heard} == {"Arrows go to other days."}
    heard[1].actionInterface().doAction("Press")
    until(lambda: life.is_open)
    assert life.reports == [YESTERDAY]


def test_what_a_day_was_made_of_is_read_out_chapter_by_chapter(life: Life) -> None:
    life.opened().click(YESTERDAY)
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    (part,) = life.page.day.chapters.parts
    assert role(part) == QAccessible.Role.StaticText and spoken(part) == "9:00 to 17:00. Write."
    assert spoken(life.page.day.chapters) == "What the day was made of"


# -- Return twice -----------------------------------------------------------


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever has just come under the keyboard hears no Return for a while."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)


def after_that() -> None:
    """They have had the time to read what is there now."""

    passes(Ask.JUST_NOW + 0.05)


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Space])
def test_pressed_twice_a_day_is_open_and_not_closed_again(life: Life, quick: None, key: Qt.Key) -> None:
    go_to(life.opened().page.list.days)
    life.press(key, times=2)
    assert life.is_open
    after_that()
    life.press(key, times=2)
    assert not life.is_open and life.reports == [TODAY]
    after_that()
    life.press(key)
    assert life.is_open


def test_pressed_twice_a_finding_is_kept_and_not_let_go_again(found: Life, quick: None) -> None:
    life = found
    button = life.page.list.finding.act
    go_to(button)
    after_that()
    life.press(Qt.Key.Key_Return)
    life.daemon.hear(life.pressed[-1])
    life.page.apply_days(life.daemon.answer(life.questions.pop()))
    life.press(Qt.Key.Key_Return)
    assert button.words == "Undo" and life.keyboard is button
    assert life.pressed == [FindingAct(id=FOUND.id, act="keep")]
    after_that()
    life.press(Qt.Key.Key_Return)
    assert life.pressed[-1] == FindingAct(id=KEPT.id, act="let_go")


def test_pressed_twice_a_finding_goes_and_no_day_opens(found: Life, quick: None) -> None:
    life = found
    go_to(life.page.list.finding.close_it)
    life.press(Qt.Key.Key_Return, times=2)
    assert life.pressed == [FindingAct(id=FOUND.id, act="close")] and not life.is_open
    assert life.ringed == [TODAY], "they go on at the days"


def test_pressed_twice_a_day_is_asked_for_once_more_and_stays_open(life: Life, quick: None) -> None:
    life.opened().click(YESTERDAY)
    life.page.apply_day_report(YESTERDAY, None, "OSError")
    button = life.page.day.why.button
    go_to(button)
    life.press(Qt.Key.Key_Return, times=2)
    assert life.is_open and life.reports == [YESTERDAY, YESTERDAY]
    assert life.keyboard is button and is_by_key(button), "it keeps its place while somebody waits"
    life.page.apply_day_report(YESTERDAY, (report("write", day=YESTERDAY),))
    assert life.keyboard is life.page.day
    life.press(Qt.Key.Key_Return)
    assert life.is_open and "write" in life.words


def test_whoever_has_tried_again_in_the_list_goes_on_at_the_days(life: Life) -> None:
    life.window.show()
    life.window.activateWindow()
    pump()
    life.never_answers()
    go_to(life.page.list.why.button)
    life.press(Qt.Key.Key_Return)
    assert life.keyboard is life.page.list.why.button
    life.answer()
    assert life.ringed == [TODAY]


# -- what the weeks have in common ------------------------------------------


def test_a_finding_is_pressed_once_and_waits_for_what_came_of_it(found: Life) -> None:
    life = found
    line = life.page.list.finding
    assert life.words.startswith(
        "9 to 11 is your deepest time. / On eleven of the last thirteen working days. / Keep it quiet / Got it"
    )
    line.act.click()
    line.act.click()
    assert life.pressed == [FindingAct(id=FOUND.id, act="keep")] and life.questions == [LATEST]
    life.page.apply_days(life.daemon.answer())
    assert line.act.busy, "it says the same as before"
    life.daemon.hear(life.pressed[0])
    life.page.apply_days(life.daemon.answer())
    assert "Cortex says nothing then. / Undo / Got it" in life.words and not line.act.busy
    line.act.click()
    assert life.pressed[-1] == FindingAct(id=KEPT.id, act="let_go")


def test_the_second_half_of_a_double_click_does_not_let_go_what_was_just_kept(found: Life) -> None:
    life = found
    button = life.page.list.finding.act
    at = button.mapTo(life.window, button.rect().center())

    life.page.finding_pressed.connect(life.daemon.hear)
    life.page.days_wanted.connect(lambda before: life.page.apply_days(life.daemon.answer(before)))
    QTest.mouseDClick(life.window.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    pump()
    assert [act.act for act in life.pressed] == ["keep"] and button.words == "Undo"


def test_the_answer_that_was_under_way_is_not_the_last_word(found: Life) -> None:
    """It was composed before the press. The next one says what came of it."""

    life = found
    life.page.apply_running("stopped")
    life.page.apply_running("running")
    before = life.daemon.answer()
    assert life.questions == [LATEST]
    life.page.list.finding.act.click()
    assert life.questions == [LATEST, LATEST]
    life.daemon.hear(life.pressed[0])
    life.page.apply_days(before)
    life.page.apply_days(life.daemon.answer())
    assert "Undo" in life.words and not life.waiting


def test_what_can_be_done_stands_under_the_words_and_begins_where_they_do(found: Life) -> None:
    line = found.page.list.finding
    words, act, close = (part.mapTo(found.page, QPoint(0, 0)) for part in (line.text, line.act, line.close_it))
    assert act.x() == words.x() == GUTTER and act.y() >= words.y() + line.text.height()
    assert close.y() == act.y() and close.x() > act.x() + line.act.width()


def test_what_was_pressed_keeps_its_place_when_nobody_takes_it(found: Life) -> None:
    line = found.page.list.finding
    before = line.act.mapTo(found.page, QPoint(0, 0))
    line.act.click()
    found.never_answers()
    assert line.trouble.isVisible() and line.act.mapTo(found.page, QPoint(0, 0)) == before


def test_that_a_press_was_not_taken_is_said_where_it_was_made(
    found: Life, monkeypatch: pytest.MonkeyPatch
) -> None:
    aloud: list[str] = []
    monkeypatch.setattr("cortex.apps.desktop_shell.ui.text.say", lambda _part, words: aloud.append(words))
    life = found
    button = life.page.list.finding.act
    button.click()
    assert button.busy and "taken" not in life.words
    life.answer()
    assert button.busy, "the daemon says the same as before"
    life.never_answers()
    assert "Keep it quiet / Got it / Cortex has not taken this." in life.words
    assert aloud == ["Cortex has not taken this."] and not button.busy
    button.click()
    assert len(life.pressed) == 2 and "taken" not in life.words, "it has begun anew"
    life.daemon.hear(life.pressed[1])
    life.answer()
    assert "Undo" in life.words and "taken" not in life.words


def test_a_finding_that_was_put_away_stays_away_until_it_is_told_anew(found: Life) -> None:
    life = found
    life.page.list.finding.close_it.click()
    assert life.pressed == [FindingAct(id=FOUND.id, act="close")] and "deepest" not in life.words
    life.answer()
    assert "deepest" not in life.words, "this document was on its way already"
    life.daemon.hear(life.pressed[0])
    life.page.apply_days(life.daemon.answer())
    life.daemon.finding = FOUND
    life.page.apply_days(life.daemon.answer())
    assert "deepest" in life.words, "four weeks later, and the app has run all the time"


def test_another_finding_is_told_at_once(found: Life) -> None:
    found.page.list.finding.close_it.click()
    found.daemon.finding = KEPT
    found.answer()
    assert "Undo" in found.words


def test_nothing_is_offered_that_nobody_would_hear(found: Life) -> None:
    life = found
    line, export = life.page.list.finding, life.page.list.foot.export
    life.page.apply_running("stopped")
    assert "9 to 11 is your deepest time." in life.words, "what was found is still true"
    assert not any(part.isVisible() for part in (line.act, line.close_it, export))
    life.page.apply_running("running")
    assert all(part.isVisible() for part in (line.act, line.close_it, export))


@pytest.mark.parametrize("why", ["Cortex stops", "others look on", "the finding goes"])
def test_whoever_was_at_a_button_that_goes_is_at_the_days_then(found: Life, why: str) -> None:
    life = found
    go_to(life.page.list.finding.act)
    if why == "Cortex stops":
        life.page.apply_running("stopping")
    elif why == "others look on":
        life.others_look_on(rev=2)
    else:
        life.daemon.finding = None
        life.page.apply_days(life.daemon.answer())
    assert life.ringed == [TODAY]
    life.page.apply_running("running")
    life.answer()
    assert life.ringed == [TODAY], "and stays there"


def test_there_may_be_nothing_to_do_about_a_finding(life: Life) -> None:
    life.daemon.finding = Finding(id="so", title="You begin at nine.", text="On most days.")
    life.opened()
    assert life.words.startswith("You begin at nine. / On most days. / Got it / 8")


# -- taking them along ------------------------------------------------------


def export(life: Life, kind: int = 0) -> None:
    life.page.list.foot.export.open()
    life.page.list.foot.export.choices[kind].click()
    pump()


def test_the_days_can_be_taken_along_as_two_kinds_of_file(life: Life) -> None:
    life.opened()
    export(life, 0)
    export(life, 1)
    names = [f"Cortex days {TODAY}.csv", f"Cortex days {TODAY}.json"]
    assert [(Path(path).name, kind) for path, kind in life.files] == list(zip(names, ("csv", "json"), strict=True))
    life.page.apply_export(life.files[1][0])
    assert f"Saved as Cortex days {TODAY}.json." in life.words
    assert not life.waiting, "or it would say in half a minute that nobody knows"


def test_a_file_is_proposed_among_the_documents_and_then_where_the_last_one_went(life: Life) -> None:
    """A program that was started by the Finder is in the root of the disk, where nobody may write."""

    life.opened()
    offered: list[Path] = []

    def where(proposed: Path) -> str:
        offered.append(proposed)
        return f"/somewhere/else/{proposed.name}"

    life.where = where
    export(life, 0)
    export(life, 1)
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    assert Path(documents).name == "Documents" and offered == [
        Path(documents) / f"Cortex days {TODAY}.csv", Path(f"/somewhere/else/Cortex days {TODAY}.json"),
    ]


def test_the_question_of_the_mac_has_the_whole_place(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, str]] = []

    def dialog(_over: QWidget, _title: str, place: str, kinds: str) -> tuple[str, str]:
        asked.append((place, kinds))
        return "/there/days.csv", kinds

    monkeypatch.setattr(QFileDialog, "getSaveFileName", dialog)
    assert foot.ask_where(QWidget(), Path("/a/b/days.csv")) == "/there/days.csv"
    assert asked == [("/a/b/days.csv", "CSV (*.csv)")]


def test_whoever_thinks_better_of_it_gets_no_file(life: Life) -> None:
    life.opened()
    life.where = lambda _proposed: ""
    export(life)
    life.page.list.foot.export.open()
    life.page.list.foot.export.choices[-1].click()
    assert life.files == [] and "Saved" not in life.words


def test_that_nothing_was_saved_is_said_and_can_be_tried_again(life: Life) -> None:
    life.opened()
    export(life)
    path = life.files[0][0]
    life.page.apply_export(path, "There is no room left on the disk.")
    assert "Nothing was saved. There is no room left on the disk. / Try again" in life.words
    again = life.page.list.foot.again
    go_to(again)
    life.press(Qt.Key.Key_Return)
    life.press(Qt.Key.Key_Return)
    assert life.files == [life.files[0]] * 2, "the same file in the same place"
    assert "One moment. / Try again" in life.words and life.keyboard is again, "the press was heard"
    life.page.apply_export(path)
    assert "Nothing" not in life.words and "Try again" not in life.words and "Saved as" in life.words
    assert life.keyboard is life.page.list.foot.export.button


def test_a_file_of_which_nobody_says_anything_may_be_there_or_not(life: Life) -> None:
    life.opened()
    export(life)
    assert "moment" not in life.words and "saved" not in life.words
    life.takes_long()
    assert "One moment." in life.words
    life.never_answers()
    assert "Cortex can’t tell if the file was written. / Try again" in life.words
    life.page.apply_export(life.files[0][0])
    assert "Saved as" in life.words and "Try again" not in life.words, "it was only slow"


def test_a_file_has_half_a_minute(life: Life) -> None:
    """Reading three months takes longer than reading a day."""

    (wait,) = life.page.list.foot.findChildren(Waiting)
    assert wait._lost.interval() == 30_000


def test_what_is_said_about_an_earlier_file_does_not_end_the_wait_for_the_last(life: Life) -> None:
    life.opened()
    export(life, 0)
    life.never_answers()
    export(life, 1)
    life.page.apply_export(life.files[0][0])
    assert "Saved" not in life.words and life.waiting
    life.page.apply_export(life.files[1][0])
    assert f"Saved as Cortex days {TODAY}.json." in life.words and not life.waiting


def test_what_was_said_about_a_file_goes_with_the_next_question_and_with_the_visit(life: Life) -> None:
    life.opened()
    for goes in ("question", "visit"):
        export(life)
        life.page.apply_export(life.files[-1][0])
        assert "Saved as" in life.words
        if goes == "question":
            life.page.list.foot.export.open()
        else:
            life.window.hide()
            pump()
            life.window.show()
        assert "Saved as" not in life.words, goes
        life.page.list.foot.export.close_question()


def test_a_question_that_is_open_is_not_there_any_more_at_the_next_visit(life: Life) -> None:
    life.opened().page.list.foot.export.open()
    life.window.hide()
    pump()
    assert not life.page.list.foot.export.is_open


def test_how_it_went_is_heard_also_by_somebody_who_was_elsewhere_meanwhile(life: Life) -> None:
    life.opened()
    export(life)
    life.window.hide()
    pump()
    life.page.apply_export(life.files[0][0])
    life.window.show()
    assert "Saved as" in life.words


def test_when_cortex_stops_while_a_file_is_written_nobody_knows_about_it(life: Life) -> None:
    life.opened()
    export(life)
    life.page.apply_running("stopped")
    life.never_answers()
    assert "Cortex can’t tell if the file was written." in life.words and "Try again" not in life.words
    life.page.apply_running("running")
    assert "Cortex can’t tell if the file was written. / Try again" in life.words
