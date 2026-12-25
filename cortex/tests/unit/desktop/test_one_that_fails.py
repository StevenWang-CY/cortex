"""One part of the app that fails, and all the others that go on. The daemon is the real one."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, NoReturn

import pytest
from pydantic import BaseModel
from PySide6.QtCore import QSettings

from cortex.apps.desktop_shell.app import elsewhere, windows
from cortex.apps.desktop_shell.views.breathing import screen
from cortex.apps.desktop_shell.views.menubar.menu import MenuBar
from cortex.apps.desktop_shell.views.setup import window as first_day
from cortex.apps.desktop_shell.views.suggestion import card
from cortex.libs.schemas.realtime import BreathingScreen, MacNews, SessionsRequest
from cortex.libs.schemas.views import SuggestionView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.scripts.desktop_scenes import documents
from cortex.services.api_gateway.letters import Letter
from cortex.storage.database import StorageError
from cortex.tests.support.app import App
from cortex.tests.support.desktop import until
from cortex.tests.support.mac import Mac
from cortex.tests.unit.desktop.conftest import Open

pytestmark = pytest.mark.usefixtures("meant")

CANNOT = "This window can’t be shown."


def broken(*_: object, **__: object) -> NoReturn:
    raise RuntimeError("planted")


async def cannot_be_read(*_: object) -> NoReturn:
    raise StorageError("disk I/O error")


def mac_of(app: App) -> Mac:
    assert app.mac is not None
    return app.mac


def press(app: App, row: str) -> None:
    """In the menu bar."""

    assert app.life.windows.menu is not None
    rows = app.life.windows.menu.menu.actions()
    [action] = [one for one in rows if one.text() == row and one.isVisible()]
    action.trigger()


# -- a window that cannot be built ----------------------------------------------


def test_the_window(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    whole, shown = windows.main_window, []
    monkeypatch.setattr(windows, "main_window", broken)
    monkeypatch.setattr(elsewhere, "show_log", lambda: shown.append("the log"))
    monkeypatch.setattr(windows, "has_log", lambda: True)
    app = opens()
    assert app.life.engine.standing.running == "running", "Cortex works all the same"
    assert CANNOT in app.menu() and "Quit Cortex" in app.menu()
    press(app, "Show the log")
    assert shown == ["the log"]
    monkeypatch.setattr(windows, "main_window", whole)
    press(app, "Open Cortex")
    app.reads("What are you working on?")
    assert CANNOT not in app.menu()
    app.goes()
    assert app.went_well, "that was long before the end"


def test_the_window_of_the_first_day(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(first_day, "SetupWindow", broken)
    app = opens(first=True)
    app.reads("What are you working on?")
    assert CANNOT in app.menu()


def test_the_card(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(card, "SuggestionCard", broken)
    app = opens()
    app.life.windows._shared.cortex.suggestion.tell(a_suggestion())
    assert CANNOT in app.menu()
    app.window.today.goal_set.emit("Finish the chapter")
    app.reads("Finish the chapter")


def test_the_breathing_screen(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(screen, "BreathingScreen", broken)
    app = opens()
    asked = mac_of(app).parts.reception.breathe(BreathingScreen(duration_seconds=300))
    assert app.there(asked).elapsed_seconds == 0, "nobody waits for five minutes"
    assert CANNOT in app.menu()


def test_the_mark(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Somebody who has logged in would see nothing of Cortex. So there is the window."""

    monkeypatch.setattr(windows, "MenuBar", broken)
    app = opens(begins=False)
    app.life.begins(at_login=True)
    app.is_("running")
    app.reads("What are you working on?")
    app.goes()


# -- one that fails as it draws, or as it goes ----------------------------------


def a_suggestion() -> SuggestionView:
    return SuggestionView.model_validate(documents("suggestion")["proposed"])


