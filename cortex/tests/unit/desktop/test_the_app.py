"""The whole app with the real daemon in it: what somebody presses, and what comes of it."""

from __future__ import annotations

import csv
import json
import socket
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.app import at_login, over_http
from cortex.apps.desktop_shell.app.export import Export
from cortex.apps.desktop_shell.app.life import Life
from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard
from cortex.libs.auth import load_token_or_none
from cortex.libs.schemas.realtime import BreathingScreen
from cortex.services.camera import Reading, Value
from cortex.services.estimate import Estimate, Finding
from cortex.services.runtime_daemon import CortexDaemon
from cortex.storage.database import StorageCapacityError
from cortex.tests.support.app import App
from cortex.tests.support.desktop import passes, pump, until
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Browser, Editor, Tab
from cortex.tests.support.settings import button, control_of

MINUTE = 60.0
DOCS = Tab(1, "str.split", "https://docs.python.org/3/library/stdtypes.html", "documentation")
Open = Callable[..., App]


@pytest.fixture
def opens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Open]:
    apps: list[App] = []

    def open_it(*, begins: bool = True, **how: object) -> App:
        """The same Mac each time."""

        clock = apps[-1].clock if apps else None
        apps.append(App(tmp_path, monkeypatch, clock=clock, **how))  # type: ignore[arg-type]
        return apps[-1].begins() if begins else apps[-1]

    yield open_it
    for app in apps:
        if not app.is_over:
            app.goes()


def mac_of(app: App) -> Mac:
    assert app.mac is not None
    return app.mac


def card_of(app: App) -> SuggestionCard:
    assert app.card is not None
    return app.card


def works(app: App, goal: str, minutes: int) -> None:
    """Somebody sits at this Mac for so long, and works on that."""

    mac = mac_of(app)
    app.window.today.goal_set.emit(goal)
    until(lambda: mac.parts.goals.title == goal)

    async def work() -> None:
        for _ in range(minutes):
            mac.parts.sessions.look()
            await mac.passes(MINUTE)
        mac.parts.sessions.look()

    app.there(work())


def an_error_stays(app: App) -> Browser:
    """The same one for as long as it takes, and then there is a card."""

    mac = mac_of(app)
    editor, browser = Editor(mac.clock, "/work/shop/parser.py"), Browser(mac.clock, DOCS)
    app.there(mac.comes(editor))
    app.there(mac.comes(browser))
    app.there(mac.passes(MINUTE))
    editor.finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
    app.there(mac.passes(8.5 * MINUTE))
    until(lambda: app.card is not None and app.card.isVisible())
    # What was meant for the window behind it is no press on a button that has just come.
    app.there(mac.waits(1))
    return browser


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


def test_closing_the_window_ends_nothing(opens: Open) -> None:
    app = opens()
    app.reads("What are you working on?")
    app.window.close()
    passes(0.1)
    assert app.life.engine.now.running == "running" and not app.is_over
    app.life.comes_back()
    assert app.window.isVisible()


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
    works(app, "Finish the chapter", 20)
    app.window.show_place("days")
    app.reads("Today")
    app.reads("19 min")
    app.window.days.open_day(mac_of(app).parts.today.view().day)
    app.reads("Finish the chapter")


def test_the_days_as_a_file(opens: Open, tmp_path: Path) -> None:
    app = opens()
    works(app, "Finish the chapter", 20)
    works(app, "Answer the mail", 10)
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
    works(app, "A present for them", 20)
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


