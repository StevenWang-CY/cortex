"""The page "Browser and editor": a row for each, one button, and the steps under it."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QExposeEvent, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs import rows as rows_module
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.model import ABOUT, WORKS_WITH, Found
from cortex.apps.desktop_shell.views.programs.rows import ProgramRow, ProgramRows
from cortex.apps.desktop_shell.views.programs.this_mac import MISPLACED
from cortex.apps.desktop_shell.views.settings.programs import ProgramsPage
from cortex.scripts.desktop_scenes.programs import (
    LOST,
    NOT_THERE,
    OFF,
    SET_UP,
    AtOnce,
    OneMac,
    talking,
)
from cortex.tests.support.desktop import assert_at_rest, chain, place, pump, shown, spoken, until
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.listening import everything_read_out


class Looked(OneMac):
    """Counts how often somebody asks."""

    def __init__(self, *args: Any, **more: Any) -> None:
        super().__init__(*args, **more)
        self.installed_asked = self.glances = self.pages = 0

    def installed(self) -> Any:
        self.installed_asked += 1
        return super().installed()

    def glance(self, one: Any) -> Found:
        self.glances += 1
        return super().glance(one)

    def open_page(self, one: Any) -> bool:
        self.pages += 1
        return super().open_page(one)


def page(mac: OneMac, height: int = 640) -> tuple[ProgramsPage, AppWindow]:
    made = ProgramsPage(Programs(mac, copy=lambda _: None, errands=AtOnce()))
    return made, shown(made, width=660, height=height)


def hear(made: ProgramsPage, *names: str) -> None:
    """These are connected now, and no others."""

    made._programs.hear(talking(*names))


def words(window: QWidget) -> list[str]:
    return [one.words for one in read(window)]


def press(row: ProgramRow) -> None:
    QTest.mouseClick(row.act, Qt.MouseButton.LeftButton)
    pump()


def come_back(window: AppWindow) -> None:
    """From a window of another program."""

    shown(QWidget())
    window.activateWindow()
    pump()


# -- what it says -----------------------------------------------------------


def test_the_first_line_says_whether_anything_is_connected() -> None:
    made, window = page(OneMac({"chrome": NOT_THERE, "vscode": SET_UP}))
    assert words(window)[0] == "Nothing is connected right now."
    hear(made, "chrome", "vscode")
    assert words(window)[0] == "Chrome and VS Code are connected."
    hear(made)
    assert words(window)[0] == "Nothing is connected right now."


def test_before_anybody_knows_it_claims_nothing() -> None:
    programs = Programs(OneMac({}), copy=lambda _: None, errands=AtOnce())
    made = ProgramsPage(programs)
    assert made.first_line.text() == "" and made.about.text() == ""
    assert not made.rows.misplaced.isVisibleTo(made)


def test_what_talks_to_cortex_gets_its_name_only_after_somebody_has_looked() -> None:
    """Until then nobody can say whether it is one of those that are here."""

    programs = Programs(OneMac({"chrome": SET_UP}), copy=lambda _: None, errands=AtOnce())
    made = ProgramsPage(programs)
    hear(made, "chrome")
    assert made.first_line.text() == ""
    programs.look()
    assert made.first_line.text() == "Chrome is connected."
    assert ProgramsPage(programs).first_line.text() == "Chrome is connected.", "a page that is built later knows it, too"


def test_a_mac_without_any_of_them_hears_what_cortex_works_with() -> None:
    made, window = page(OneMac({}))
    assert made.first_line.text() == "Nothing here to connect." and made.about.text() == WORKS_WITH
    assert chain(window) == []


def test_one_that_is_none_of_the_rows_is_connected_all_the_same() -> None:
    made, window = page(OneMac({"vscode": NOT_THERE}))
    hear(made, "edge")
    assert words(window)[0] == "A browser is connected."
    made, window = page(OneMac({}))
    hear(made, "edge")
    assert words(window)[0] == "A browser is connected." and made.about.text() == ABOUT


def test_a_copy_in_the_wrong_folder_says_so_before_anybody_tries() -> None:
    made, window = page(OneMac({"chrome": NOT_THERE, "vscode": SET_UP}, misplaced=True))
    said = " ".join(words(window))
    assert MISPLACED in said and said.index(MISPLACED) < said.index("Chrome") and made.about.text() == ABOUT
    assert chain(window) == [], "there is nothing to press that could work"
    made, window = page(OneMac({}, misplaced=True))
    assert MISPLACED in " ".join(words(window)), "somebody may be about to install one"
    made, window = page(OneMac({"chrome": NOT_THERE}))
    assert "Applications" not in " ".join(words(window)) and len(chain(window)) == 1
    assert place(made.rows.rows["chrome"], made.rows).top() == 0, "and nothing keeps room for it"


def test_one_that_was_switched_off_leads_to_where_it_can_be_switched_on() -> None:
    mac = Looked({"chrome": OFF})
    made, window = page(mac)
    chrome = made.rows.rows["chrome"]
    assert "The extension is there, but it is switched off in Chrome." in words(window)
    assert chrome.act.words == "Open chrome://extensions"
    press(chrome)
    assert mac.pages == 1 and chrome.act.words == "Open chrome://extensions" and not chrome.left.isVisible()
    mac.found["chrome"] = SET_UP
    come_back(window)
    assert chrome.row.help.text().startswith("Set up.")


# -- connecting -------------------------------------------------------------


def test_each_row_has_one_button_and_it_is_named_after_its_program() -> None:
    made, window = page(OneMac({"chrome": NOT_THERE, "vscode": SET_UP}))
    assert [spoken(stop) for stop in chain(window)] == ["Chrome, Connect", "VS Code, Connect again"]
    hear(made, "chrome", "vscode")
    assert chain(window) == [], "nothing would help one that is connected"


def test_one_press_does_all_of_it_and_shows_what_is_left() -> None:
    mac = Looked({"chrome": NOT_THERE, "vscode": NOT_THERE})
    made, window = page(mac)
    chrome = made.rows.rows["chrome"]
    press(chrome)
    assert mac.pages == 1 and not chrome.act.isVisible()
    said = words(window)
    assert said.index("Switch on “Developer mode”") < said.index("Press “Load unpacked”") < said.index("VS Code")
    assert [step.accessibleName() for step in chrome.left.steps.steps] == [
        "Chrome knows where Cortex is, done", "Switch on “Developer mode”, at the top right",
        "Press “Load unpacked”", "Press Shift-Command-G, Command-V, and Return twice, the folder is copied",
        "Quit Chrome with Command-Q, and open it again, not only its windows",
    ]
    QTest.mouseClick(chrome.left.page, Qt.MouseButton.LeftButton)
    assert mac.pages == 2


def test_the_keyboard_goes_on_to_what_is_left() -> None:
    made, window = page(OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE}))
    QTest.keyClick(window, Qt.Key.Key_Tab)
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Return)
    pump()
    left = made.rows.rows["chrome"].left
    assert window.focusWidget() is left.page and spoken(left.page) == "Chrome, Open the page again"
    assert ring_of(left.page).around is left.page


def test_when_its_button_goes_the_keyboard_is_not_at_that_of_the_next_program() -> None:
    """Somebody who presses Return a second time would connect that one."""

    made, window = page(OneMac({"chrome": SET_UP, "vscode": NOT_THERE}))
    chrome, code = made.rows.rows["chrome"], made.rows.rows["vscode"]
    chrome.act.setFocus(Qt.FocusReason.TabFocusReason)
    hear(made, "chrome")
    pump()
    assert not chrome.act.isVisible() and window.focusWidget() is chrome.row.title
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Return)
    assert code.act.words == "Connect"
    QTest.keyClick(window.focusWidget(), Qt.Key.Key_Tab)
    assert window.focusWidget() is code.act, "and Tab goes on from there"


def test_an_editor_is_connected_with_one_press_and_nothing_is_left() -> None:
    made, _ = page(OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE}))
    code = made.rows.rows["vscode"]
    press(code)
    assert code.row.help.text().startswith("Set up.") and not code.left.isVisible()
    assert code.act.words == "Connect again"


def test_what_went_wrong_stands_beside_the_button_to_try_again() -> None:
    made, _ = page(OneMac({"vscode": NOT_THERE}, refuses="VS Code did not finish within a minute."))
    code = made.rows.rows["vscode"]
    press(code)
    assert code.row.help.text() == "VS Code did not finish within a minute." and code.act.words == "Try again"
    assert code.act.accessibleDescription() == "VS Code did not finish within a minute."


def test_the_way_out_if_starting_again_does_not_help() -> None:
    mac = Looked({"chrome": SET_UP})
    made, window = page(mac)
    chrome = made.rows.rows["chrome"]
    press(chrome)
    assert "If that does not help, open chrome://extensions in Chrome" in " ".join(words(window))
    assert not made.rows._again.isActive(), "there is nothing to wait for"
    assert chrome.left.page.words == "Open that page" and mac.pages == 0
    QTest.mouseClick(chrome.left.page, Qt.MouseButton.LeftButton)
    assert mac.pages == 1
    mac.found["chrome"] = NOT_THERE
    come_back(window)
    assert chrome.act.words == "Connect" and chrome.act.isVisible() and not chrome.left.isVisible()


# -- looking ----------------------------------------------------------------


def test_it_looks_each_time_somebody_comes() -> None:
    mac = Looked({"chrome": NOT_THERE})
    _, window = page(mac)
    assert mac.installed_asked == 1
    window.close()
    window.show()
    pump()
    assert mac.installed_asked == 2


@pytest.mark.parametrize(("before", "misplaced", "after", "line", "act"), [
    ({}, False, {"chrome": NOT_THERE}, "Not connected. It takes about a minute, and some of it is yours to do.", "Connect"),
    ({"chrome": NOT_THERE}, False, {"chrome": SET_UP}, "Set up.", "Connect again"),
    ({"chrome": SET_UP}, False, {"chrome": NOT_THERE}, "Not connected.", "Connect"),
    ({"chrome": SET_UP}, False, {"chrome": LOST}, "The extension is there, but Chrome can’t find Cortex.", "Connect again"),
    ({"chrome": NOT_THERE}, True, {"chrome": NOT_THERE}, "Not connected.", "Connect"),
])
def test_whoever_comes_back_sees_how_it_is_now(
    before: dict[str, Found], misplaced: bool, after: dict[str, Found], line: str, act: str
) -> None:
    """In every state, also if there was nothing here to look at."""

    mac = OneMac(before, misplaced=misplaced)
    made, window = page(mac)
    mac.found, mac.misplaced = dict(after), False
    come_back(window)
    chrome = made.rows.rows["chrome"]
    assert chrome.row.help.text().startswith(line) and chrome.act.words == act
    del mac.found["chrome"]
    come_back(window)
    assert made.first_line.text() == "Nothing here to connect." and "Chrome" not in words(window)


def test_a_look_that_fails_takes_nothing_back(monkeypatch: pytest.MonkeyPatch) -> None:
    mac = OneMac({"chrome": SET_UP})
    made, window = page(mac)

    def look(_: object) -> Found:
        raise OSError("Preferences cannot be read")

    monkeypatch.setattr(mac, "look", look)
    come_back(window)
    assert made.rows.rows["chrome"].row.help.text().startswith("Set up.")


def test_it_watches_only_while_somebody_is_at_the_steps_and_can_see_them() -> None:
    mac = Looked({"chrome": NOT_THERE})
    made, window = page(mac)
    watch = made.rows._again
    assert not watch.isActive()
    assert_at_rest(window)
    press(made.rows.rows["chrome"])
    assert watch.isActive() and watch.interval() == 2_000
    window.hide()
    pump()
    assert not watch.isActive()
    window.show()
    pump()
    assert watch.isActive()
    before = mac.glances
    watch.timeout.emit()
    assert mac.glances == before + 1
    mac.found["chrome"] = SET_UP
    watch.timeout.emit()
    assert not watch.isActive(), "there is nothing more to see"
    assert [step.stop.filling for step in made.rows.rows["chrome"].left.steps.steps][-2:] == ["full", "open"]


def test_a_page_that_nobody_sees_watches_nothing() -> None:
    """Settings and the first day share what they know, and one of them is hidden."""

    programs = Programs(OneMac({"chrome": NOT_THERE}), copy=lambda _: None, errands=AtOnce())
    seen, hidden = ProgramsPage(programs), ProgramsPage(programs)
    shown(seen, width=660, height=640)
    programs.connect_to("chrome")
    assert seen.rows._again.isActive() and not hidden.rows._again.isActive()


def test_a_window_that_is_covered_or_in_the_dock_watches_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever is at the steps may have the browser over all of it. Qt still calls it visible."""

    made, window = page(OneMac({"chrome": NOT_THERE}))
    press(made.rows.rows["chrome"])
    with monkeypatch.context() as macos:
        macos.setattr(type(window.windowHandle()), "isExposed", lambda _: False)
        QApplication.sendEvent(window.windowHandle(), QExposeEvent(QRegion()))
        pump()
        assert window.isVisible() and not made.rows._again.isActive()
    QApplication.sendEvent(window.windowHandle(), QExposeEvent(QRegion(0, 0, 9, 9)))
    pump()
    assert made.rows._again.isActive()


