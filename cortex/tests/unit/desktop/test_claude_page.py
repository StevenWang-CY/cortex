"""The page "Claude": what holds, what it costs, the key, and one request from here to the end."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable
from itertools import pairwise
from typing import Any, cast

import pytest
import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.application.clock import FakeClock
from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.model import NO_KEY, ON, READY, TERMS
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig
from cortex.libs.llm.providers import PROVIDERS, Provider
from cortex.libs.schemas import realtime
from cortex.libs.schemas.settings import Chosen, SettingsAct
from cortex.libs.utils import secrets
from cortex.scripts.desktop_scenes.claude import CHOSEN, answer, preview
from cortex.scripts.desktop_scenes.programs import AtOnce
from cortex.services.claude import Claude
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    chain,
    parts,
    place,
    pump,
    shown,
    until,
)
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.at_rest import assert_at_rest_for_a_while
from cortex.tests.unit.desktop.drawer import FOR_BEDROCK, FROM_ANTHROPIC, Drawer
from cortex.tests.unit.desktop.listening import everything_read_out

IT_IS_THERE = "There is one in the Keychain. Whether it is good shows with the first request."


class Desk:
    """The page, its settings, a Keychain, and somebody who writes down what it asks."""

    def __init__(
        self, drawer: Drawer | None = None, *, running: bool = True, errands: Errands | None = None,
        size: tuple[int, int] = (660, 640), **settings: Any,
    ) -> None:
        self.sent: list[dict[str, Any]] = []
        self.asked: list[str] = []
        self.said: list[tuple[Any, ...]] = []
        self.drawer = drawer or Drawer()
        self.store = Store(send=self.sent.append)
        holds = {"claude": True, "claude_through": "direct", "dollars_a_day": 1.5, **settings}
        self.store.hear({"settings": holds})
        if not running:
            self.store.lose()
        self.page = ClaudePage(
            self.store, self.drawer, {"may_go_to_claude": json.dumps(CHOSEN)},
            errands=errands or AtOnce(),
        )
        self.page.readiness_wanted.connect(lambda way: self.asked.append(f"ready? {way}"))
        self.page.cost_wanted.connect(lambda: self.asked.append("cost?"))
        self.page.key_changed.connect(lambda: self.asked.append("the key changed"))
        self.page.preview_requested.connect(lambda _: self.said.append(("prepare",)))
        self.page.confirmation_requested.connect(lambda *what: self.said.append(("send", *what)))
        self.page.cancellation_requested.connect(lambda name: self.said.append(("give back", name)))
        self.window = AppWindow("Test", size, (1, 1))
        Column(self.window).put(self.page, takes_the_rest=True)
        self.window.resize(*size)
        self.window.show()
        self.window.activateWindow()
        pump()

    # -- what somebody sees and does ------------------------------------------

    @property
    def words(self) -> list[str]:
        return [one.words for one in read(self.window)]

    def buttons(self) -> list[str]:
        return [part.words for part in parts(self.window) if isinstance(part, Button)]

    def press(self, words: str) -> None:
        pump()
        [found] = [part for part in parts(self.window) if isinstance(part, Button) and part.words == words]
        QTest.mouseClick(found, Qt.MouseButton.LeftButton)
        pump()

    def ready(self, ok: bool = True, why_not: str = "") -> None:
        self.page.apply_readiness(self.store.value("claude_through"), ok, why_not)
        pump()

    def come_back(self) -> None:
        """From the window of another program."""

        elsewhere = shown(QWidget())
        self.window.activateWindow()
        pump()
        elsewhere.close()
        self.window.activateWindow()
        pump()


# -- off and on -------------------------------------------------------------


def test_while_it_is_off_there_is_one_switch_and_nothing_is_asked() -> None:
    desk = Desk(claude=False)
    assert desk.words[0] == "Cortex writes by itself."
    assert desk.buttons() == [] and not desk.page.switch.isChecked()
    desk.come_back()
    assert desk.asked == [], "neither a key nor what was spent matters to anybody"


def test_switching_it_on_agrees_to_the_terms_first() -> None:
    """Without them Cortex does not take the switch."""

    desk = Desk(claude=False)
    QTest.mouseClick(desk.page.switch, Qt.MouseButton.LeftButton)
    assert desk.sent == [{"change": {"claude_terms": TERMS}}, {"change": {"claude": True}}]
    assert desk.asked == ["ready? direct", "cost?"], "there may be a key from another day"
    pump()
    assert {"Anthropic", "$1.50"} <= set(desk.buttons())


def test_switching_it_off_takes_back_nothing_else() -> None:
    desk = Desk()
    QTest.mouseClick(desk.page.switch, Qt.MouseButton.LeftButton)
    assert desk.sent == [{"change": {"claude": False}}]
    assert desk.words[0] == "Cortex writes by itself."


def test_if_cortex_refuses_it_the_page_says_why_and_it_is_off() -> None:
    desk = Desk(claude=False)
    QTest.mouseClick(desk.page.switch, Qt.MouseButton.LeftButton)
    desk.store.hear({"settings": {"claude": False}, "refused": {"claude": "The terms have changed."}})
    pump()
    assert not desk.page.switch.isChecked() and "The terms have changed." in desk.words


# -- whether there is a key -------------------------------------------------


def test_how_things_stand_is_asked_each_time_somebody_comes_or_comes_back() -> None:
    desk = Desk()
    assert desk.asked == ["ready? direct", "cost?"]
    desk.window.close()
    desk.window.show()
    pump()
    assert desk.asked == ["ready? direct", "cost?"] * 2
    desk.asked.clear()
    desk.come_back()
    assert desk.asked[:2] == ["ready? direct", "cost?"]


@pytest.mark.parametrize(("there", "running", "ready", "line", "key", "asks_for_one"), [
    (False, True, None, "Claude is switched on.", "From the Claude Console, under “API keys”.", True),
    (False, True, False, "Claude needs a key.", "From the Claude Console, under “API keys”.", True),
    (False, True, True, "Claude writes when you ask it.", "Cortex has found one where it was started.", True),
    (False, False, None, "Claude is switched on.", "From the Claude Console, under “API keys”.", True),
    (True, True, None, "Claude is switched on.", IT_IS_THERE, False),
    (True, True, True, "Claude writes when you ask it.", IT_IS_THERE, False),
    (True, True, False, "Cortex can’t get at the key.", "There is one in the Keychain, but Cortex can’t get at it.", False),
    (True, False, None, "Claude is switched on.", IT_IS_THERE, False),
])
def test_a_key_that_is_in_the_keychain_is_never_asked_for(
    there: bool, running: bool, ready: bool | None, line: str, key: str, asks_for_one: bool
) -> None:
    """Whether or not Cortex runs, answers, or gets at it. This Mac knows by itself."""

    desk = Desk(Drawer(*["direct"] * there), running=running)
    if ready is not None:
        desk.ready(ready, "" if ready else "credentials_missing")
    assert desk.words[0] == line
    assert desk.page.key.row.help.text().startswith(key)
    assert desk.page.key.field.isVisible() is asks_for_one and ("Remove it" in desk.buttons()) is there
    assert_nothing_clipped(desk.window)


@pytest.mark.parametrize("why_not", ["external_context_disabled", "another provider is chosen", ""])
def test_only_a_missing_key_is_called_one(why_not: str) -> None:
    desk = Desk()
    desk.ready(False, why_not)
    assert desk.words[0] == "Claude is switched on."


def test_whoever_has_named_a_project_meanwhile_comes_back_to_a_cortex_that_looks() -> None:
    desk = Desk(claude_through="vertex")
    desk.ready(False, "project_missing")
    assert desk.words[0] == "Claude needs a project at Google." and "Look at one" not in desk.buttons()
    assert "Google asks which project pays." in desk.page.key.row.help.text()
    desk.asked.clear()
    desk.come_back()
    assert desk.asked[0] == "ready? vertex"
    assert_nothing_clipped(desk.window)


@pytest.mark.parametrize("there", [True, False])
def test_a_locked_keychain_is_asked_again_only_by_a_press(there: bool) -> None:
    """macOS asks for a password then, in a window of its own. Whoever closes that one comes back
    to this page, and without this would find the next one in front of it."""

    desk = Desk(Drawer(*["direct"] * there))
    desk.ready(False, "keychain_silent")
    assert desk.words[0] == "Cortex can’t get at the key." and "Look at one" not in desk.buttons()
    assert ("There is one in the Keychain" in desk.page.key.row.help.text()) is there
    assert_nothing_clipped(desk.window)
    desk.asked.clear()
    for _ in range(3):
        desk.come_back()
    assert desk.asked == []
    desk.press("Try again")
    assert desk.asked == ["ready? direct", "cost?"]
    assert desk.words[0] == "Claude is switched on.", "nobody knows until there is an answer"
    desk.ready()
    assert desk.words[0] == "Claude writes when you ask it." and "Try again" not in desk.buttons()


def test_whoever_comes_back_from_the_keychain_sees_what_is_in_it_now() -> None:
    desk = Desk(Drawer("direct"))
    desk.ready(False, "credentials_missing")
    assert "Cortex can’t get at the key." in desk.words
    desk.asked.clear()
    desk.come_back()
    assert desk.asked[:2] == ["ready? direct", "cost?"], "nobody is asked about a key that is not new"
    desk.drawer.kept.clear()
    desk.come_back()
    assert desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()


def test_a_keychain_that_cannot_be_asked_has_no_key() -> None:
    class Broken(Drawer):
        def there(self, provider: Provider) -> bool:
            raise OSError("no keychain")

    desk = Desk(Broken("direct"))
    assert desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()


def test_what_has_changed_is_read_out(monkeypatch: pytest.MonkeyPatch) -> None:
    desk = Desk()
    heard = everything_read_out(monkeypatch)
    desk.ready(False, "credentials_missing")
    desk.ready(False, "credentials_missing")
    assert heard == ["Claude needs a key."]


def test_what_somebody_is_typing_stays_when_they_come_back() -> None:
    desk = Desk()
    desk.page.key.field.line.line.setFocus()
    QTest.keyClicks(desk.page.key.field.line.line, FROM_ANTHROPIC[:20])
    desk.come_back()
    assert desk.page.key.field.line.text == FROM_ANTHROPIC[:20]


# -- keeping it, and taking it away -----------------------------------------


def test_a_key_is_kept_and_can_be_taken_away_again() -> None:
    desk = Desk()
    desk.ready(False, "credentials_missing")
    desk.asked.clear()
    desk.page.key.field.line.line.setText(FROM_ANTHROPIC)
    desk.press("Keep it")
    assert desk.drawer.kept == {"direct": FROM_ANTHROPIC} and desk.asked == ["the key changed", "ready? direct", "cost?"]
    assert desk.words[0] == "Claude writes when you ask it." and IT_IS_THERE in desk.words
    desk.press("Remove it")
    assert desk.drawer.kept, "that was only the question"
    desk.press("Remove the key")
    assert not desk.drawer.kept and desk.asked[-1] == "the key changed"
    assert desk.sent == [{"change": {"claude": False}}], "Cortex may still remember it"
    assert desk.words[0] == "Cortex writes by itself."


def test_each_provider_has_a_key_of_its_own() -> None:
    """Whoever goes to and fro between two of them pastes neither of them twice."""

    desk = Desk(Drawer("direct"))
    desk.press("Anthropic")
    desk.press("Amazon Bedrock")
    assert desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()
    assert "From your Amazon account. It stays in the Keychain of this Mac." in desk.words
    desk.page.key.field.line.line.setText(FOR_BEDROCK)
    desk.press("Keep it")
    assert desk.drawer.kept == {"direct": "from before", "bedrock": FOR_BEDROCK}
    desk.press("Amazon Bedrock")
    desk.press("Anthropic")
    assert IT_IS_THERE in desk.words and not desk.page.key.field.isVisible()
    desk.press("Remove it")
    desk.press("Remove the key")
    assert desk.drawer.kept == {"bedrock": FOR_BEDROCK} and not desk.store.now.claude


def test_what_the_keychain_says_too_late_about_another_provider_counts_for_nothing() -> None:
    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    desk.store.change("claude_through", "bedrock")
    slowly.out.reverse()
    slowly.come_back()
    assert desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()


def test_what_was_known_about_one_key_says_nothing_about_another() -> None:
    """Somebody chooses another provider, and the Keychain takes its time."""

    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    slowly.come_back()
    assert "Remove it" in desk.buttons()
    desk.store.change("claude_through", "bedrock")
    pump()
    assert "Remove it" not in desk.buttons() and not desk.page.key.field.isVisible()
    slowly.come_back()
    assert desk.page.key.field.isVisible()


def test_a_key_that_gets_there_late_makes_nobody_else_ready() -> None:
    """macOS has asked for a password, and meanwhile somebody has chosen another provider."""

    slowly = Slowly()
    desk = Desk(errands=slowly)
    slowly.come_back()
    desk.page.key.field.line.line.setText(FROM_ANTHROPIC)
    desk.press("Keep it")
    desk.store.change("claude_through", "bedrock")
    slowly.come_back()
    assert desk.drawer.kept == {"direct": FROM_ANTHROPIC}
    assert desk.words[0] == "Claude is switched on.", "whether Amazon has one nobody knows yet"
    assert desk.page.key.field.isVisible() and not desk.page.key.field.button.busy


def test_nothing_is_said_about_a_key_before_somebody_has_looked() -> None:
    """Cortex can be quicker than the Keychain. What it has may then well be the one in there."""

    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    desk.ready()
    assert not desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()
    assert desk.page.key.row.help.text().startswith("From the Claude Console")
    slowly.come_back()
    assert IT_IS_THERE in desk.words and "Remove it" in desk.buttons()


def test_what_anthropic_says_to_a_new_key_stands_where_it_was_pasted() -> None:
    desk = Desk(Drawer("bedrock"))
    desk.ready(False, "credentials_missing")
    assert "Cortex then asks Anthropic once whether it works." in " ".join(desk.words), "before the press"
    desk.page.key.field.line.line.setText(FROM_ANTHROPIC)
    desk.press("Keep it")
    desk.page.apply_readiness("direct", True, "", "works")
    pump()
    assert "There is one in the Keychain, and it works." in desk.words
    desk.ready()
    assert "There is one in the Keychain, and it works." in desk.words, "that is no other answer"
    desk.store.change("claude_through", "bedrock")
    pump()
    assert IT_IS_THERE in desk.words, "nobody has said anything about this one"


def test_a_key_that_nobody_takes_can_be_replaced_at_once() -> None:
    """Without taking it away first, which would switch Claude off."""

    desk = Desk()
    desk.page.key.field.line.line.setText(FROM_ANTHROPIC)
    desk.press("Keep it")
    desk.page.apply_readiness("direct", True, "", "refused")
    pump()
    assert desk.words[0] == "Anthropic does not take the key." and "Look at one" not in desk.buttons()
    assert "Paste another one here." in " ".join(desk.words) and "Remove it" in desk.buttons()
    assert_nothing_clipped(desk.window)
    another = FROM_ANTHROPIC.replace("x1", "y2")
    desk.page.key.field.line.line.setText(another)
    desk.press("Keep it")
    assert desk.drawer.kept == {"direct": another} and desk.store.now.claude
    assert desk.words[0] == "Claude writes when you ask it." and not desk.page.key.field.isVisible()


def test_what_was_said_to_a_key_goes_with_it() -> None:
    """Somebody has deleted it in Keychain Access."""

    desk = Desk(Drawer("direct"))
    desk.page.apply_readiness("direct", True, "", "refused")
    assert desk.words[0] == "Anthropic does not take the key."
    desk.drawer.kept.clear()
    desk.come_back()
    desk.ready()
    assert desk.words[0] == "Claude writes when you ask it.", "with one from where it was started"


def test_after_it_is_gone_the_keyboard_is_at_the_first_line() -> None:
    desk = Desk(Drawer("direct"))
    desk.page.key.remove.button.setFocus(Qt.FocusReason.TabFocusReason)
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Backtab, Qt.Key.Key_Return):
        QTest.keyClick(desk.window.focusWidget(), key)
        pump()
    assert not desk.drawer.kept and desk.window.focusWidget() is desk.page.leaf.first_line
    assert [spoken for spoken in chain(desk.window) if isinstance(spoken, Switch)] == [desk.page.switch]


def test_a_key_that_stays_in_the_keychain_is_not_said_to_be_gone() -> None:
    desk = Desk(Drawer("direct"))
    desk.drawer.open = False
    desk.press("Remove it")
    desk.press("Remove the key")
    assert "The Keychain did not let go of it. Open Keychain Access and delete it there." in desk.words
    assert desk.sent == [] and "Remove it" in desk.buttons()


class Slowly(Errands):
    """Whoever is sent to the Keychain comes back when the test says so."""

    def __init__(self) -> None:
        super().__init__()
        self.out: list[Callable[[], None]] = []

    def run(self, asker: Any, work: Any, then: Any, failed: Any) -> None:
        self.out.append(lambda: then(work()))

    def come_back(self) -> None:
        while self.out:
            self.out.pop(0)()
        pump()


def test_whoever_goes_through_somebody_else_by_now_keeps_claude() -> None:
    """The key is gone, and nobody needs it any more."""

    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    slowly.come_back()
    desk.press("Remove it")
    desk.press("Remove the key")
    desk.store.change("claude_through", "vertex")
    slowly.come_back()
    assert not desk.drawer.kept and desk.store.now.claude
    assert desk.sent == [{"change": {"claude_through": "vertex"}}]


def test_news_about_the_money_does_not_wake_a_button_that_waits() -> None:
    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    slowly.come_back()
    desk.press("Remove it")
    desk.press("Remove the key")
    remove = desk.page.key.remove.button
    assert remove.busy
    desk.page.apply_spent(0.3, 1.5, True)
    desk.ready()
    assert remove.busy and remove.isVisible(), "the Keychain is still at it"
    slowly.come_back()
    assert not remove.busy and desk.sent == [{"change": {"claude": False}}]


def test_a_key_that_somebody_else_keeps_cannot_be_taken_away_here() -> None:
    desk = Desk(Drawer("direct", "bedrock"), claude_through="vertex")
    desk.ready()
    assert "Remove it" not in desk.buttons() and not desk.page.key.field.isVisible()
    said = desk.words
    assert said[said.index("Sign-in") + 1] == "Cortex uses the sign-in that Google’s command line keeps on this Mac."
    assert "Key" not in said
    desk.ready(False, "credentials_missing")
    assert desk.words[0] == "Claude needs a sign-in."
    desk.asked.clear()
    desk.come_back()
    assert desk.asked[:2] == ["ready? vertex", "cost?"], "they may have signed in meanwhile"


def test_an_answer_about_another_service_counts_for_nothing() -> None:
    desk = Desk()
    desk.press("Anthropic")
    desk.press("Google Vertex AI")
    assert desk.sent == [{"change": {"claude_through": "vertex"}}] and "ready? vertex" in desk.asked[-2:]
    desk.page.apply_readiness("direct", True)
    assert desk.page.leaf.first_line.text() == "Claude is switched on."
    desk.page.apply_readiness("vertex", False, "credentials_missing")
    assert desk.page.leaf.first_line.text() == "Claude needs a sign-in."


# -- nobody answers ---------------------------------------------------------


@pytest.mark.parametrize("through", PROVIDERS)
def test_nobody_waits_for_ever(through: str) -> None:
    desk = Desk(Drawer("direct", "bedrock"), claude_through=through)
    waiting = desk.page._answer
    assert waiting.on and waiting._lost.interval() == 15_000
    waiting.lost.emit()
    pump()
    assert "Cortex didn’t answer." in desk.words and "Look at one" in desk.buttons()
    desk.asked.clear()
    desk.press("Try again")
    assert desk.asked[0] == f"ready? {through}" and "Cortex didn’t answer." not in desk.words
    desk.ready()
    assert not waiting.on


@pytest.mark.parametrize("happens", ["it answers after all", "it stops"])
def test_that_nobody_has_answered_is_said_only_as_long_as_it_is_so(happens: str) -> None:
    desk = Desk(Drawer("direct"))
    desk.page._answer.lost.emit()
    pump()
    assert "Cortex didn’t answer." in desk.words
    if happens == "it stops":
        desk.store.lose()
        pump()
    else:
        desk.ready()
    assert "Cortex didn’t answer." not in desk.words


def test_a_cortex_that_is_not_running_is_not_asked() -> None:
    desk = Desk(Drawer("direct"), running=False)
    assert desk.asked == [] and not desk.page._answer.on
    desk.come_back()
    assert desk.asked == []
    desk.store.hear({"settings": {"claude": True}})
    pump()
    assert desk.asked == ["ready? direct", "cost?"], "as soon as it runs"
    desk.store.lose()
    pump()
    assert not desk.page._answer.on and "Cortex didn’t answer." not in desk.words
    desk.asked.clear()
    desk.store.change("dollars_a_day", 5.0)
    assert desk.asked == [], "what still fits it can say when it is there again"


# -- the money --------------------------------------------------------------


def test_the_limit_is_chosen_with_one_press_and_can_be_none() -> None:
    desk = Desk()
    desk.press("$1.50")
    question = next(part for part in parts(desk.window) if isinstance(part, Ask) and part.is_open)
    assert [button.words for button in question.choices] == ["$0.50", "$1.50", "$5", "$20", "None", "Leave it"]
    desk.press("None")
    assert desk.sent == [{"change": {"dollars_a_day": None}}] and "None" in desk.buttons()


def test_what_was_spent_stands_beside_the_limit_and_the_first_line_goes_by_it() -> None:
    desk = Desk()
    desk.ready()
    assert "In any 24 hours." in desk.words
    desk.page.apply_spent(0.42, 1.5, True)
    assert "In any 24 hours. $0.42 was spent." in desk.words
    desk.page.apply_spent(1.44, 1.5, True)
    assert desk.words[0] == "Claude writes when you ask it."
    desk.page.apply_spent(1.44, 1.5, False)
    assert desk.words[0] == "Claude is at its limit.", "before it is reached: one more would not go"
    desk.store.change("dollars_a_day", None)
    assert desk.words[0] == "Claude writes when you ask it."


def test_what_held_for_one_limit_is_not_said_about_another() -> None:
    """Whoever is at the limit and raises it wants to go on, and not to come back later."""

    desk = Desk(Drawer("direct"))
    desk.ready()
    desk.page.apply_spent(1.44, 1.5, False)
    assert desk.words[0] == "Claude is at its limit."
    desk.asked.clear()
    desk.press("$1.50")
    desk.press("$5")
    assert desk.words[0] == "Claude writes when you ask it." and desk.asked == ["cost?"]
    desk.page.apply_spent(1.44, 1.5, False)
    assert desk.words[0] == "Claude writes when you ask it.", "that answer was on its way before"
    desk.page.apply_spent(4.97, 5.0, False)
    assert desk.words[0] == "Claude is at its limit."
    desk.window.close()
    desk.asked.clear()
    desk.store.change("dollars_a_day", 20.0)
    assert desk.asked == [], "nobody is there to see it"


# -- a request --------------------------------------------------------------


def test_a_request_is_made_read_and_sent_on_this_page() -> None:
    desk = Desk(Drawer("direct"))
    desk.ready()
    assert ON == desk.page.leaf.about.text()
    desk.press("Look at one")
    assert desk.said == [("prepare",)] and desk.page.look_at.busy, "the page stays until there is one"
    desk.page.apply_preview(preview())
    pump()
    assert desk.words[0] == "This is what Claude would get." and "Let Claude write" not in desk.words
    desk.press("Change what goes")
    assert desk.words[0] == "Nothing goes yet." and desk.page.request.choosing.switches["noticed"].isChecked()
    desk.asked.clear()
    desk.press("Back")
    assert desk.words[0] == "Claude writes when you ask it."
    assert desk.said[1:] == [("give back", preview()["preview_id"])]
    assert desk.asked == ["ready? direct", "cost?"], "a request may have cost something"


def test_a_request_stands_where_the_page_stood() -> None:
    desk = Desk(Drawer("direct"))
    before = place(desk.page.leaf.first_line, desk.window).topLeft()
    desk.press("Look at one")
    desk.page.apply_preview(preview())
    pump()
    for page in (desk.page.request.reading, desk.page.request.choosing):
        assert place(page.first_line, desk.window).topLeft() == before
        desk.page.request.acts.back.click()
        pump()


def test_whoever_opens_and_leaves_a_request_with_the_keyboard_keeps_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Return twice on "Look at one" does not go on to press what stands there then."""

    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk = Desk(Drawer("direct"))
    desk.page.request.choosing.switches.items()
    for switch in desk.page.request.choosing.switches.values():
        switch.setChecked(False)
    desk.ready()
    desk.page.look_at.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    first = desk.page.request.choosing.switches["noticed"]
    at = desk.window.focusWidget()
    assert at is first and not first.isChecked() and ring_of(at).around is at
    QTest.qWait(450)
    desk.page.request.acts.back.setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    at = desk.window.focusWidget()
    assert at is desk.page.look_at and ring_of(at).around is at and not desk.page.request.is_open


