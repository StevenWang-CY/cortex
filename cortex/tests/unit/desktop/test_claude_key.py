"""Taking a key in: only when somebody says so, into the Keychain, and out of the window."""

from __future__ import annotations

import logging
import subprocess
import threading
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.views.claude.key import KeyField, KeyRow
from cortex.apps.desktop_shell.views.claude.keychain import Kept, Keychain
from cortex.apps.desktop_shell.views.claude.model import Provider, provider_of, whose
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.settings.leaf import Told
from cortex.libs.utils import keychain, secrets
from cortex.libs.utils.keychain import State
from cortex.libs.utils.secrets import KeychainSilent, NoKeychain
from cortex.scripts.desktop_scenes.programs import AtOnce
from cortex.services.llm_engine.client import READY
from cortex.tests.support.desktop import place, pump, shown, spoken, until
from cortex.tests.unit.desktop.drawer import FOR_BEDROCK, FROM_ANTHROPIC, Drawer

BEDROCK, DIRECT, VERTEX = (provider_of(name) for name in ("bedrock", "direct", "vertex"))


def field(drawer: Drawer, errands: Errands | None = None) -> tuple[KeyField, list[str]]:
    made = KeyField(drawer, errands or AtOnce(), whose)
    told: list[str] = []
    made.kept.connect(told.append)
    shown(made, width=500)
    return made, told


def paste(made: KeyField, text: str) -> None:
    made.line.line.setFocus()
    QTest.keyClicks(made.line.line, text)


# -- in the window ----------------------------------------------------------


@pytest.mark.parametrize("way", ["Return", "the button"])
def test_a_key_goes_to_the_keychain_and_is_gone_from_the_window(way: str) -> None:
    drawer = Drawer()
    made, told = field(drawer)
    assert not made.button.isEnabled()
    paste(made, f"  {FROM_ANTHROPIC} ")
    assert made.button.isEnabled() and drawer.asked == []
    if way == "Return":
        QTest.keyClick(made.line.line, Qt.Key.Key_Return)
    else:
        QTest.mouseClick(made.button, Qt.MouseButton.LeftButton)
    assert drawer.kept == {"direct": FROM_ANTHROPIC} and told == ["direct"]
    assert made.line.text == "" and not made.button.isEnabled()


def test_a_key_is_kept_for_whom_it_is() -> None:
    """Whoever puts the line there knows that, or can tell by the key."""

    drawer = Drawer("direct")
    made, told = field(drawer)
    paste(made, FOR_BEDROCK)
    made.keep()
    assert drawer.kept == {"direct": "from before", "bedrock": FOR_BEDROCK} and told == ["bedrock"]


def test_whoever_goes_elsewhere_has_agreed_to_nothing() -> None:
    drawer = Drawer()
    made, told = field(drawer)
    paste(made, FROM_ANTHROPIC)
    made.line.line.clearFocus()
    QTest.keyClick(made.window(), Qt.Key.Key_Tab)
    pump()
    made.window().close()
    assert drawer.asked == [] and told == []


def test_the_window_does_not_wait_for_the_keychain() -> None:
    """macOS may ask somebody to unlock it first."""

    drawer = Drawer()
    drawer.gate = threading.Event()
    made, told = field(drawer, Errands())
    paste(made, FROM_ANTHROPIC)
    made.keep()
    made.button.notice()
    assert made.busy and spoken(made.button) == "Key, Keeping it…"
    QTest.keyClicks(made.line.line, "more")
    assert made.line.text == FROM_ANTHROPIC and made.window().focusWidget() is made.line.line
    made.keep()
    drawer.gate.set()
    until(lambda: bool(told))
    assert drawer.asked == ["keep direct"], "a second press keeps nothing twice"
    assert drawer.thread != threading.get_ident() and not made.busy


def test_what_cannot_be_a_key_never_gets_to_the_keychain() -> None:
    drawer = Drawer()
    made, told = field(drawer)
    for pasted in ("ABSK", "sk-ant-admin01-" + "x" * 90, "AKIA" + "X" * 16, "two words"):
        made.line.line.clear()
        paste(made, pasted)
        made.keep()
        assert drawer.asked == [] and told == []
        assert made.line.trouble.text() == made.line.line.whatsThis() != ""