def test_it_looks_at_once_when_somebody_comes_back_from_the_browser() -> None:
    mac = Looked({"chrome": NOT_THERE})
    made, window = page(mac)
    press(made.rows.rows["chrome"])
    before = mac.glances
    come_back(window)
    assert mac.glances == before + 1


# -- for those who listen ---------------------------------------------------


def test_what_changes_is_read_out_with_the_name_of_the_program(monkeypatch: pytest.MonkeyPatch) -> None:
    heard = everything_read_out(monkeypatch)
    made, _ = page(OneMac({"chrome": SET_UP, "vscode": SET_UP}))
    assert heard == [], "whoever comes here reads it by themselves"
    hear(made, "chrome")
    assert heard == ["Chrome: Connected."]
    hear(made, "chrome")
    assert len(heard) == 1


def test_the_first_look_is_no_news(monkeypatch: pytest.MonkeyPatch) -> None:
    """It takes a moment, and then the page says how things stand. Nothing has happened."""

    heard = everything_read_out(monkeypatch)
    programs = Programs(OneMac({"chrome": SET_UP, "vscode": NOT_THERE}), copy=lambda _: None, errands=Errands())
    made = ProgramsPage(programs)
    shown(made, width=660, height=640)
    until(lambda: len(made.rows.rows) == 2 and all(one.found for one in programs.standings))
    assert made.rows.isVisible() and heard == []


def test_a_step_that_somebody_has_done_is_read_out_once(monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(rows_module, "say", lambda _, words: heard.append(words))
    mac = OneMac({"chrome": NOT_THERE}, opens=False)
    made, _ = page(mac)
    press(made.rows.rows["chrome"])
    heard.clear()
    mac.opens = True
    QTest.mouseClick(made.rows.rows["chrome"].left.page, Qt.MouseButton.LeftButton)
    assert heard == [], "it says the same as before"
    mac.found["chrome"] = SET_UP
    made.rows._again.timeout.emit()
    assert heard == ["Chrome: The extension is there. One step is left."]


def test_a_row_that_is_gone_takes_its_steps_along() -> None:
    mac = OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE})
    programs = Programs(mac, copy=lambda _: None, errands=AtOnce())
    rows = ProgramRows(programs)
    window = shown(rows, width=600)
    programs.look()
    programs.connect_to("chrome")
    del mac.found["chrome"]
    programs.look()
    pump()
    assert "Chrome" not in " ".join(words(window)) and list(rows.rows) == ["vscode"]
    assert rows.findChildren(ProgramRow) == [rows.rows["vscode"]]
    assert not rows._again.isActive()