def test_an_error_about_it_reaches_it() -> None:
    desk = Desk(Drawer("direct"))
    desk.press("Look at one")
    desk.page.apply_error({"operation": "preview", "message": "credentials_missing"})
    pump()
    assert "Claude needs a key or a sign-in first." in desk.words


@pytest.mark.parametrize(("happens", "line"), [
    ("Claude is switched off", "Cortex writes by itself."), ("Cortex stops", "Claude is switched on."),
])
def test_nothing_stays_ready_to_be_sent_that_could_not_be_sent(happens: str, line: str) -> None:
    """In another window, or by itself."""

    desk = Desk(Drawer("direct"))
    desk.press("Look at one")
    desk.page.apply_preview(preview())
    pump()
    if happens == "Cortex stops":
        desk.store.lose()
    else:
        desk.store.change("claude", False)
    pump()
    assert desk.words[0] == line and desk.said[-1][0] == "give back"
    assert not {"Look at one", "Send it once"} & set(desk.buttons())


def test_what_was_on_its_way_when_cortex_stopped_is_still_told() -> None:
    desk = Desk(Drawer("direct"))
    desk.press("Look at one")
    desk.page.apply_preview(preview())
    desk.page.request.asking._came -= 1_000
    desk.press("Send it once")
    desk.store.lose()
    pump()
    assert desk.words[0] == "This is on its way to Claude."
    desk.page.apply_error({"operation": "confirm", "message": "The Cortex daemon is not reachable yet."})
    pump()
    assert desk.words[0] == "Cortex can’t tell if it went."


