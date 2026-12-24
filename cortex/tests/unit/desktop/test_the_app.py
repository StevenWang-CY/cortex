"""The whole app with the real daemon in it: what somebody presses, and what comes of it."""

from __future__ import annotations

import asyncio
import csv
import json
import socket
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, QSettings, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QWidget

from cortex.apps.desktop_shell.app import at_login, life, over_http
from cortex.apps.desktop_shell.app.export import Export
from cortex.apps.desktop_shell.app.life import Life
from cortex.apps.desktop_shell.views.setup import progress
from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.auth import load_token_or_none
from cortex.libs.schemas.realtime import BreathingScreen
from cortex.libs.utils import daemon_process
from cortex.scripts import native_host
from cortex.scripts.desktop_scenes.programs import OneMac
from cortex.services.camera import Reading, Value
from cortex.services.runtime_daemon import CortexDaemon
from cortex.storage.database import StorageCapacityError
from cortex.tests.support.app import App
from cortex.tests.support.desktop import application, passes, pump, until
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Editor
from cortex.tests.support.settings import button, control_of
from cortex.tests.unit.desktop.conftest import Open

MINUTE = 60.0


def mac_of(app: App) -> Mac:
    assert app.mac is not None
    return app.mac


def card_of(app: App) -> SuggestionCard:
    assert app.card is not None
    return app.card


# -- a day --------------------------------------------------------------------


def test_a_goal_a_pause_and_the_end(opens: Open) -> None:
    app = opens()
    app.reads("What are you working on?")
    app.window.today.goal_set.emit("Finish the chapter")
    app.reads("Finish the chapter")
    app.window.today.pause_or_resume()
    app.reads("Paused")
    app.window.today.pause_or_resume()
    app.reads("Finish the chapter")
    app.goes()
    assert mac_of(app).daemon.home.database.closed
    assert app.went_well


def test_nobody_waits_in_vain_for_a_suggestion(opens: Open) -> None:
    """Without a browser and an editor there is nothing Cortex could suggest. It says so where it
    draws the day, until there was one. One that is closed in the evening comes back."""

    app, there = opens(), "No suggestions yet. / Connect a browser or editor"
    app.reads(there)
    app.window.today.foot.company.click()
    app.reads("Until then it draws your day, and all it offers is a break.")
    app.window.show_place("today")
    app.life.windows._shared.store.change("suggestions", False)
    until(lambda: there not in app.words())
    app.life.windows._shared.store.change("suggestions", True)
    app.reads(there)
    editor = Editor(mac_of(app).clock, "/work/shop/parser.py")
    app.there(mac_of(app).comes(editor))
    until(lambda: there not in app.words())
    app.there(editor.goes())
    until(lambda: not app.life.windows._shared.programs.others)
    assert there not in app.words()
    app.goes()
    app = opens()
    until(lambda: app.life.windows._shared.cortex.company.last is not None)
    app.reads("What are you working on?")
    assert there not in app.words()


def test_closing_the_window_ends_nothing(opens: Open) -> None:
    app = opens()
    app.reads("What are you working on?")
    app.window.close()
    passes(0.1)
    assert app.life.engine.standing.running == "running" and not app.is_over
    app.life.comes_back()
    assert app.window.isVisible()


@pytest.mark.parametrize("how", ["closes the window", "quits"])
def test_a_goal_that_somebody_has_typed_is_set_when_they_go(opens: Open, how: str) -> None:
    """Return is not the only way to be done with it."""

    app = opens()
    app.reads("What are you working on?")
    app.window.activateWindow()
    app.window.today.goal.headline.click()
    assert app.window.today.goal.field is not None
    QTest.keyClicks(app.window.today.goal.field.line, "Write the letter to Anna")
    if how == "closes the window":
        app.window.close()
    app.goes()
    again = opens()
    again.reads("Write the letter to Anna")