@pytest.mark.parametrize(("why", "says"), [
    ("refused", "The Keychain did not take it. Try again, and allow it if macOS asks."),
    (
        "locked",
        "The Keychain did not take it. Open Keychain Access, unlock “login” there, and try again.",
    ),
    (
        "none",
        "This account of the Mac has no Keychain, so there is nowhere to keep it. Keychain Access can"
        " make one.",
    ),
    (None, "The Keychain did not take it. Try again, and allow it if macOS asks."),
])
def test_if_the_keychain_does_not_take_it_nothing_has_to_be_pasted_again(
    why: Kept | None, says: str
) -> None:
    class Broken(Drawer):
        def keep(self, provider: Provider, key: str) -> Kept:
            raise OSError("no keychain")

    drawer = Drawer() if why else Broken()
    drawer.open, drawer.why = False, why or "refused"
    made, told = field(drawer)
    paste(made, FROM_ANTHROPIC)
    made.keep()
    assert told == [] and made.line.text == FROM_ANTHROPIC and made.button.isEnabled()
    assert made.line.trouble.text() == says


def test_a_key_is_never_shown() -> None:
    made, _ = field(Drawer())
    paste(made, FROM_ANTHROPIC)
    line = made.line.line
    assert line.echoMode() is QLineEdit.EchoMode.Password
    assert FROM_ANTHROPIC not in line.displayText() + line.toolTip() + made.line.toolTip()


# -- the row in Settings ----------------------------------------------------


def row(
    drawer: Drawer, errands: Errands | None = None, provider: Provider = DIRECT
) -> tuple[KeyRow, list[str]]:
    """As its page shows it: whatever happens in the Keychain comes back to the row."""

    made = KeyRow(drawer, errands or AtOnce())
    told: list[str] = []

    def tell(what: str) -> None:
        told.append(what)
        made.show_key(provider, provider.id in drawer.kept, "", "")

    made.kept.connect(lambda through: tell(f"kept {through}"))
    made.removed.connect(lambda through: tell(f"removed {through}"))
    shown(made, width=640, height=300)
    made.show_key(provider, provider.id in drawer.kept, "", "")
    pump()
    return made, told


def test_after_return_the_keyboard_is_at_what_can_be_done_now_and_nothing_is_pressed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The line goes. Whoever presses Return twice is not at the way to remove the key at once."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    made, told = row(Drawer())
    paste(made.field, FROM_ANTHROPIC)
    for _ in range(3):
        QTest.keyClick(made.window().focusWidget(), Qt.Key.Key_Return)
        pump()
    assert told == ["kept direct"] and not made.field.isVisible() and not made.remove.is_open
    at = made.window().focusWidget()
    assert at is made.remove.button and spoken(at) == "Key, Remove it"
    assert ring_of(at).around is at, "somebody who has just typed needs to see where they are"


@pytest.mark.parametrize("by_key", [True, False])
def test_whoever_has_pressed_keep_it_goes_on_as_they_have_come(by_key: bool) -> None:
    made, _ = row(Drawer())
    paste(made.field, FROM_ANTHROPIC)
    if by_key:
        made.field.button.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(made.field.button, Qt.Key.Key_Return)
    else:
        QTest.mouseClick(made.field.button, Qt.MouseButton.LeftButton)
    pump()
    remove = made.remove.button
    assert made.window().focusWidget() is remove and (ring_of(remove).around is remove) is by_key


def test_a_key_that_turns_up_takes_the_keyboard_from_nobody() -> None:
    made, elsewhere = KeyRow(Drawer(), AtOnce()), QLineEdit()
    window = shown(elsewhere, made, width=640, height=300)
    elsewhere.setFocus()
    for there in (False, True, True):
        made.show_key(DIRECT, there, "", "")
        pump()
        assert window.focusWidget() is elsewhere


def test_the_line_takes_only_the_key_of_whom_claude_goes_through() -> None:
    drawer = Drawer()
    made, told = row(drawer, provider=BEDROCK)
    paste(made.field, FROM_ANTHROPIC)
    made.field.keep()
    assert drawer.asked == [] and told == []
    assert made.field.line.trouble.text() == (
        "This key is from Anthropic. Here goes one from Amazon Bedrock."
    )
    made.field.line.line.clear()
    paste(made.field, FOR_BEDROCK)
    made.field.keep()
    assert drawer.kept == {"bedrock": FOR_BEDROCK} and told == ["kept bedrock"]