def test_two_pages_that_hear_the_same_do_not_take_each_others_request_away() -> None:
    """Whoever carries the requests tells every window about each of them."""

    one, other = Desk(Drawer("direct")), Desk(Drawer("direct"))
    one.press("Look at one")
    for desk in (one, other):
        desk.page.apply_preview(preview())
    pump()
    assert one.words[0] == "This is what Claude would get." and other.said == []
    one.page.request.asking._came -= 1_000
    one.press("Send it once")
    for desk in (one, other):
        desk.page.apply_confirmation(answer())
    pump()
    assert one.words[0] == "Claude has answered." and other.words[0] == "Claude is switched on."


# -- what Cortex understands ------------------------------------------------


def test_everything_that_is_chosen_here_can_be_chosen() -> None:
    desk = Desk(claude=False)
    QTest.mouseClick(desk.page.switch, Qt.MouseButton.LeftButton)
    for before, after in pairwise(("$1.50", "$0.50", "$5", "$20", "None")):
        desk.press(before)
        desk.press(after)
    for before, after in pairwise(("Anthropic", "Amazon Bedrock", "Google Vertex AI", "Anthropic")):
        desk.press(before)
        desk.press(after)
    assert len(desk.sent) == 9
    for letter in desk.sent:
        Chosen.model_validate(SettingsAct.model_validate(letter).change)