@pytest.mark.parametrize("how", ["closes the window", "quits"])
def test_so_is_a_name_for_this_mac(opens: Open, monkeypatch: pytest.MonkeyPatch, how: str) -> None:
    """It goes over HTTP, which takes a moment, and Cortex does not end before it has come."""

    press = over_http.press_about_macs
    monkeypatch.setattr(over_http, "press_about_macs", lambda *what: (time.sleep(0.2), press(*what)))
    app = opens()
    app.life.windows.show("macs")
    app.reads("Rename")
    app.window.activateWindow()
    button(app.window, "Rename").click()
    pump()
    line = app.window.focusWidget()
    assert isinstance(line, QLineEdit)
    QTest.keyClicks(line, "Studio upstairs")
    if how == "closes the window":
        app.window.close()
    app.goes()
    again = opens()
    again.life.windows.show("macs")
    again.reads("Studio upstairs")


def test_the_window_opens_where_it_was_when_somebody_quit(opens: Open) -> None:
    app = opens()
    app.window.move(140, 90)
    stood = app.window.pos()
    app.goes()
    assert opens().window.pos() == stood


def test_what_was_chosen_is_there_after_a_restart(opens: Open) -> None:
    app = opens()
    app.window.show_place("settings", "interruptions")
    app.reads("Suggestions")
    control_of(app.window, "Suggestions").click()
    # The very last thing before they quit is no less meant.
    app.goes()
    again = opens()
    again.life.windows.show("interruptions")
    pump()
    assert not control_of(again.window, "Suggestions").isChecked()


def test_the_days_and_what_one_was_made_of(opens: Open) -> None:
    app = opens()
    app.works("Finish the chapter", 20)
    app.window.show_place("days")
    app.reads("Today")
    app.reads("19 min")
    app.window.days.open_day(mac_of(app).parts.today.view().day)
    app.reads("Finish the chapter")


def test_the_days_as_a_file(opens: Open, tmp_path: Path) -> None:
    app = opens()
    app.works("Finish the chapter", 20)
    app.works("Answer the mail", 10)
    app.window.show_place("days")
    app.reads("Today")
    file = tmp_path / "days.csv"
    foot = app.window.days.list.foot
    foot._where = lambda *_: str(file)
    foot.export.answered.emit("csv")
    app.reads("Saved as days.csv.")
    rows = list(csv.reader(file.read_text(encoding="utf-8-sig").splitlines()))
    assert [row[4] for row in rows[1:] if row[3] == "session"] == ["Finish the chapter", "Answer the mail"]


def test_nothing_is_exported_while_others_look_on(opens: Open, tmp_path: Path) -> None:
    """It would be an empty file that says it is everything."""

    app = opens()
    app.works("A present for them", 20)
    app.window.show_place("days")
    app.reads("Today")
    mac_of(app).played.mirrored = True
    [export] = app.window.days.findChildren(Export)
    heard: list[tuple[str, str, bool]] = []
    export.done.connect(lambda *what: heard.append(what))
    export.save(str(tmp_path / "days.json"), "json")
    until(lambda: bool(heard))
    assert heard == [(str(tmp_path / "days.json"), "Others may see this screen.", False)]
    assert not (tmp_path / "days.json").exists()


# -- a suggestion ---------------------------------------------------------------


def test_an_error_a_card_a_press_and_an_undo(opens: Open) -> None:
    app = opens()
    assert app.card is None, "nothing is built before there is a use for it"
    browser = app.has_an_error_for_long()
    card, mac = card_of(app), mac_of(app)
    app.reads("The same error for eight minutes.", card)
    before = browser.addresses
    button(card, "Open it").click()
    app.reads("One tab opened.", card)
    assert len(browser.addresses) == len(before) + 1
    app.there(mac.waits(1))  # Whoever presses twice at once has not meant the second one.
    button(card, "Undo").click()
    until(lambda: browser.addresses == before)
    app.reads("Everything is back as it was.", card)


def test_cortex_dies_with_a_card_on_the_screen(opens: Open) -> None:
    """Nobody could hear what is pressed on it."""

    app = opens()
    app.has_an_error_for_long()
    card = card_of(app)
    app.there(mac_of(app).daemon.stop())
    until(lambda: not card.isVisible())
    app.reads("Cortex has stopped.")
    assert not app.life.windows._has_a_suggestion