def test_two_hours_are_kept_quiet_on_days_and_given_back_in_the_settings(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = Finding(9, 11, on=11, of=13)
    monkeypatch.setattr(Estimate, "deepest_hours", lambda self, zone: found)
    app = opens()
    mac = mac_of(app)
    works(app, "Finish the chapter", 20)
    app.window.show_place("days")
    app.reads("On eleven of the last thirteen working days.")
    button(app.window, "Keep it quiet").click()
    app.reads("Cortex says nothing then.")
    assert mac.parts.settings.now.quiet_hours["monday"] == ((9, 11),)
    app.window.show_place("settings", "interruptions")
    app.reads("Cortex says nothing then.")
    button(app.window.settings, "Undo").click()
    until(lambda: mac.parts.settings.now.quiet_hours == {})
    until(lambda: "Cortex says nothing then." not in app.words())


# -- a suggestion ---------------------------------------------------------------


def test_an_error_a_card_a_press_and_an_undo(opens: Open) -> None:
    app = opens()
    assert app.card is None, "nothing is built before there is a use for it"
    browser = an_error_stays(app)
    card, mac = card_of(app), mac_of(app)
    app.reads("The same error for eight minutes.", card)
    before = browser.addresses
    button(card, "Open it").click()
    app.reads("One tab opened.", card)
    assert len(browser.addresses) == len(before) + 1
    app.there(mac.waits(1))  # Whoever presses twice at once has not meant the second one.
    button(card, "Undo").click()
    until(lambda: browser.addresses == before)
    until(lambda: not card.isVisible() or "Undo" not in app.words(card))


def test_cortex_dies_with_a_card_on_the_screen(opens: Open) -> None:
    """Nobody could hear what is pressed on it."""

    app = opens()
    an_error_stays(app)
    card = card_of(app)
    app.there(mac_of(app).daemon.stop())
    until(lambda: not card.isVisible())
    app.reads("Cortex has stopped.")
    assert not app.life.windows._has_a_suggestion


def test_others_can_see_the_screen(opens: Open) -> None:
    app = opens()
    an_error_stays(app)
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
    for _ in range(5):
        passes(0.45)
        first.aside.click() if first.aside.isVisible() else first.main.click()
        if app.life.windows.first_day is None:
            break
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
    app.life.comes_back()
    assert app.window.isVisible(), "they want to see Cortex, and not that"
    app.goes()
    assert opens(first=True).life.windows.first_day is not None


def test_at_login_only_the_mark_is_there(opens: Open) -> None:
    app = opens(begins=False)
    app.life.begins(at_login=True)
    app.is_("running")
    assert app.life.windows.built == ()
    app.life.comes_back()
    app.reads("What are you working on?")


# -- when it does not start, or ends ------------------------------------------------


def test_cortex_ends_by_itself_and_somebody_starts_it_again(opens: Open) -> None:
    app = opens()
    app.there(mac_of(app).daemon.stop())
    app.reads("Cortex has stopped.")
    assert not app.is_over, "the program stays, and says so"
    button(app.window, "Start Cortex").click()
    app.reads("What are you working on?")


def test_a_full_disk_is_said_and_can_be_tried_again(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    app = opens(begins=False)
    whole = CortexDaemon.take_up

    async def full(self: CortexDaemon) -> None:
        raise StorageCapacityError("database or disk is full")

    monkeypatch.setattr(CortexDaemon, "take_up", full)
    app.life.begins()
    app.reads("Cortex didn’t start.")
    app.reads("The disk is full. Make some room, then try again.")
    for place, page in (("days", None), ("settings", "interruptions")):
        app.window.show_place(place, page)  # type: ignore[arg-type]
        app.reads("Cortex didn’t start.")
    monkeypatch.setattr(CortexDaemon, "take_up", whole)
    button(app.window, "Start Cortex").click()
    app.window.show_place("today")
    app.reads("What are you working on?")


def test_another_program_has_the_port(opens: Open) -> None:
    """Whoever runs the tests may have a Cortex of their own running, and it has another one."""

    app = opens(begins=False)
    with socket.create_server(("127.0.0.1", app.api.port)):
        app.life.begins()
        app.reads(f"Another program uses port {app.api.port}, which it needs.")
    button(app.window, "Start Cortex").click()
    app.reads("What are you working on?")


def test_a_second_one_shows_the_window_of_the_first_and_goes(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = opens()
    first.window.close()
    second = opens(begins=False)
    second.api.port, second.config.api.port = first.api.port, first.api.port
    monkeypatch.setattr("cortex.libs.utils.daemon_process.DaemonProcess.at", lambda *_: 4711)
    second.life.begins()
    until(lambda: second.is_over)
    until(lambda: first.window.isVisible())
    assert first.life.engine.now.running == "running"


@pytest.mark.parametrize("after", [0, 0.02, 0.1, 0.3, 0.6])
def test_quitting_in_the_middle_of_the_start(opens: Open, after: float) -> None:
    app = opens(begins=False)
    app.life.begins()
    passes(after)
    app.goes()
    if app.mac is not None:
        assert app.mac.daemon.home.database.closed
    assert opens().life.engine.now.running == "running", "nothing is left in its way"


def test_nobody_starts_what_is_ending(opens: Open) -> None:
    app = opens()
    app.life.quit()
    app.life.start()
    app.life.quit()
    until(lambda: app.is_over)
    passes(0.1)
    assert app.life.engine.now.running == "stopped"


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
    works(app, "Finish the chapter", 20)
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


def test_another_key(opens: Open) -> None:
    app = opens()
    before = load_token_or_none()
    button(privacy(app), "Make a new one").click()
    app.reads("Done. They come back by themselves in a few seconds.")
    assert load_token_or_none() != before
    assert app.life.engine.now.running == "running"
    # The app goes on asking with the new one.
    assert over_http.show_the_window(app.config) is True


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


def test_life_is_what_macos_asks() -> None:
    for name in ("begins", "comes_back", "show_settings", "quit"):
        assert callable(getattr(Life, name))