def test_its_answers_are_understood() -> None:
    desk = Desk()
    for ok, error, line in (
        (False, "credentials_missing", "Claude needs a key."),
        (False, "external_context_disabled", "Claude is switched on."),
        (True, None, "Claude writes when you ask it."),
    ):
        said = realtime.TestProviderResult(provider="direct", ok=ok, error=error)
        desk.page.apply_readiness(said.provider, said.ok, said.error or "", said.key or "")
        assert desk.page.leaf.first_line.text() == line
    said = realtime.TestProviderResult(provider="direct", ok=True, error=None, key="refused")
    desk.page.apply_readiness(said.provider, said.ok, said.error or "", said.key or "")
    assert desk.page.leaf.first_line.text() == "Anthropic does not take the key."
    desk.page.apply_readiness("direct", True, "", "works")
    cost = realtime.CostResponse(
        spent_usd=1.44, limit_usd=1.5, one_more_fits=False, provider="direct", model="Claude Sonnet 5.6"
    )
    desk.page.apply_spent(cost.spent_usd, cost.limit_usd, cost.one_more_fits)
    assert desk.page.leaf.first_line.text() == "Claude is at its limit."


async def test_to_be_asked_how_it_stands_is_reason_enough_for_cortex_to_look_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """So the page only asks. That there is a new key it says only of a new one, because then
    whoever it is for hears of it. This is the real one, with a Keychain of its own."""

    kept: dict[str, str] = {}
    monkeypatch.setattr(secrets, "read", lambda service, account, **_: kept.get(service))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    agreed = LLMPrivacyConfig(
        planner_mode="external_redacted", external_context_enabled=True, consent_revision=TERMS
    )
    claude = Claude(
        lambda: LLMConfig(privacy=agreed, use_keychain=True), FakeClock(), cast(Any, None),
        lambda work, name: asyncio.create_task(work, name=name),
    )
    claude.choose()
    assert await claude.state() == NO_KEY
    kept["cortex.anthropic"] = FROM_ANTHROPIC
    assert await claude.state() == READY