def test_others_can_see_the_screen(opens: Open) -> None:
    app = opens()
    app.has_an_error_for_long()
    mac, card = mac_of(app), card_of(app)
    mac.played.mirrored = True
    app.there(mac.passes(MINUTE))
    until(lambda: not card.isVisible())
    app.reads("Others may see this screen.")


# -- the first day ----------------------------------------------------------------


def test_the_first_day_and_then_today(opens: Open) -> None:
    app = opens(first=True)
    first = app.life.windows.first_day
    assert app.life.windows.built == (first,)
    app.life.comes_back()
    assert app.life.windows.built == (first,), "whoever is still there goes on with that"
    assert first is not None
    for past in ("Begin", "Go on", "Go on", "Go on without it", "Show my day"):
        passes(0.45)
        [button] = [one for one in (first.main, first.aside) if one.isVisible() and one.words == past]
        button.click()
    until(lambda: app.life.windows.first_day is None)
    app.reads("What are you working on?")
    app.goes()
    again = opens(first=True)
    assert again.life.windows.first_day is None, "nobody has a second first day"


def test_who_closes_the_first_day_is_asked_again_at_the_next_start(opens: Open) -> None:
    app = opens(first=True)
    first = app.life.windows.first_day
    assert first is not None
    first.close()
    assert app.window.isVisible() and app.window.place == "today", "they are somewhere in Cortex then"
    app.window.close()
    app.life.comes_back()
    assert app.life.windows.first_day is None, "and it is not asked again and again"
    app.goes()
    assert opens(first=True).life.windows.first_day is not None


def test_at_login_only_the_mark_is_there(opens: Open) -> None:
    app = opens(begins=False)
    app.life.begins(at_login=True)
    app.is_("running")
    assert app.life.windows.built == ()
    app.life.comes_back()
    app.reads("What are you working on?")


@pytest.mark.parametrize("asks", ["comes_back", "show_settings"])
def test_whoever_was_not_told_yet_is_told_with_the_first_window_they_ask_for(opens: Open, asks: str) -> None:
    """Also if Cortex was opened at login, and whatever they were looking for."""

    app = opens(first=True, begins=False)
    app.life.begins(at_login=True)
    app.is_("running")
    assert app.life.windows.built == ()
    getattr(app.life, asks)()
    first = app.life.windows.first_day
    assert first is not None and first.isVisible()
    first.close()
    app.reads("What are you working on?")


def test_after_an_update_somebody_reads_what_is_new_before_anything_else(opens: Open) -> None:
    app = opens(first=True, begins=False)
    progress.finished_path().parent.mkdir(parents=True, exist_ok=True)
    progress.finished_path().write_text("completed\n")
    app.life.begins(at_login=True)
    app.is_("running")
    assert not progress.Progress().is_over, "nobody has seen a window yet"
    app.life.comes_back()
    first = app.life.windows.first_day
    assert first is not None
    app.reads("New in Cortex:", first)
    assert progress.Progress().is_over, "from now on they know"


def test_a_list_of_sites_from_before_is_read_out_and_goes_then(opens: Open) -> None:
    """Not before Cortex has said that nobody else sees the screen, and it is hidden again as soon as
    somebody does."""

    theirs, asks = "auto_distraction_block_custom_domains", ["example.org", "example.net"]
    app = opens(first=True, begins=False)
    kept = QSettings(str(app.folder / "app.ini"), QSettings.Format.IniFormat)
    kept.setValue(theirs, asks)
    progress.finished_path().write_text("completed\n")
    app.life.begins()
    first = app.life.windows.first_day
    assert first is not None and "You had sites of your own. Name them" in app.words(first)
    app.is_("running")
    app.reads("You had sites of your own: example.org and example.net.", first)
    mac_of(app).played.mirrored = True
    app.there(mac_of(app).passes(MINUTE))
    app.reads("so they are hidden meanwhile", first)
    first.close()
    app.goes()
    assert kept.value(theirs) == asks, "somebody may still have it open"
    app = opens(first=True)
    assert app.life.windows.first_day is None and not kept.contains(theirs)