@pytest.mark.parametrize("answer", ["auth_error", "workspace_missing"])
def test_whoever_pastes_another_one_is_left_alone_by_the_news(answer: str) -> None:
    """The key is there and nobody takes it. The line stays until there is another one."""

    made, _ = row(Drawer("direct"))
    made.show_key(DIRECT, True, READY, answer)
    pump()
    assert made.field.isVisible() and made.remove.isVisible()
    paste(made.field, "sk-ant")
    made.show_key(DIRECT, True, READY, answer)
    pump()
    assert made.window().focusWidget() is made.field.line.line and made.field.line.text == "sk-ant"


@pytest.mark.parametrize(("there", "answer"), [(False, ""), (True, "auth_error")])
def test_the_line_for_a_key_goes_from_edge_to_edge(there: bool, answer: str) -> None:
    """Also where there is something to remove beside the words above it."""

    made, _ = row(Drawer("direct"))
    made.show_key(DIRECT, there, READY, answer)
    pump()
    assert made.remove.isVisible() is there
    line, button = place(made.field, made), place(made.field.button, made)
    assert (line.left(), line.right(), button.right()) == (0, made.width() - 1, made.width() - 1)


def test_the_row_looks_like_every_other_with_words_under_its_title() -> None:
    made, other = KeyRow(Drawer("direct"), AtOnce()), Told("Limit", "In any 24 hours.", Ask("$5", "", []))
    shown(made, other, width=640, height=300)
    made.show_key(DIRECT, True, "", "")
    pump()
    assert place(made.row.title, made).topLeft() == place(other.title, other).topLeft()
    assert place(made.row.help, made).topLeft() == place(other.help, other).topLeft()
    assert made.height() == other.height()


@pytest.mark.parametrize("provider", [DIRECT, BEDROCK], ids=lambda provider: provider.id)
def test_a_key_goes_only_after_somebody_has_said_so_twice(provider: Provider) -> None:
    drawer = Drawer("direct", "bedrock")
    made, told = row(drawer, provider=provider)
    QTest.mouseClick(made.remove.button, Qt.MouseButton.LeftButton)
    assert drawer.asked == [] and told == []
    assert [spoken(one) for one in made.remove.choices] == ["Remove the key", "Never mind"]
    assert made.remove.choices[0].kind == "stop"
    assert made.window().focusWidget() is made.remove.choices[1], "a quick Return keeps it"
    assert made.row.help.text() == (
        f"Claude is switched off with it. {provider.name} does not show you the same key a second time."
    )
    made.remove.choices[1].click()
    assert drawer.asked == [] and made.row.help.text().startswith("There is one in the Keychain.")
    made.remove.open()
    made.remove.choices[0].click()
    assert drawer.asked == [f"forget {provider.id}"] and told == [f"removed {provider.id}"]
    assert made.field.isVisible() and len(drawer.kept) == 1, "the other one stays"


def test_when_the_way_to_remove_it_goes_the_keyboard_is_not_at_what_comes_next() -> None:
    """Somebody has deleted the key in Keychain Access, or goes by a sign-in from here on."""

    for provider, there in ((DIRECT, False), (VERTEX, None)):
        made, _ = row(Drawer("direct"))
        made.remove.button.setFocus(Qt.FocusReason.TabFocusReason)
        made.show_key(provider, there, "", "")
        pump()
        assert not made.remove.isVisible() and made.window().focusWidget() is made.row.title


@pytest.mark.parametrize("broken", [False, True])
def test_a_keychain_that_does_not_let_go_of_it_leads_to_where_it_can_be_deleted(broken: bool) -> None:
    class Broken(Drawer):
        def forget(self, provider: Provider) -> bool:
            raise OSError("no keychain")

    drawer = Broken("direct") if broken else Drawer("direct")
    drawer.open = False
    made, told = row(drawer)
    made.remove.open()
    made.remove.choices[0].click()
    assert told == [] and made.remove.isVisible() and not made.remove.button.busy
    assert made.row.trouble.text() == (
        "The Keychain did not let go of it. Open Keychain Access and delete it there."
    )
    made.remove.open()
    drawer.open = True
    if not broken:
        made.remove.choices[0].click()
        assert told == ["removed direct"] and made.row.trouble.text() == ""


