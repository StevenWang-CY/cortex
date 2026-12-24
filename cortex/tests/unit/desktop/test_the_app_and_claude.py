"""Claude in the whole app: a key, a request that somebody reads, and one that nobody does.

The windows are real, and so are the daemon, its settings and the library that sends. A small
server stands in the place of Anthropic.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.keychain import Kept
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard
from cortex.libs.llm.providers import Provider
from cortex.services.llm_engine import create_llm_client
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.app import App
from cortex.tests.support.claude import (
    KEY,
    NoKeychain,
    Reply,
    Server,
    message,
    refused,
    stand_in,
)
from cortex.tests.support.desktop import passes, pump, until
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Browser
from cortex.tests.support.settings import button, control_of
from cortex.tests.unit.desktop.drawer import Drawer

IT_WORKS = Reply({"data": [], "has_more": False, "first_id": None, "last_id": None})
RULE, CLAUDE = "The same error for eight minutes.", "A name hides the function str."


class Shared(Drawer):
    """One Keychain for the window, which keeps the key, and for the daemon, which reads it."""

    def __init__(self, daemons: NoKeychain) -> None:
        super().__init__()
        self._daemons = daemons

    def keep(self, provider: Provider, key: str) -> Kept:
        self._daemons.keep(provider.id, key)
        return super().keep(provider, key)


@pytest.fixture
def anthropic(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    """It answers in a thread of its own, as somebody far away does."""

    loop, server = asyncio.new_event_loop(), Server()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    asyncio.run_coroutine_threadsafe(server.__aenter__(), loop).result(5)
    stand_in(monkeypatch, server.address)
    yield server
    asyncio.run_coroutine_threadsafe(server.__aexit__(), loop).result(5)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()


Open = Callable[..., App]


@pytest.fixture
def opens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, anthropic: Server) -> Iterator[Open]:
    monkeypatch.setattr(Asking, "UNREAD_MS", 0)
    apps: list[App] = []

    def with_claude(app: App) -> CortexDaemon:
        app.loop = asyncio.get_running_loop()
        app.mac = Mac(app.folder / "data", clock=app.clock, api=app.api, planner=create_llm_client)
        return app.mac.daemon

    def open_it(*, first: bool = False) -> App:
        keys = Shared(NoKeychain(monkeypatch))
        apps.append(App(tmp_path, monkeypatch, make=with_claude, keys=keys, first=first))
        return apps[-1].begins()

    yield open_it
    for app in apps:
        if not app.is_over:
            app.goes()


@pytest.fixture
def app(opens: Open) -> App:
    return opens()


def mac_of(app: App) -> Mac:
    assert app.mac is not None
    return app.mac


def card_of(app: App) -> SuggestionCard:
    assert app.card is not None
    return app.card


def page_of(app: App) -> ClaudePage:
    page = app.window.findChild(ClaudePage)
    assert page is not None
    return page


def gives_a_key(app: App, anthropic: Server) -> None:
    """Somebody switches Claude on in Settings, and pastes a key there."""

    app.window.show_place("settings", "claude")
    control_of(app.window, "Let Claude write").click()
    app.reads("Claude needs a key.")
    anthropic.replies = [IT_WORKS]
    page_of(app).key.field.line.line.setText(KEY)
    button(app.window, "Keep it").click()
    app.reads("There is one in the Keychain, and it works.")
    app.reads("Claude writes when you ask it.")


def asks_claude(app: App) -> Browser:
    """They press it on the card. The window comes, and the card is not in its way."""

    browser = app.has_an_error_for_long()
    card = card_of(app)
    app.reads(RULE, card)
    button(card, "Ask Claude").click()
    until(lambda: app.life.windows.request.isVisible())
    app.reads("This is what Claude would get.", app.life.windows.request)
    until(lambda: not card.isVisible())
    return browser


def said_to(anthropic: Server) -> list[str]:
    """What has arrived there, but for the questions about a key."""

    return [one.body["messages"][0]["content"] for one in anthropic.seen if one.method == "POST"]


# -- a key ------------------------------------------------------------------


def test_a_key_that_nobody_takes_is_said_so_where_it_was_pasted(app: App, anthropic: Server) -> None:
    app.window.show_place("settings", "claude")
    control_of(app.window, "Let Claude write").click()
    app.reads("Claude needs a key.")
    anthropic.replies = [Reply(refused("authentication_error"), 401)]
    page_of(app).key.field.line.line.setText(KEY)
    button(app.window, "Keep it").click()
    app.reads("Anthropic does not take the key.")
    [asked] = anthropic.seen
    assert (asked.method, asked.body) == ("GET", b""), "nothing but the key goes along"


def test_on_the_first_day_somebody_goes_on_once_the_key_works(opens: Open, anthropic: Server) -> None:
    app = opens(first=True)
    first = app.life.windows.first_day
    assert first is not None
    first.go_to(2)
    line = first.claude.key.line.line
    anthropic.replies = [Reply(refused("authentication_error"), 401), IT_WORKS]
    for _ in range(2):
        until(lambda: line.isVisible() and line.text() == "")
        line.setText(KEY)
        passes(0.45)
        button(first, "Let Claude write").click()
        until(lambda: not first.main.busy)
        if first.here == 2:
            app.reads("Anthropic does not take the key.", first)
            assert not mac_of(app).parts.settings.now.claude
    assert first.here == 3 and len(anthropic.seen) == 2
    until(lambda: mac_of(app).parts.settings.now.claude)


# -- each request is shown first ----------------------------------------------


def test_from_the_card_to_claude_and_back_to_the_card(app: App, anthropic: Server) -> None:
    gives_a_key(app, anthropic)
    app.window.close()
    browser = asks_claude(app)
    window, card = app.life.windows.request, card_of(app)
    assert RULE in app.words(window) and said_to(anthropic) == [], "nothing has gone yet"
    control_of(window, "Where you are in a file").click()
    app.reads("File: parser.py", window)
    words = window.request.asking.view.words if window.request.asking.view else ""
    anthropic.replies = [Reply(message())]
    button(window, "Send it once").click()
    until(lambda: not window.isVisible() and card.isVisible())
    app.reads(CLAUDE, card)
    assert said_to(anthropic) == [words], "word for word, and once"
    app.there(mac_of(app).waits(1))
    before = browser.addresses
    button(card, "Open it").click()
    app.reads("One tab opened.", card)
    assert len(browser.addresses) == len(before) + 1
    app.window.show_place("settings", "claude")
    app.reads("You had read it.")
    button(app.window, "Read it").click()
    app.reads("File: parser.py")
    app.reads("This came back:")


@pytest.mark.parametrize("way", ["Close", "the window itself"])
def test_whoever_closes_the_request_has_the_card_again_and_nothing_goes(
    app: App, anthropic: Server, way: str
) -> None:
    gives_a_key(app, anthropic)
    asks_claude(app)
    window, card = app.life.windows.request, card_of(app)
    button(window, "Close").click() if way == "Close" else window.close()
    until(lambda: card.isVisible())
    app.reads(RULE, card)
    until(lambda: not mac_of(app).parts.asking.documents())
    assert said_to(anthropic) == [] and not window.isVisible()
    app.there(mac_of(app).waits(1))
    button(card, "Ask Claude").click()
    until(lambda: window.isVisible())
    app.reads("The same words as before.", window)


def test_a_pause_takes_the_request_off_the_screen(app: App, anthropic: Server) -> None:
    gives_a_key(app, anthropic)
    asks_claude(app)
    card, seen = card_of(app), []
    came, card.appear = card.appear, lambda: seen.append("the card") or came()  # type: ignore[method-assign]
    app.window.show_place("today")
    app.window.today.pause_or_resume()
    until(lambda: not app.life.windows.request.isVisible())
    app.reads("Paused")
    assert said_to(anthropic) == [] and not card.isVisible()
    assert seen == [], "it is over as well, and does not come back for a moment"


def test_quitting_while_somebody_reads(app: App, anthropic: Server) -> None:
    gives_a_key(app, anthropic)
    asks_claude(app)
    app.goes()
    assert said_to(anthropic) == [] and not app.life.windows.request.isVisible()


def test_a_question_of_their_own_is_answered_where_it_was_asked(app: App, anthropic: Server) -> None:
    gives_a_key(app, anthropic)
    button(app.window, "Look at one").click()
    app.reads("Choose what may go along.")
    page = page_of(app).request
    note = page.reading.along.note.line
    note.setText("Which test do I run first?")
    note.returnPressed.emit()
    app.reads("Send it once")
    anthropic.replies = [Reply(refused("overloaded_error"), 529)] * 2
    button(app.window, "Send it once").click()
    app.reads("It went, and nothing came of it.")
    app.reads("There is too much to do on the other side just now.")
    button(app.window, "Back").click()
    app.reads("A question of yours")
    assert not app.life.windows._request, "there is no window for what is about no suggestion"


def test_what_went_to_claude_is_not_there_while_others_look_on(app: App, anthropic: Server) -> None:
    """Every word of it can be read on that page, also what was open in the editor."""

    gives_a_key(app, anthropic)
    button(app.window, "Look at one").click()
    page = page_of(app).request
    page.reading.along.note.line.setText("Which test do I run first?")
    page.reading.along.note.line.returnPressed.emit()
    app.reads("Send it once")
    anthropic.replies = [Reply(message())]
    button(app.window, "Send it once").click()
    app.reads(CLAUDE)
    button(app.window, "Back").click()
    app.reads("A question of yours")
    button(app.window, "Read it").click()
    app.reads("Which test do I run first?")
    mac = mac_of(app)
    until(lambda: {name for _, name in mac.parts.today._seen} == {"went"})
    for others in (True, False):
        mac.played.mirrored = others
        assert app.loop is not None
        app.loop.call_soon_threadsafe(mac.parts.today.look_now)
        if others:
            until(lambda: "A question of yours" not in app.words())
            app.reads("Others may see this screen.")
            assert "Which test" not in app.words()
        else:
            app.reads("A question of yours")
    app.window.show_place("today")
    until(lambda: {name for _, name in mac.parts.today._seen} == {"today"})


def test_whoever_comes_back_from_a_request_reads_what_is_the_matter_with_the_key(
    app: App, anthropic: Server
) -> None:
    gives_a_key(app, anthropic)
    button(app.window, "Look at one").click()
    page = page_of(app).request
    page.reading.along.note.line.setText("Which test do I run first?")
    page.reading.along.note.line.returnPressed.emit()
    app.reads("Send it once")
    anthropic.replies = [Reply(refused("billing_error"), 402)]
    button(app.window, "Send it once").click()
    app.reads("It went, and nothing came of it.")
    button(app.window, "Back").click()
    app.reads("The account at Anthropic is at its limit.")
    app.reads("The account behind it has no money left, or has reached a limit of its own.")


# -- "Go ahead" ---------------------------------------------------------------


def test_after_go_ahead_the_card_comes_with_what_claude_wrote(app: App, anthropic: Server) -> None:
    gives_a_key(app, anthropic)
    button(app.window, "Read an example").click()
    app.reads("Claude would get such things, unread.")
    button(app.window, "Go ahead").click()
    app.reads("Claude writes each suggestion.")
    app.reads("You said so today. To Anthropic may go: what Cortex noticed.")
    assert said_to(anthropic) == [], "the example has not gone"
    anthropic.replies = [Reply(message())]
    app.has_an_error_for_long()
    card = card_of(app)
    app.reads(CLAUDE, card)
    assert "Ask Claude" not in app.words(card) and len(said_to(anthropic)) == 1
    app.window.show_place("settings", "claude")
    app.reads("You had not read it.")
    button(app.window, "Take it back").click()
    app.reads("Claude writes when you ask it.")
    until(lambda: mac_of(app).parts.settings.now.claude_ahead is None)
    button(app.window, "Forget it").click()
    passes(0.45)
    button(app.window, "Forget all of it").click()
    app.reads("Nothing went in the last seven days.")
    pump()
