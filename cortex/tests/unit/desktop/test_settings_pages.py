"""The frame of Settings, what its pages are made of, and the page General."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.metrics import GUTTER, SECTION
from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.ui import text
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.now import STARTING
from cortex.apps.desktop_shell.views.settings.general import GeneralPage
from cortex.apps.desktop_shell.views.settings.kept import Preferences, open_store
from cortex.apps.desktop_shell.views.settings.leaf import (
    MOMENT,
    SIDE,
    WIDEST,
    Leaf,
    Section,
    Told,
    on_off,
    one_of,
)
from cortex.apps.desktop_shell.views.settings.page import PLACES, SettingsPage
from cortex.apps.desktop_shell.views.settings.size import SIZES, chosen_size
from cortex.apps.desktop_shell.views.settings.store import NOT_KEPT, NOT_TAKEN, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.scripts.desktop_scenes import STOPPED, after
from cortex.scripts.desktop_scenes.settings import framed
from cortex.tests.support.desktop import (
    picture,
    pixels,
    place,
    pump,
    shown,
    spoken,
    until,
)
from cortex.tests.support.reading import read
from cortex.tests.support.settings import (
    Glass,
    button,
    control_of,
    frame_of,
    opened,
    row_of,
    running,
)
from cortex.tests.support.today import main_window

# -- the frame --------------------------------------------------------------


def test_the_places_stand_in_their_order_and_only_those_that_there_are() -> None:
    frame = SettingsPage(dict.fromkeys(("diagnostics", "macs", "focus", "general"), QWidget), Store())
    assert [one.words for one in frame.places.places] == ["General", "Your Macs", "Focus and strain", "Diagnostics"]


def test_focus_and_strain_has_its_place_after_browser_and_editor() -> None:
    names = [name for name, _ in PLACES]
    assert names.index("focus") == names.index("programs") + 1 and names.index("camera") == names.index("focus") + 1


def test_a_page_is_opened_by_its_name_or_by_a_press() -> None:
    pages = {name: QWidget() for name, _ in PLACES}
    frame = SettingsPage({name: lambda page=page: page for name, page in pages.items()}, Store())
    shown(frame, width=860, height=600)
    assert frame.here == "general" and pages["general"].isVisible()
    frame.open("macs")
    assert frame.here == "macs" and pages["macs"].isVisible() and not pages["general"].isVisible()
    assert frame.places.places[2].isChecked()
    frame.places.places[-1].click()
    assert frame.here == "diagnostics" and pages["diagnostics"].isVisible()
    frame.open("a page of tomorrow")
    assert frame.here == "diagnostics"


@pytest.mark.usefixtures("meant")
def test_a_page_that_cannot_be_built_takes_none_of_the_others_along() -> None:
    """Each is built when somebody goes there for the first time."""

    built: list[str] = []

    def builds(name: str) -> Callable[[], QWidget]:
        def build() -> QWidget:
            built.append(name)
            if name == "macs":
                raise RuntimeError("planted")
            return Leaf(f"This is {name}.")

        return build

    frame = SettingsPage({name: builds(name) for name in ("general", "macs", "privacy")}, Store())
    window = shown(frame, width=860, height=600)
    assert built == ["general"], "the one that everybody sees first"
    for name, says in (
        ("macs", "This page can’t be shown."), ("privacy", "This is privacy."), ("general", "This is general."),
        ("macs", "This page can’t be shown."),
    ):
        frame.open(name)
        pump()
        assert frame.here == name and [one.words for one in read(window)][3:] == [says]
    assert built == ["general", "macs", "privacy", "macs"]


def test_the_text_of_a_page_begins_under_the_places_and_on_the_same_line_as_on_every_page() -> None:
    """One edge for both, and nobody has to look for the first line."""

    made = main_window()
    store = Store()
    page = GeneralPage(store, {})
    frame = framed("general", page, store)
    assert place(page.first_line, opened(frame)).left() == place(made.head.places, made).left()
    below = place(page.first_line, frame).top()
    assert below == place(made.today.goal.headline, made).top() - made.head.height()


def test_the_list_and_the_page_begin_on_one_line() -> None:
    store = Store()
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store))
    first = frame_of(window).places.places[0]
    assert (
        place(first, window).top() + first.baseline
        == place(page.first_line, window).top() + page.first_line.baseline
    )


@pytest.mark.parametrize("width", [SettingsPage.LEAST[0], 860, 1500])
def test_a_control_stays_near_its_words_however_wide_the_window_is(width: int) -> None:
    store, _ = running()
    page = GeneralPage(store, {})
    page.apply_login("on")
    window = opened(framed("general", page, store, (width, 600)))
    switch = page.findChildren(Switch)[0]
    words = place(page.first_line, window).left()
    assert place(switch, window).right() - words <= WIDEST - 2 * SIDE
    assert words == 211, "and nothing is centred"
    first = frame_of(window).places.places[0]
    assert place(first, window).left() == GUTTER, "as the mark above it"


def test_it_says_that_cortex_is_not_running_but_not_twice() -> None:
    store, _ = running()
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store))
    frame = frame_of(window)
    assert not frame.notice.isVisible()
    store.lose(STOPPED)
    pump()
    assert frame.notice.isVisible() and frame.notice.text.text().startswith(STOPPED.title)
    for says_so_itself in ("diagnostics", "macs"):
        frame.open(says_so_itself)
        assert not frame.notice.isVisible()
    frame.open("general")
    assert frame.notice.isVisible()
    store.hear({"settings": {}})
    assert not frame.notice.isVisible()


def test_only_where_changes_wait_they_are_said_to_wait() -> None:
    store, _ = running()
    window = opened(framed("general", GeneralPage(store, {}), store))
    frame = frame_of(window)
    store.lose(STOPPED)
    waits = {}
    for name, _ in PLACES:
        frame.open(name)
        if frame.here == name and frame.notice.isVisible():
            waits[name] = "What you change here waits." in frame.notice.text.text()
    assert waits == {
        "general": True, "interruptions": True, "claude": True, "programs": False, "privacy": False,
    }


def test_what_helps_can_be_pressed_on_every_page_that_misses_cortex() -> None:
    store, _ = running()
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store))
    frame = frame_of(window)
    wanted: list[str] = []
    frame.remedy_wanted.connect(lambda name: (wanted.append(name), store.lose(STARTING)))
    store.lose(STOPPED)
    pump()
    assert [one.words for one in frame.notice.findChildren(Button) if one.isVisible()] == [
        "Start Cortex", "Show the log",
    ]
    start = button(frame, "Start Cortex")
    start.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(start, Qt.Key.Key_Return)
    pump()
    assert wanted == ["start"] and not frame.notice.isVisible()
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Return)
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Space)
    assert wanted == ["start"] and store.now.new_tab_page is None, "one Return too many does nothing"
    store.lose(after("taken"))
    assert frame.notice.text.text().startswith("Cortex didn’t start.") and frame.remedies.offered == ("again",)
    page.remedy_wanted.emit("log")
    assert wanted == ["start", "log"], "a page can ask for something as well"


def test_a_page_can_lead_to_another_one() -> None:
    store = Store()
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store))
    frame = frame_of(window)
    page.place_wanted.emit("macs")
    assert frame.here == "macs" and frame.places.places[2].isChecked()


def test_what_concerns_every_page_stands_at_its_foot_and_moves_nothing() -> None:
    store, _ = running()
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store, (1500, 600)))
    before = place(page.first_line, window)
    store.lose(STARTING)
    assert not frame_of(window).notice.isVisible(), "a few seconds are nothing to read"
    store.lose(STOPPED)
    pump()
    notice, words = place(frame_of(window).notice, window), place(page.first_line, window)
    assert words == before and notice.left() == words.left()
    assert notice.bottom() + 1 == window.height() - GUTTER and notice.right() <= words.left() + WIDEST


def test_a_page_that_goes_on_is_cut_by_the_window_or_by_what_stands_at_its_foot() -> None:
    """Above a strip of nothing it would look as if it ended there."""

    store, _ = running()
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store))
    for lost in (None, STOPPED, None):
        store.lose(lost) if lost else store.hear({"settings": {}})
        pump()
        below = place(frame_of(window).notice, window).top() if lost else window.height()
        assert place(page, window).bottom() + 1 == below


def test_a_window_that_opens_while_cortex_is_not_running_says_so() -> None:
    store, _ = running()
    store.lose(STOPPED)
    assert frame_of(opened(framed("general", GeneralPage(store, {}), store))).notice.isVisible()


def test_before_anybody_knows_nothing_is_said_about_it() -> None:
    store = Store()
    assert not frame_of(opened(framed("general", GeneralPage(store, {}), store))).notice.isVisible()


def test_a_disk_that_takes_no_settings_is_told_on_every_page() -> None:
    store = Store()
    window = opened(framed("general", GeneralPage(store, {}), store))
    store.hear({"settings": {}, "troubles": {"settings": "it cannot be written down"}})
    assert frame_of(window).notice.text.text() == "It cannot be written down."


def test_the_reason_for_a_refusal_is_put_away_with_the_page() -> None:
    store, _ = running()
    window = opened(framed("general", GeneralPage(store, {}), store))
    store.hear({"settings": {}, "refused": {"new_tab_page": "No"}})
    frame_of(window).open("macs")
    assert store.why_not("new_tab_page") == ""


# -- a page ------------------------------------------------------------------


def test_whoever_comes_or_comes_back_to_the_window_is_told_how_it_is_now() -> None:
    """In System Settings something may have been changed meanwhile."""

    store = Store()
    page, came = GeneralPage(store, {}), list[bool]()
    page.back.connect(lambda: came.append(True))
    window = framed("general", page, store)
    assert not came
    opened(window)
    until(lambda: bool(came))
    came.clear()
    other = opened(framed("macs", Leaf("Another window"), store))
    until(other.isActiveWindow)
    assert not came
    window.activateWindow()
    until(lambda: bool(came))
    came.clear()
    frame_of(window).open("macs")
    pump()
    assert not came, "nobody is there"
    frame_of(window).open("general")
    assert came == [True]


def test_a_part_that_goes_leaves_the_keyboard_where_nothing_can_be_pressed() -> None:
    page = Leaf("One")
    first, second, pressed = Button("Unlink"), Button("Unlink"), list[int]()
    first.clicked.connect(lambda: pressed.append(1))
    second.clicked.connect(lambda: pressed.append(2))
    for part in (first, second):
        page.add(part)
    window = shown(page, height=300)
    first.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(first, Qt.Key.Key_Return)
    page.have(first, False)
    assert window.focusWidget() is page.first_line and not first.isVisible()
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Return)
    assert pressed == [1]
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Tab)
    assert window.focusWidget() is second and ring_of(second).around is second, "and Tab goes on from there"
    page.have(first, True)
    page.have(first, False)
    assert window.focusWidget() is second, "somebody who is elsewhere stays there"


def test_only_where_the_first_line_is_news_it_is_read_out(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(text, "say", lambda part, words: heard.append(words))
    for aloud in (False, True):
        page = Leaf("One", "", aloud=aloud)
        shown(page)
        page.first_line.tell("Two")
        assert heard == (["Two"] if aloud else [])
    heard.clear()
    page = GeneralPage(Store(), {})
    shown(page, height=600)
    page.apply_login("on")
    assert not heard, "a switch says itself how it stands"


def test_news_is_read_out_once_and_to_nobody_who_cannot_see_it(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(text, "say", lambda part, words: heard.append(words))
    glass, page = Glass(monkeypatch), Leaf("", aloud=True)
    window = shown(page)
    for words in (MOMENT, "Everything works.", MOMENT, "Everything works."):
        page.first_line.tell(words)
    assert heard == ["Everything works."], "that it takes a moment is no news"
    glass.cover(window, True)
    page.first_line.tell("Cortex does not answer.")
    glass.cover(window, False)
    page.first_line.tell("Everything works.")
    assert heard == ["Everything works."] and page.first_line.text() == "Everything works."


# -- a row ------------------------------------------------------------------


def test_a_switch_changes_the_setting_at_once_and_goes_back_if_refused() -> None:
    store, heard = running(look_if_there=False)
    row = on_off(store, "look_if_there", "Check that you’re there")
    shown(row)
    switch = row.findChild(Switch)
    switch.click()
    assert switch.isChecked() and heard == [{"change": {"look_if_there": True}}]
    store.hear({"settings": {"look_if_there": False}, "refused": {"look_if_there": "It could not be saved"}})
    pump()
    assert not switch.isChecked()
    assert row.trouble.isVisible() and row.trouble.text() == "It could not be saved."
    switch.click()
    assert not row.trouble.isVisible() and len(heard) == 2


def test_what_nobody_answers_is_said_in_its_row(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    store, heard = running(look_if_there=False)
    row = on_off(store, "look_if_there", "Check that you’re there")
    shown(row)
    row.findChild(Switch).click()
    assert row.findChild(Switch).isChecked() and not row.trouble.isVisible()
    until(row.trouble.isVisible)
    assert not row.findChild(Switch).isChecked() and row.trouble.text() == as_said(NOT_TAKEN)
    row.findChild(Switch).click()
    store.hear({"settings": {"look_if_there": True}})
    pump()
    assert len(heard) == 2 and store.asked("look_if_there") is None
    store.hear({"settings": {"look_if_there": True}})
    assert row.findChild(Switch).isChecked() and not row.trouble.isVisible()


def test_every_change_has_its_own_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    store, _ = running(look_if_there=False)
    row = on_off(store, "look_if_there", "Check that you’re there")
    shown(row)
    began: list[bool] = []
    real = Waiting.begin
    monkeypatch.setattr(Waiting, "begin", lambda self, stands=None: (began.append(True), real(self, stands)))
    for turn in range(3):
        row.findChild(Switch).click()
        assert len(began) == turn + 1
    store.hear({"settings": {"look_if_there": True}, "troubles": {}})
    assert len(began) == 3


def test_a_row_can_say_what_to_press_about_it() -> None:
    row, pressed = Told("Open at login", "", Switch()), list[bool]()
    row.acted.connect(lambda: pressed.append(True))
    shown(row)
    assert not row.button.isVisible()
    row.tell("macOS wants you to allow this first.", "Open Login Items")
    assert row.trouble.isVisible() and row.button.words == "Open Login Items"
    assert row.button.width() < row.width() / 2, "no wider than its words"
    row.button.click()
    row.tell("")
    assert pressed == [True] and not row.button.isVisible() and not row.trouble.isVisible()


def test_a_choice_shows_what_holds_and_asks_for_another() -> None:
    store, heard = running(break_after_minutes=70)
    row = one_of(
        store, "break_after_minutes", "After", question="How long", says=lambda n: f"{n} min",
        answers=[("25 min", 25), ("50 min", 50), ("90 min", 90)],
    )
    shown(row)
    ask = row.findChild(Ask)
    assert ask.button.words == "70 min", "also one that is not among the answers"
    assert spoken(ask.button) == "After, 70 min"
    ask.button.click()
    assert spoken(ask.choices[0]) == "70 min, chosen", "and it can be kept"
    ask.choices[2].click()
    assert heard == [{"change": {"break_after_minutes": 50}}] and ask.button.words == "50 min"
    ask.button.click()
    assert [spoken(one) for one in ask.choices] == ["25 min", "50 min, chosen", "90 min", "Never mind"]
    ask.choices[1].click()
    ask.button.click()
    ask.choices[-1].click()
    assert len(heard) == 1 and ask.button.words == "50 min"


def test_a_row_that_is_gone_hears_nothing_any_more() -> None:
    store, _ = running(look_if_there=False)
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store))
    beside = on_off(store, "look_if_there", "Check that you’re there")
    shown(beside)
    window.close()
    window.deleteLater()
    pump()
    store.change("look_if_there", True)
    store.lose(STOPPED)
    assert beside.findChild(Switch).isChecked()


def test_what_comes_by_itself_does_not_move_the_page() -> None:
    store, _ = running()
    page = Leaf("One", "")
    for number in range(30):
        page.add(on_off(store, "look_if_there", f"Row {number}"), 0)
    page.add(on_off(store, "claude", "Let Claude write"), 0)
    shown(page, height=300)
    store.hear({"settings": {}, "troubles": {"claude": "There is no key"}})
    pump()
    assert page.verticalScrollBar().value() == 0
    store.hear({"settings": {}, "refused": {"claude": "No"}})
    pump()
    assert page.verticalScrollBar().value() > 0, "but an answer comes into view"


def test_a_section_says_what_it_is_and_its_rows_stand_one_under_the_other() -> None:
    store, _ = running()
    rows = [on_off(store, "look_if_there", f"Row {number}") for number in range(3)]
    section = Section("Breaks", "What they are for.")
    section.add(*rows, gap=6)
    window = shown(section)
    words = [one.text() for one in section.findChildren(Text) if one.isVisible()]
    assert words[:2] == ["Breaks", "What they are for."] and spoken(section) == "Breaks"
    boxes = [place(row, window) for row in rows]
    assert [one.bottom() + 1 for one in boxes[:2]] == [one.top() for one in boxes[1:]]
    bare = Section("Breaks")
    bare.add(on_off(store, "look_if_there", "Row"), gap=6)
    shown(bare)
    assert bare.height() < section.height()


def test_a_row_with_a_question_is_as_high_as_one_with_a_switch() -> None:
    store, _ = running()
    rows = (
        on_off(store, "look_if_there", "Check that you’re there"),
        one_of(store, "break_after_minutes", "After", question="How long", answers=[("50 min", 50)], says=str),
    )
    window = shown(*rows)
    assert rows[0].height() == rows[1].height()
    ask = rows[1].findChild(Ask)
    assert (
        place(ask.button, window).top() + ask.button.baseline
        == place(rows[1].title, window).top() + rows[1].title.baseline
    ), "and its words stand on the line of those they are about"


# -- General ----------------------------------------------------------------


def test_the_first_line_says_when_cortex_starts() -> None:
    page = GeneralPage(Store(), {})
    assert page.first_line.text() == MOMENT, "nobody has asked macOS yet"
    page.apply_login("on")
    assert page.first_line.text() == "Cortex starts when you log in."
    for login in ("off", "held back", None):
        page.apply_login(login)
        assert page.first_line.text() == "Cortex starts when you open it."


def test_somebody_can_have_everything_larger_from_the_next_start_on() -> None:
    kept: dict[str, Any] = {}
    page = GeneralPage(Store(), kept)
    shown(page, height=600)
    row = row_of(page, "Size")
    ask = control_of(page, "Size")
    assert ask.button.words == "Normal" and row.help.text() == ""
    for name, said in (("Larger", "From the next start."), ("Normal", "")):
        ask.button.click()
        assert [one.words for one in ask.choices] == ["Normal", "Larger", "Largest", "Never mind"]
        next(one for one in ask.choices if one.words == name).click()
        assert (ask.button.words, row.help.text(), chosen_size(kept)) == (name, said, name)
    kept["size"] = "Largest"
    again = GeneralPage(Store(), kept)
    assert control_of(again, "Size").button.words == "Largest" and row_of(again, "Size").help.text() == ""


@pytest.mark.parametrize("kept", [{}, {"size": "Huge"}, {"size": 3}, {"size": ["Larger"]}])
def test_a_size_that_nobody_has_chosen_is_the_normal_one(kept: dict[str, Any]) -> None:
    assert chosen_size(kept) == "Normal" and SIZES["Normal"] == ""
    assert [float(SIZES[name]) for name in ("Larger", "Largest")] == [1.25, 1.5]


def test_macos_is_asked_how_it_is_each_time_somebody_comes() -> None:
    page, asked = GeneralPage(Store(), {}), list[bool]()
    page.login_look_wanted.connect(lambda: asked.append(True))
    shown(page, height=600)
    until(lambda: bool(asked))


def test_login_is_asked_for_and_shown_as_macos_has_it() -> None:
    page = GeneralPage(Store(), {})
    shown(page, height=600)
    assert not page.login.isVisible(), "nobody knows yet whether that is possible"
    asked: list[bool] = []
    page.login_wanted.connect(asked.append)
    page.apply_login("off")
    switch = control_of(page, "Open at login")
    switch.click()
    assert asked == [True]
    page.apply_login("off", "macOS did not take it.")
    assert not switch.isChecked() and page.login.trouble.text() == "macOS did not take it."
    switch.click()
    assert page.login.trouble.text() == "", "what was said about the last time is not about this one"


def test_what_macos_does_not_answer_goes_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Waiting, "LOST_MS", 30)
    page = GeneralPage(Store(), {})
    shown(page, height=600)
    page.apply_login("off")
    switch = control_of(page, "Open at login")
    switch.click()
    until(page.login.trouble.isVisible)
    assert not switch.isChecked() and page.login.trouble.text() == "macOS has not answered."


def test_what_macos_holds_back_can_be_allowed_from_here() -> None:
    """It is said in the row it is about."""

    page = GeneralPage(Store(), {})
    shown(page, height=600)
    page.apply_login("held back")
    wanted: list[bool] = []
    page.login_items_wanted.connect(lambda: wanted.append(True))
    assert page.login.trouble.text() == "macOS wants you to allow this first."
    button(page.login, "Open Login Items").click()
    assert wanted == [True] and control_of(page, "Open at login").isChecked()
    page.apply_login("on")
    assert not page.login.trouble.isVisible() and not page.login.button.isVisible()


def test_where_opening_at_login_is_not_possible_there_is_no_switch_for_it() -> None:
    page = GeneralPage(Store(), {})
    shown(page, height=600)
    page.apply_login("on")
    assert page.login.isVisible()
    page.apply_login(None)
    assert not page.login.isVisible() and page.first_line.text() == "Cortex starts when you open it."


@pytest.mark.parametrize("login", [None, "off", "on", "held back"])
def test_the_rows_stand_together_whatever_macos_says(login: str | None) -> None:
    """One section under the first lines, a hairline above each row, and never two at once."""

    store = Store()
    page = GeneralPage(store, {})
    window = opened(framed("general", page, store))
    for answered in (False, True):
        if answered:
            page.apply_login(login)
            pump()
        rows = [place(row, window) for row in page.findChildren(Row) if row.isVisible()]
        assert rows[0].top() - place(page.about, window).bottom() >= SECTION - 4
        assert [row.bottom() + 1 for row in rows[:-1]] == [row.top() for row in rows[1:]]
        x = place(page.about, window).left() + 2
        lines = sorted(point.y() for point in pixels(picture(window), DAY.rule_2) if point.x() == x)
        assert lines == [row.top() for row in rows]


@pytest.mark.parametrize(("chosen", "on"), [(None, True), (True, True), (False, False)])
def test_new_tabs_show_the_day_until_somebody_says_otherwise(chosen: bool | None, on: bool) -> None:
    store, heard = running(new_tab_page=chosen)
    page = GeneralPage(store, {})
    switch = control_of(page, "Your day on new tabs")
    assert switch.isChecked() is on
    switch.click()
    assert heard == [{"change": {"new_tab_page": not on}}]


# -- between two starts of the app -------------------------------------------


def test_the_preferences_of_the_app_can_be_the_store(tmp_path: Path) -> None:
    path = str(tmp_path / "kept.ini")
    first = open_store(QSettings(path, QSettings.Format.IniFormat), lambda letter: None)
    first.change("look_if_there", True)
    first.change("quiet_hours", {"monday": ((9, 11),)})
    kept = Preferences(QSettings(path, QSettings.Format.IniFormat))
    again = Store(kept)
    assert again.now.look_if_there and again.now.quiet_hours == {"monday": [[9, 11]]}
    assert list(kept) == ["settings"] and len(kept) == 1
    kept["cooldown_seconds"] = 120
    again.hear({"settings": {}, "nothing_chosen": True})
    assert "cooldown_seconds" in kept
    again.lose(STOPPED)
    again.hear({"settings": {}})
    assert list(kept) == ["settings"], "what an older window has kept is gone once Cortex has it"
    for gone in (lambda: kept["cooldown_seconds"], lambda: kept.__delitem__("cooldown_seconds")):
        with pytest.raises(KeyError):
            gone()


def test_what_cannot_be_kept_on_this_disk_says_so_beside_the_switch(tmp_path: Path) -> None:
    folder = tmp_path / "locked"
    folder.mkdir()
    folder.chmod(0o500)
    try:
        store = open_store(QSettings(str(folder / "kept.ini"), QSettings.Format.IniFormat), lambda letter: None)
        row = on_off(store, "look_if_there", "Check that you’re there")
        shown(row)
        store.hear({"settings": {"look_if_there": False}})
        store.lose(STOPPED)
        row.findChild(Switch).click()
        pump()
        assert row.findChild(Switch).isChecked() and row.trouble.text() == as_said(NOT_KEPT)
    finally:
        folder.chmod(0o700)