def test_while_the_keychain_is_at_it_the_same_cannot_be_asked_again() -> None:
    drawer = Drawer("direct")
    drawer.gate = threading.Event()
    made, told = row(drawer, Errands())
    made.remove.open()
    made.remove.choices[0].click()
    made.remove.button.notice()
    assert made.remove.button.busy and spoken(made.remove.button) == "Key, Removing it…"
    made.remove.button.click()
    assert not made.remove.is_open
    drawer.gate.set()
    until(lambda: bool(told))
    assert told == ["removed direct"] and not made.remove.button.busy


# -- in the Keychain --------------------------------------------------------
#
# The one of this Mac is asked nothing here: whoever would ask it is replaced first.

PLACES = pytest.mark.parametrize(("provider", "service", "account"), [
    (DIRECT, "cortex.anthropic", "api_key"), (BEDROCK, "cortex.bedrock", "bearer_token"),
])


@pytest.fixture(autouse=True)
def asked(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """What it would have been asked to keep, or to forget."""

    asked: list[tuple[Any, ...]] = []

    def note(what: str) -> Any:
        return lambda *names, within: asked.append((what, *names, within))

    monkeypatch.setattr(secrets, "keep", note("keep"))
    monkeypatch.setattr(secrets, "forget", note("forget"))
    return asked


@PLACES
def test_a_key_is_kept_and_forgotten_where_cortex_looks_for_it(
    asked: list[tuple[Any, ...]], provider: Provider, service: str, account: str
) -> None:
    assert Keychain().keep(provider, "a key") == "kept" and Keychain().forget(provider)
    assert [entry[:-1] for entry in asked] == [
        ("keep", service, account, "a key"), ("forget", service, account)
    ]
    assert all(30 <= within <= 120 for *_, within in asked), "somebody may have to type a password first"


@pytest.mark.parametrize(("why", "stands", "became"), [
    (KeychainSilent("no answer"), "locked", "locked"),
    (KeychainSilent("no answer"), "open", "refused"),
    (NoKeychain("there is none"), "none", "none"),
])
def test_a_keychain_that_does_not_answer_has_neither_taken_it_nor_let_go_of_it(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, why: KeychainSilent,
    stands: State, became: Kept,
) -> None:
    def silent(*_: Any, within: float) -> None:
        raise why

    monkeypatch.setattr(secrets, "keep", silent)
    monkeypatch.setattr(secrets, "forget", silent)
    monkeypatch.setattr(keychain, "state", lambda: stands)
    with caplog.at_level(logging.DEBUG):
        assert Keychain().keep(DIRECT, FROM_ANTHROPIC) == became
        assert not Keychain().forget(DIRECT)
    assert len(caplog.records) == 2 and FROM_ANTHROPIC not in caplog.text


@pytest.fixture
def security(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """What the tool of macOS would have been asked. The first entry is what it answers."""

    ran: list[Any] = [0]

    def run(command: list[str], **how: Any) -> SimpleNamespace:
        assert 30 <= how["timeout"] <= 120
        assert how["capture_output"] and not how["check"], "it prints nothing, and its answer is a number"
        if isinstance(ran[0], Exception):
            raise ran[0]
        ran.append(command)
        return SimpleNamespace(returncode=ran[0])

    monkeypatch.setattr(subprocess, "run", run)
    return ran


@PLACES
@pytest.mark.parametrize(("code", "there"), [(0, True), (44, False), (36, False)])
def test_whether_there_is_one_can_be_asked_without_seeing_it(
    security: list[Any], provider: Provider, service: str, account: str, code: int, there: bool
) -> None:
    security[0] = code
    assert Keychain().there(provider) is there
    assert security[1:] == [
        ["/usr/bin/security", "find-generic-password", "-s", service, "-a", account]
    ], "with -w or -g it would print the key, and macOS would ask for a password"


def test_if_nobody_answers_there_is_none(security: list[Any], caplog: pytest.LogCaptureFixture) -> None:
    security[0] = subprocess.TimeoutExpired(["security", "-s", "a name"], 60)
    with caplog.at_level(logging.DEBUG):
        assert not Keychain().there(DIRECT)
    assert "a name" not in caplog.text