def test_the_menu_cannot_draw_the_day(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(MenuBar, "apply_day", broken)
    app = opens()
    app.reads("What are you working on?")
    app.window.today.goal_set.emit("Finish the chapter")
    app.reads("Finish the chapter")


def test_the_menu_cannot_say_that_cortex_has_stopped(
    opens: Open, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = opens()
    app.reads("What are you working on?")
    monkeypatch.setattr(MenuBar, "apply_away", broken)
    app.there(mac_of(app).daemon.stop())
    app.reads("Cortex has stopped.")


def test_a_window_that_cannot_go(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    app = opens()
    assert app.life.windows.card is not None
    monkeypatch.setattr(card.SuggestionCard, "forget", broken)
    before = time.monotonic()
    app.goes()
    assert time.monotonic() - before < 5
    assert mac_of(app).daemon.home.database.closed
    assert app.went_well is False, "whoever has started the program can see it"


# -- what Cortex cannot answer ---------------------------------------------------


def test_an_export_of_days_that_cannot_be_read(
    opens: Open, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = opens()
    app.window.show_place("days")
    monkeypatch.setattr(mac_of(app).parts.today, "past", cannot_be_read)
    foot = app.window.days.list.foot
    foot._where = lambda *_: str(tmp_path / "days.csv")
    foot.offer("days")
    foot.export.answered.emit("csv")
    app.reads("Nothing was saved. Cortex can’t read those days.")
    assert not (tmp_path / "days.csv").exists()


def test_days_that_cannot_be_read(opens: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """The page hears that at once, and says it. It does not wait for somebody who has answered."""

    app = opens()
    monkeypatch.setattr(mac_of(app).parts.today, "past", cannot_be_read)
    before = time.monotonic()
    app.window.show_place("days")
    app.reads("Try again")
    assert time.monotonic() - before < app.window.days._for_days.LOST_MS / 1000 - 1


def cannot_answer(app: App, about: MessageType, asked: type[BaseModel], answers: MessageType) -> None:
    table: Any = mac_of(app).daemon.server._letters._table
    table[about] = Letter(asked, cannot_be_read, ("desktop",), answers)


def test_a_day_that_cannot_be_read(opens: Open) -> None:
    app = opens()
    app.works("Finish the chapter", 20)
    app.window.show_place("days")
    app.reads("19 min")
    cannot_answer(app, MessageType.REQUEST_SESSIONS, SessionsRequest, MessageType.SESSIONS)
    app.window.days.open_day(mac_of(app).parts.today.view().day)
    app.reads("Cortex couldn’t read this day.")


def test_macos_does_not_wait_with_sleeping_for_an_answer_that_is_none(opens: Open) -> None:
    app = opens()
    cannot_answer(app, MessageType.MAC_NEWS, MacNews, MessageType.MAC_NEWS)
    before = time.monotonic()
    app.life.hear(MacNews(what="falls asleep"), waits=True)
    assert time.monotonic() - before < 1


# -- what the app has kept ---------------------------------------------------------


@pytest.mark.parametrize("noted", [
    {"break_after_minutes": 50.0}, {"break_after_minutes": 1e9}, {"suggestions_an_hour": 2.0},
    {"quiet_hours": {"monday": [[9.0, 11.5], "x"]}}, {"quiet_hours": {"someday": [[11, 9]]}},
    {"claude_through": "nowhere", "dollars_a_day": -1, "reasons_off": ["a", 7]},
])  # fmt: skip
@pytest.mark.parametrize("where", ["holds", "waiting"])
def test_settings_that_make_no_sense(
    opens: Open, tmp_path: Path, noted: dict[str, Any], where: str
) -> None:
    """Whatever is in the preferences, every page can be built and says how it is."""

    kept = QSettings(str(tmp_path / "app.ini"), QSettings.Format.IniFormat)
    kept.setValue("settings", json.dumps({"holds": {}, "waiting": {}, where: noted}))
    kept.sync()
    app = opens()
    for page in ("general", "interruptions", "claude"):
        app.life.windows.show(page)
        until(lambda page=page: app.window.settings.here == page)
    app.reads("Settings")
    assert CANNOT not in app.menu()