def test_after_an_update_whoever_was_connected_still_is(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once Cortex runs, for the first picture waits for nothing. One that cannot run, because an
    earlier one still does, tells nobody of itself."""

    told: list[str] = []
    monkeypatch.setattr(OneMac, "renew", lambda self: bool(told.append("told")))
    monkeypatch.setattr(over_http, "show_the_window", lambda _: "no answer")
    first = opens(begins=False)
    first.life.begins()
    assert told == []
    first.is_("running")
    until(lambda: told == ["told"])
    second = a_second_one(opens, first, monkeypatch)
    second.life.begins()
    second.reads("It does not answer.")
    assert told == ["told"]


# -- when it does not start, or ends ------------------------------------------------


def test_cortex_ends_by_itself_and_somebody_starts_it_again(opens: Open) -> None:
    app = opens()
    app.there(mac_of(app).daemon.stop())
    app.reads("Cortex has stopped.")
    assert not app.is_over, "the program stays, and says so"
    button(app.window, "Start Cortex").click()
    app.reads("What are you working on?")


def test_whoever_opens_it_once_more_starts_cortex_too(opens: Open) -> None:
    """The Dock does so, a second press on the app, and "Start Cortex" in a browser or an editor:
    all of them can only open the app."""

    app = opens()
    app.there(mac_of(app).daemon.stop())
    app.reads("Cortex has stopped.")
    app.window.close()
    app.life.comes_back()
    app.is_("running")
    app.reads("What are you working on?")
    before = app.mac
    app.life.comes_back()
    passes(0.1)
    assert app.mac is before, "one that runs is only shown"


def test_start_cortex_in_a_browser_works_while_the_app_is_open(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The native host opens the app and waits until somebody can connect. macOS, which would open
    it, is played here."""

    app = opens()
    app.there(mac_of(app).daemon.stop())
    app.reads("Cortex has stopped.")

    def open_the_app(*command: str) -> str:
        assert command == ("open", native_host.APP)
        QTimer.singleShot(0, app.life, app.life.comes_back)
        return ""

    monkeypatch.setattr(daemon_process, "HTTP_API_PORT", app.api.port)
    monkeypatch.setattr(native_host, "is_installed", lambda: True)
    monkeypatch.setattr(native_host, "_start", open_the_app)
    answers: list[object] = []
    threading.Thread(target=lambda: answers.append(native_host.launch()), daemon=True).start()
    until(lambda: bool(answers), 30)
    assert answers == [{"status": "launched"}]


def test_a_full_disk_is_said_and_can_be_tried_again(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    app = opens(begins=False)
    whole = CortexDaemon.take_up

    async def full(self: CortexDaemon) -> None:
        raise StorageCapacityError("database or disk is full")

    monkeypatch.setattr(CortexDaemon, "take_up", full)
    app.life.begins()
    app.reads("The disk is full.")
    app.reads("Make some room, then try again.")
    for place, page in (("days", None), ("settings", "interruptions")):
        app.window.show_place(place, page)  # type: ignore[arg-type]
        app.reads("The disk is full.")
    monkeypatch.setattr(CortexDaemon, "take_up", whole)
    button(app.window, "Try again").click()
    app.window.show_place("today")
    app.reads("What are you working on?")


def test_another_program_has_the_port(opens: Open) -> None:
    """Whoever runs the tests may have a Cortex of their own running, and it has another one."""

    app = opens(begins=False)
    with socket.create_server(("127.0.0.1", app.api.port)):
        app.life.begins()
        app.reads(f"Another program uses port {app.api.port}, which it needs.")
    button(app.window, "Try again").click()
    app.reads("What are you working on?")


def a_second_one(opens: Open, first: App, monkeypatch: pytest.MonkeyPatch) -> App:
    second = opens(begins=False)
    second.api.port, second.config.api.port = first.api.port, first.api.port
    monkeypatch.setattr("cortex.libs.utils.daemon_process.DaemonProcess.at", lambda *_: 4711)
    return second


def test_a_second_one_shows_the_window_of_the_first_and_goes(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = opens()
    first.window.close()
    second = a_second_one(opens, first, monkeypatch)
    second.life.begins()
    until(lambda: second.is_over)
    until(lambda: first.window.isVisible())
    assert first.life.engine.standing.running == "running" and second.went_well


@pytest.mark.parametrize(("why_not", "said"), [
    ("no window", "It has no window. This one begins once it has quit."),
    ("other account", "Another account of this Mac has it open."),
    ("no answer", "It does not answer. This one begins once it has quit."),
    ("older", "An older Cortex is still running."),
])
def test_a_second_one_that_cannot_go_says_why_once_it_knows(
    opens: Open, monkeypatch: pytest.MonkeyPatch, why_not: str, said: str
) -> None:
    """Until then it says no more than is sure: most of the time the first one has a window."""

    asked = threading.Event()

    def show_the_window(_: object) -> str:
        asked.wait(10)
        return why_not

    monkeypatch.setattr(over_http, "show_the_window", show_the_window)
    second = a_second_one(opens, opens(), monkeypatch)
    second.life.begins()
    second.reads("Cortex is already running.")
    assert not any(more in second.words() for more in ("has quit", "account", "answer", "older"))
    asked.set()
    second.reads(said)
    assert not second.is_over, "there is something that somebody has to do"


def test_an_older_one_is_ended_with_one_press_and_then_this_one_begins(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It takes a moment, for it puts its day away first. Whoever opens this one again meanwhile starts
    nothing that would find it still there."""

    first, gone, asked = opens(), threading.Event(), list[str]()

    def end_the_other(_: object) -> None:
        asked.append("to end")
        gone.wait(10)

    monkeypatch.setattr(over_http, "show_the_window", lambda _: "older")
    monkeypatch.setattr(over_http, "end_the_other", end_the_other)
    second = a_second_one(opens, first, monkeypatch)
    second.life.begins()
    second.reads("This one begins once it has quit.")
    button(second.window, "Quit the other one").click()
    second.reads("Stopping the other Cortex. / It puts things away first.")
    second.life.comes_back()
    second.life.remedy("replace")
    passes(0.3)
    assert "Stopping the other Cortex." in second.words() and asked == ["to end"]
    first.goes()
    gone.set()
    second.is_("running")
    second.reads("What are you working on?")


def test_one_that_does_not_go_is_said_to_be_there_still(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(over_http, "show_the_window", lambda _: "no answer")
    monkeypatch.setattr(over_http, "end_the_other", lambda _: None)
    second = a_second_one(opens, opens(), monkeypatch)
    second.life.begins()
    second.reads("It does not answer.")
    button(second.window, "Quit the other one").click()
    second.is_("starting")
    second.reads("It does not answer.")
    assert not second.is_over


@pytest.mark.parametrize("after", [0, 0.02, 0.1, 0.3, 0.6])
def test_quitting_in_the_middle_of_the_start(opens: Open, after: float) -> None:
    app = opens(begins=False)
    app.life.begins()
    passes(after)
    app.goes()
    if app.mac is not None:
        assert app.mac.daemon.home.database.closed
    assert opens().life.engine.standing.running == "running", "nothing is left in its way"


def test_nobody_starts_what_is_ending(opens: Open) -> None:
    app = opens()
    app.life.quit()
    app.life.start()
    app.life.quit()
    until(lambda: app.is_over)
    passes(0.1)
    assert app.life.engine.standing.running == "stopped"


# -- what is asked for while somebody looks -------------------------------------------


def test_diagnostics_is_told_only_while_somebody_looks(opens: Open) -> None:
    app = opens()
    diagnostics = mac_of(app).parts.diagnostics
    app.window.show_place("settings", "diagnostics")
    app.reads("Cortex can’t notice anything yet.")
    assert diagnostics._windows
    app.window.show_place("today")
    until(lambda: not diagnostics._windows)
    app.window.show_place("settings", "diagnostics")
    until(lambda: bool(diagnostics._windows))
    app.window.close()
    until(lambda: not diagnostics._windows)


def test_cortex_knows_while_somebody_sees_the_day(opens: Open) -> None:
    """It looks more often then whether others see it, too. A new Cortex is told once more."""

    app = opens()

    def seen() -> set[str]:
        assert app.mac is not None
        return {page for _, page in app.mac.parts.today._seen}

    app.window.show_place("today")
    until(lambda: seen() == {"today"})
    app.window.show_place("days")
    until(lambda: seen() == {"days"})
    app.window.show_place("settings", "general")
    until(lambda: seen() == set())
    app.window.show_place("today")
    until(lambda: seen() == {"today"})

    before = app.mac
    app.life.engine.stop()
    app.is_("stopped")
    app.life.start()
    app.is_("running")
    assert app.mac is not before
    until(lambda: seen() == {"today"})
    app.window.close()
    until(lambda: seen() == set())


def test_a_look_with_the_camera(opens: Open) -> None:
    app = opens()
    app.window.show_place("settings", "diagnostics")
    app.reads("Look for a minute")
    button(app.window, "Look for a minute").click()
    eyes = mac_of(app).eyes
    until(lambda: eyes.is_open)
    app.loop.call_soon_threadsafe(  # type: ignore[union-attr]
        eyes.finds, Reading(Value(71.6, 0.97), Value(14.2, 0.95), witnessed=True)
    )
    app.reads("72 a minute")


def test_a_break(opens: Open) -> None:
    """Cortex asks for the screen, and hears how long it was open."""

    app = opens()
    seen: list[bool] = []

    def stop() -> None:
        seen.append(app.life.windows.breathing.isVisible())
        app.life.windows.breathing.close()

    app.reads("What are you working on?")
    # While it is open, everything that happens in the windows happens inside of it.
    QTimer.singleShot(700, stop)
    done = app.there(mac_of(app).parts.reception.breathe(BreathingScreen(duration_seconds=300)))
    assert seen == [True]
    assert 0 < done.elapsed_seconds < 10 and not done.completed


def test_quitting_ends_a_break(opens: Open) -> None:
    app = opens()
    app.reads("What are you working on?")
    QTimer.singleShot(700, app.life.quit)
    app.there(mac_of(app).parts.reception.breathe(BreathingScreen(duration_seconds=300)))
    until(lambda: app.is_over)
    assert not app.life.windows.breathing.isVisible()


# -- what is kept here ------------------------------------------------------------------


def privacy(app: App) -> QWidget:
    app.window.show_place("settings", "privacy")
    pump()
    return app.window


def test_a_copy_of_everything_and_then_nothing_is_left(opens: Open, tmp_path: Path) -> None:
    app = opens()
    app.works("Finish the chapter", 20)
    page = privacy(app)
    kept = page.settings._pages.currentWidget().kept_here  # type: ignore[attr-defined]
    file = tmp_path / "Mine.json"
    kept._where = lambda *_: str(file)
    button(page, "Save a copy").click()
    app.reads("Saved as Mine.json.")
    assert "Finish the chapter" in json.dumps(json.loads(file.read_text()), ensure_ascii=False)
    kept.erase_wanted.emit(False)
    app.reads("It is gone.")
    app.window.show_place("today")
    app.reads("What are you working on?")


def test_a_day_is_erased_from_its_own_page_and_goes_on(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = opens()
    app.works("Finish the chapter", 20)
    app.window.show_place("days")
    page, today = app.window.days, mac_of(app).parts.today.view().day
    until(lambda: page.list.days.rows)
    page.open_day(today)
    app.reads("Erase this day")

    def refuses(*_: object) -> None:
        raise over_http.Refused("Something is just being changed.")

    with monkeypatch.context() as patch:
        patch.setattr(over_http, "erase_a_day", refuses)
        page.day.erase.ask.answered.emit(True)
        app.reads("Something is just being changed.")
    assert "gone" not in app.words(page) and page.list.days.rows

    page.day.erase.ask.open()
    app.reads("on this Mac. The goal you have now stays.")
    page.day.erase.ask.answered.emit(True)
    app.reads("It is gone.")
    assert page.day.opened == today and "Finish the chapter" not in app.words(page)
    left = [stay for page in mac_of(app).parts.day.pages().values() for stay in page.stays]
    assert all(start == end for start, end in left), "they are still there, and it begins anew"
    app.window.show_place("today")
    app.reads("Finish the chapter")
    app.works("Finish the chapter", 6)
    app.window.show_place("days")
    until(lambda: [row.day.total for row in page.list.days.rows] == ["6 min"])


def test_another_key(opens: Open) -> None:
    app = opens()
    before = load_token_or_none()
    button(privacy(app), "Make a new one").click()
    app.reads("Done. They come back by themselves in a few seconds.")
    assert load_token_or_none() != before
    assert app.life.engine.standing.running == "running"
    # The app goes on asking with the new one.
    assert over_http.show_the_window(app.config) == ""


# -- macOS -------------------------------------------------------------------------------


def test_whether_it_opens_at_login_is_asked_of_macos(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    wished: list[bool] = []

    def wish(on: bool) -> tuple[str, str]:
        wished.append(on)
        return ("held back", "") if on else ("off", "")

    monkeypatch.setattr(at_login, "now", lambda: "off")
    monkeypatch.setattr(at_login, "wish", wish)
    app = opens()
    app.window.show_place("settings", "general")
    app.reads("Cortex starts when you open it.")
    control_of(app.window, "Open at login").click()
    app.reads("macOS wants you to allow this first.")
    assert wished == [True]


def test_a_cortex_that_is_no_app_cannot_open_at_login() -> None:
    """This one is Python. macOS knows no app of that name, and says so."""

    assert at_login.now() is None


# -- the first moment, and the last ------------------------------------------------------


class Paints(QObject):
    """Writes down when a window was drawn."""

    def __init__(self, course: list[str]) -> None:
        super().__init__()
        self.course = course

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() is QEvent.Type.Paint and isinstance(watched, MainWindow):
            self.course.append("drawn")
        return False


def test_the_window_is_there_before_cortex_begins(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """To load all of it takes a second, in which nothing else gets much done. Nobody should look at
    an empty window for that long."""

    # On a Mac that has much to do, the first picture may take longer than anybody waits for it.
    monkeypatch.setattr(life, "_DRAWN_WITHIN", 20_000)
    app, course = opens(begins=False), []
    start = app.life.engine.start
    monkeypatch.setattr(app.life.engine, "start", lambda: (course.append("begins"), start()))
    paints = Paints(course)
    application().installEventFilter(paints)
    app.life.begins()
    app.is_("running")
    application().removeEventFilter(paints)
    assert course[0] == "drawn" and course.count("begins") == 1


def test_cortex_begins_also_if_nothing_can_be_drawn(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """The window may open behind others, or on a screen that sleeps. macOS wants no picture then."""

    app = opens(begins=False)
    monkeypatch.setattr(Life, "eventFilter", lambda *_: False)
    app.life.begins()
    app.is_("running")


def test_the_card_does_not_wait_until_cortex_has_gone(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody would hear what is pressed on it."""

    app = opens()
    app.has_an_error_for_long()
    daemon, may_end = mac_of(app).daemon, threading.Event()
    stop = daemon.stop

    async def stop_later() -> None:
        await asyncio.to_thread(may_end.wait)
        await stop()

    monkeypatch.setattr(daemon, "stop", stop_later)
    app.life.quit()
    try:
        until(lambda: not card_of(app).isVisible())
        app.reads("Stopping Cortex.")
    finally:
        may_end.set()
    until(lambda: app.is_over)


def test_what_a_window_has_noted_in_the_last_moment_is_on_the_disk(opens: Open) -> None:
    """Qt writes such things when it has time, and there may be none any more."""

    app = opens()
    app.there(mac_of(app).daemon.stop())
    app.is_("stopped")
    app.life.quit()
    app.life._kept["a note"] = "in the last moment"
    app.life._go()
    assert "in the last moment" in (app.folder / "app.ini").read_text(encoding="utf-8")