# -- size, rest, and the end ------------------------------------------------


def test_in_a_large_window_nothing_runs_away() -> None:
    """440 for a paragraph, 640 for a row with its control, and so for the buttons under it."""

    desk = Desk(Drawer("direct"), size=(1400, 900))
    assert place(desk.page.switch, desk.window).right() <= 640
    desk.press("Look at one")
    desk.page.apply_preview(preview())
    pump()
    request = desk.page.request
    assert request.acts.width() <= 640 and request.reading.words.quoted.width() <= 640
    assert request.reading.about.block.width <= 440


@pytest.mark.parametrize("apply", [
    lambda page: page.apply_readiness("direct", True), lambda page: page.apply_spent(0.1, 1.5, True),
])
def test_the_same_again_moves_nothing(apply: Callable[[ClaudePage], None]) -> None:
    desk = Desk()
    desk.ready()
    apply(desk.page)
    pump(20)
    apply(desk.page)
    assert_at_rest_for_a_while(desk.window)


def test_what_changed_elsewhere_is_shown_here() -> None:
    """In the first run, or in another window."""

    desk = Desk(claude=False)
    desk.store.change("claude", True)
    pump()
    assert desk.page.switch.isChecked() and "Anthropic" in desk.buttons()


def test_a_page_that_is_gone_hears_nothing_more() -> None:
    """Neither a change of the settings nor what the Keychain says when it answers late."""

    gate, answered = threading.Event(), threading.Event()
    errands = Errands()

    class Slow(Drawer):
        def there(self, provider: Provider) -> bool:
            gate.wait(5)
            answered.set()
            return True

    desk = Desk(Slow(), errands=errands)
    shiboken6.delete(desk.window)
    desk.store.change("dollars_a_day", 5.0)
    desk.store.lose()
    gate.set()
    assert answered.wait(5)
    until(lambda: not errands._asked)
