"""The page "Claude": what holds, what it costs, the key, how it is asked, and what went to it."""

from __future__ import annotations

import asyncio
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
from cortex.apps.desktop_shell.views.claude.model import NO_KEY, ON, READY, REGIONS, TERMS
from cortex.apps.desktop_shell.views.claude.went import AT_FIRST
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, WIDEST
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig
from cortex.libs.llm.providers import PROVIDERS, Provider
from cortex.libs.schemas import realtime
from cortex.libs.schemas.settings import Chosen, SettingsAct
from cortex.libs.utils import secrets
from cortex.scripts.desktop_scenes import STOPPED
from cortex.scripts.desktop_scenes.claude import KINDS, of_their_own, went
from cortex.scripts.desktop_scenes.programs import AtOnce
from cortex.scripts.request_contracts import prepared
from cortex.services.claude import Claude
from cortex.services.llm_engine.standing import given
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
NOW = 1_797_949_680_000


class Desk:
    """The page, its settings, a Keychain, and somebody who writes down what it asks."""

    def __init__(
        self, drawer: Drawer | None = None, *, running: bool = True, errands: Errands | None = None,
        size: tuple[int, int] = (660, 640), **settings: Any,
    ) -> None:
        self.sent: list[dict[str, Any]] = []
        self.asked: list[str] = []
        self.said: list[tuple[str, Any]] = []
        self.went: list[bool] = []
        self._rev = 0
        self.drawer = drawer or Drawer()
        self.store = Store(send=self.sent.append)
        self.holds = {
            "claude": True, "claude_through": "direct", "dollars_a_day": 1.5, "claude_kinds": KINDS,
            **settings,
        }
        self.store.hear({"settings": self.holds})
        if not running:
            self.store.lose(STOPPED)
        self.page = ClaudePage(self.store, self.drawer, errands=errands or AtOnce())
        self.page.readiness_wanted.connect(lambda way: self.asked.append(f"ready? {way}"))
        self.page.cost_wanted.connect(lambda: self.asked.append("cost?"))
        self.page.key_changed.connect(lambda: self.asked.append("the key changed"))
        self.page.went_wanted.connect(self.went.append)
        for name in ("wanted", "sent", "agreed", "closed"):
            signal = getattr(self.page.request, name)
            signal.connect(lambda what, name=name: self.said.append((name, what)))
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

    def tell(self, state: str = "shown", name: str = "a", **changed: Any) -> None:
        """A document about a request that somebody has asked for here."""

        self._rev += 1
        self.page.apply_request(of_their_own(state, rev=self._rev, id=f"ctx_{name * 40}", **changed))
        pump()

    def settings(self, *, refused: str = "", trouble: str = "", note: str = "", **settings: Any) -> None:
        """How they are now, as Cortex reports it. The words are about "Go ahead"."""

        self.holds |= settings
        self.store.hear({
            "settings": self.holds, "refused": {"claude_ahead": refused} if refused else {},
            "troubles": {"claude_ahead": trouble} if trouble else {},
            "notes": {"claude_ahead": note} if note else {},
        })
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
    assert desk.went and not any(desk.went), "what went before may"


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


def test_a_key_that_amazon_does_not_take_in_one_region_may_be_for_another() -> None:
    desk = Desk(Drawer("bedrock"), claude_through="bedrock")
    desk.page.apply_readiness("bedrock", True, "", "refused")
    pump()
    assert desk.words[0] == "Amazon Bedrock does not take the key."
    assert "Choose the one where you have made it, or paste another one here." in " ".join(desk.words)
    desk.store.change("bedrock_region", "eu-west-1")
    pump()
    assert desk.words[0] == "Claude is switched on.", "nobody has asked anything with it there"
    desk.page.apply_readiness("bedrock", True)
    assert desk.words[0] == "Claude writes when you ask it." and IT_IS_THERE in desk.words


def test_what_cortex_does_not_know_any_more_is_not_said() -> None:
    """It was started again, and has asked nobody anything with this key since."""

    desk = Desk(Drawer("direct"))
    desk.page.apply_readiness("direct", True, "", "refused")
    assert desk.words[0] == "Anthropic does not take the key."
    desk.page.apply_readiness("direct", True)
    assert desk.words[0] == "Claude writes when you ask it." and IT_IS_THERE in desk.words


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
        desk.store.lose(STOPPED)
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
    desk.store.lose(STOPPED)
    pump()
    assert not desk.page._answer.on and "Cortex didn’t answer." not in desk.words
    desk.asked.clear()
    desk.store.change("dollars_a_day", 5.0)
    assert desk.asked == [], "what still fits it can say when it is there again"


# -- the money --------------------------------------------------------------


def test_whether_there_is_a_key_is_asked_after_cortex_has_heard_that_it_is_on() -> None:
    """Whoever opens Cortex and switches it on at once is faster than the first word about the
    settings. The change waits for that. Asked before, Cortex would say that it is off."""

    desk = Desk(claude=False)
    desk.store.find()
    [switch] = [part for part in parts(desk.window) if isinstance(part, Switch)]
    switch.click()
    assert desk.sent == []
    desk.asked.clear()
    desk.settings()
    assert desk.sent[-1]["change"]["claude"] is True and "ready? direct" in desk.asked


def test_the_limit_is_chosen_with_one_press_and_can_be_none() -> None:
    desk = Desk()
    desk.press("$1.50")
    question = next(part for part in parts(desk.window) if isinstance(part, Ask) and part.is_open)
    assert [button.words for button in question.choices] == ["$0.50", "$1.50", "$5", "$20", "None", "Never mind"]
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
    [(said, letter)] = desk.said
    assert said == "wanted" and desk.page.look_at.busy, "the page stays until there is one"
    assert {name for name, on in letter["selection"].items() if on} == set(KINDS)
    assert not letter["example"] and letter["about"] == ""
    desk.tell()
    assert desk.words[0] == "This is what Claude would get." and "Let Claude write" not in desk.words
    desk.asked.clear()
    desk.went.clear()
    desk.press("Back")
    assert desk.words[0] == "Claude writes when you ask it."
    assert desk.said[1:] == [("closed", f"ctx_{'a' * 40}")]
    assert desk.asked == ["ready? direct", "cost?"], "a request may have cost something"
    assert desk.went and not any(desk.went), "and it may be among what went"


def test_what_somebody_lets_go_along_is_remembered_for_the_next_one() -> None:
    desk = Desk(Drawer("direct"), claude_kinds={})
    desk.ready()
    desk.press("Look at one")
    desk.tell(kinds=(), send="")
    desk.page.request.reading.along.switches["user_goal"].click()
    [letter] = desk.sent
    assert letter["change"]["claude_kinds"]["user_goal"] and not letter["change"]["claude_kinds"]["noticed"]
    Chosen.model_validate(SettingsAct.model_validate(letter).change)
    desk.tell(name="b")
    desk.press("Back")
    desk.press("Look at one")
    assert {name for name, on in desk.said[-1][1]["selection"].items() if on} == {"user_goal"}


def test_a_request_stands_where_the_page_stood() -> None:
    desk = Desk(Drawer("direct"))
    before = place(desk.page.leaf.first_line, desk.window).topLeft()
    desk.press("Look at one")
    desk.tell()
    assert place(desk.page.request.reading.first_line, desk.window).topLeft() == before


@pytest.mark.parametrize("which", ["a request", "an example", "one that somebody agrees to"])
def test_whoever_opens_and_leaves_a_request_with_the_keyboard_keeps_it(
    monkeypatch: pytest.MonkeyPatch, which: str
) -> None:
    """Return twice does not go on to press what stands there then, neither way."""

    desk = Desk(Drawer("direct"))
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk.ready()
    button = desk.page.look_at if which == "a request" else desk.page.ways.example
    button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(button, Qt.Key.Key_Return)
    desk.tell("shown" if which == "a request" else "an example")
    leave = desk.page.request.acts.leave
    at = desk.window.focusWidget()
    assert at is leave and ring_of(at).around is at
    QTest.keyClick(leave, Qt.Key.Key_Return)
    pump()
    assert desk.page.request.is_open
    QTest.qWait(450)
    if which == "one that somebody agrees to":
        desk.page.request.asking._came -= 1_000
        desk.page.request.acts.send.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        desk.settings(claude_ahead=STANDING)
        desk.tell("put away")
        button = desk.page.ways.back
    for _ in range(2):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    at = desk.window.focusWidget()
    assert at is button and ring_of(at).around is at and not desk.page.request.is_open
    assert not button.busy and desk.said[-1][0] in ("closed", "agreed")


def test_why_there_is_none_stands_where_it_would_stand() -> None:
    desk = Desk(Drawer("direct"))
    desk.press("Look at one")
    desk.tell("nothing to read")
    assert "Cortex is paused, so it does not know what is in front of you." in desk.words
    desk.page.request.close_request()
    desk.press("Look at one")
    desk.page.request.apply_silence("Cortex isn’t running on this Mac.", begun=False)
    pump()
    assert "Cortex isn’t running on this Mac." in desk.words


@pytest.mark.parametrize(("happens", "line"), [
    ("Claude is switched off", "Cortex writes by itself."), ("Cortex stops", "Claude is switched on."),
])
def test_nothing_stays_ready_to_be_sent_that_could_not_be_sent(happens: str, line: str) -> None:
    """In another window, or by itself."""

    desk = Desk(Drawer("direct"))
    desk.press("Look at one")
    desk.tell()
    if happens == "Cortex stops":
        desk.store.lose(STOPPED)
    else:
        desk.store.change("claude", False)
    pump()
    assert desk.words[0] == line and desk.said[-1][0] == "closed"
    assert not {"Look at one", "Send it once"} & set(desk.buttons())


def test_what_was_on_its_way_when_cortex_stopped_is_still_told() -> None:
    desk = Desk(Drawer("direct"))
    desk.press("Look at one")
    desk.tell()
    desk.page.request.asking._came -= 1_000
    desk.press("Send it once")
    desk.tell("on its way")
    desk.store.lose(STOPPED)
    pump()
    assert desk.words[0] == "This is on its way to Claude."
    desk.page.request.apply_silence("Cortex didn’t answer. Try again in a moment.")
    pump()
    assert desk.words[0] == "Cortex can’t tell if it went."


def test_two_pages_that_hear_the_same_do_not_take_each_others_request_away() -> None:
    """Whoever carries the requests tells every window about each of them."""

    one, other = Desk(Drawer("direct")), Desk(Drawer("direct"))
    one.press("Look at one")
    for desk in (one, other):
        desk.tell()
    assert one.words[0] == "This is what Claude would get." and other.said == []
    assert other.words[0] == "Claude is switched on."


# -- how it is asked --------------------------------------------------------

STANDING = given(prepared(NOW), at=NOW).model_dump(mode="json")


def test_as_long_as_nobody_has_said_otherwise_each_request_is_shown() -> None:
    desk = Desk(Drawer("direct"))
    desk.ready()
    said = desk.words
    assert said[said.index("Show me each request") + 1] == "now"
    assert "Take it back" not in desk.buttons() and "Read an example" in desk.buttons()
    assert "nothing goes before you send it" in " ".join(said)


@pytest.mark.parametrize("why_not", ["credentials_missing", "keychain_silent"])
def test_what_nobody_could_ask_for_is_not_offered(why_not: str) -> None:
    desk = Desk(Drawer("direct"))
    desk.ready(False, why_not)
    assert not {"Read an example", "Look at one"} & set(desk.buttons())
    assert "How Claude is asked" not in desk.words


def test_go_ahead_is_said_to_an_example_and_to_nothing_else() -> None:
    """There is no switch for it. The way there leads over a request that somebody can read."""

    desk = Desk(Drawer("direct"))
    desk.ready()
    desk.press("Read an example")
    letter = desk.said[-1][1]
    assert letter["example"] and letter["selection"]["noticed"] and desk.page.ways.example.busy
    assert not desk.page.look_at.busy
    desk.tell("an example")
    assert desk.words[0] == "Claude would get such things, unread." and desk.sent == []
    desk.page.request.asking._came -= 1_000
    desk.press("Go ahead")
    assert desk.said[-1] == ("agreed", f"ctx_{'a' * 40}") and desk.sent == [], "Cortex has the example"
    desk.settings(claude_ahead=STANDING, note="You said so today. To Anthropic may go: your goal.")
    desk.tell("put away")
    said = desk.words
    assert said[0] == "Claude writes each suggestion." and "you don’t see the request first" in said[1]
    assert said[said.index("Go ahead") + 1 :][:2] == [
        "now", "You said so today. To Anthropic may go: your goal."
    ]
    assert "Read an example" not in desk.buttons()


def test_it_is_taken_back_with_one_press_and_at_once() -> None:
    desk = Desk(Drawer("direct"), claude_ahead=STANDING)
    desk.ready()
    desk.press("Take it back")
    assert desk.sent == [{"change": {"claude_ahead": None}}]
    Chosen.model_validate(SettingsAct.model_validate(desk.sent[0]).change)
    said = desk.words
    assert said[0] == "Claude writes when you ask it." and "Read an example" in desk.buttons()
    assert said[said.index("Show me each request") + 1] == "now"


@pytest.mark.parametrize("without", ["a key", "Cortex"])
def test_it_can_be_taken_back_also_while_nobody_can_be_asked(without: str) -> None:
    desk = Desk(Drawer("direct"), claude_ahead=STANDING)
    desk.ready(without != "a key", "" if without != "a key" else "credentials_missing")
    if without == "Cortex":
        desk.store.lose(STOPPED)
        pump()
    assert "Take it back" in desk.buttons() and "Look at one" not in desk.buttons()
    desk.press("Take it back")
    assert desk.store.now.claude_ahead is None


def test_that_it_is_over_is_said_where_it_was_given() -> None:
    desk = Desk(Drawer("direct"), claude_ahead=STANDING)
    desk.ready()
    why = "“Go ahead” was for Anthropic. It ended when Amazon Bedrock took its place."
    bar = desk.page.leaf.verticalScrollBar()
    bar.setValue(0)
    desk.settings(claude_ahead=None, trouble=why)
    assert desk.words[0] == "Claude writes when you ask it." and why in desk.words
    assert desk.page.ways.ahead.trouble.text() == why and bar.value() == 0, "it comes by itself"


def test_an_example_that_was_no_longer_there_is_not_agreed_to_and_the_next_one_can_be() -> None:
    desk = Desk(Drawer("direct"))
    desk.ready()
    desk.press("Read an example")
    desk.tell("an example")
    desk.page.request.asking._came -= 1_000
    desk.press("Go ahead")
    desk.settings(refused="The example was no longer there. Read another one")
    assert not desk.page.request.is_open and "The example was no longer there. Read another one." in desk.words
    desk.press("Read an example")
    desk.tell("an example", "b")
    desk.page.apply_spent(0.3, 1.5, True)
    pump()
    assert desk.page.request.is_open, "that was about the one before"
    assert desk.words[0] == "Claude would get such things, unread."


# -- what went to it --------------------------------------------------------


def test_what_went_stands_there_and_can_be_read_word_for_word() -> None:
    desk = Desk(Drawer("direct"))
    desk.ready()
    assert "Nothing went in the last seven days." in desk.words and "Forget it" not in desk.buttons()
    desk.page.apply_went(went("one"))
    pump()
    [row] = went("one").rows
    said = desk.words
    assert "Nothing went in the last seven days." not in said and f"{row.when}. {row.line}" in said
    assert not any("<NOTICED>" in words for words in said), "folded, until somebody wants to read it"
    desk.press("Read it")
    said = " ".join(desk.words)
    for line in (*row.words.split("\n"), row.came, *row.reply.split("\n")):
        assert line.strip() in said, line
    assert_nothing_clipped(desk.window)
    desk.press("Put it away")
    assert "<NOTICED>" not in " ".join(desk.words)


def test_that_reading_it_afterwards_is_less_is_said_there() -> None:
    desk = Desk()
    assert "To read it afterwards is less than to read it before it goes." in " ".join(desk.words)


def test_of_many_only_the_latest_are_there_at_first() -> None:
    desk = Desk(Drawer("direct"))
    desk.page.apply_went(went("a week"))
    pump()
    assert desk.buttons().count("Read it") == AT_FIRST == 5
    desk.press("Show all 7")
    assert desk.buttons().count("Read it") == 7 and "Show all 7" not in desk.buttons()


def test_what_somebody_reads_stays_when_another_one_comes() -> None:
    """They come back to the window, and the page asks what has gone meanwhile."""

    desk = Desk(Drawer("direct"))
    older = went("one")
    desk.page.apply_went(older)
    desk.press("Read it")
    newer = older.rows[0].model_copy(update={"id": "newer"})
    desk.page.apply_went(older.model_copy(update={"rows": (newer, *older.rows)}))
    pump()
    assert desk.buttons().count("Put it away") == desk.buttons().count("Read it") == 1
    assert [entry.row.id for entry in desk.page.went.rows] == ["newer", older.rows[0].id]
    assert "<NOTICED>" in " ".join(desk.words)


def test_it_is_forgotten_only_after_somebody_has_said_so_twice() -> None:
    desk = Desk(Drawer("direct"))
    desk.page.apply_went(went("one"))
    desk.went.clear()
    desk.press("Forget it")
    assert desk.went == []
    desk.press("Never mind")
    assert desk.went == []
    desk.press("Forget it")
    desk.press("Forget all of it")
    assert desk.went == [True]
    desk.page.apply_went(went("nothing went"))
    pump()
    assert "Nothing went in the last seven days." in desk.words and "Forget it" not in desk.buttons()


def test_with_claude_off_what_went_before_is_still_there_to_be_read_and_forgotten() -> None:
    desk = Desk(claude=False)
    assert desk.went == [False] and "What went to Claude" not in desk.words
    desk.page.apply_went(went("one"))
    pump()
    assert "What went to Claude" in desk.words and {"Read it", "Forget it"} <= set(desk.buttons())
    desk.page.apply_went(went("nothing went"))
    pump()
    assert "What went to Claude" not in desk.words


def test_while_others_look_on_nothing_of_it_is_there() -> None:
    desk = Desk(Drawer("direct"))
    desk.page.apply_went(went("one"))
    desk.press("Read it")
    desk.page.apply_went(went("others look on"))
    pump()
    said = " ".join(desk.words)
    assert "Others may see this screen." in said and "<NOTICED>" not in said
    assert "Nothing went" not in said


def test_if_nobody_says_what_went_nobody_claims_that_nothing_did() -> None:
    desk = Desk(Drawer("direct"))
    desk.page.apply_went(None)
    pump()
    said = " ".join(desk.words)
    assert "Cortex doesn’t say what went. Try again in a moment." in said and "Nothing went" not in said
    desk.page.apply_went(went("one"))
    desk.page.apply_went(None)
    pump()
    assert "Read it" in desk.buttons(), "what is known already stays"


# -- through Amazon ---------------------------------------------------------


def test_a_region_is_chosen_where_the_key_is_and_only_for_amazon() -> None:
    desk = Desk(Drawer("bedrock"))
    assert "Region" not in desk.words
    desk.press("Anthropic")
    desk.press("Amazon Bedrock")
    said = desk.words
    assert said.index("Through") < said.index("Region") < said.index("Key") and "Ohio, us-east-2" in said
    desk.ready()
    desk.asked.clear()
    desk.press("Ohio, us-east-2")
    desk.press("Frankfurt, eu-central-1")
    assert desk.sent[-1] == {"change": {"bedrock_region": "eu-central-1"}}
    assert desk.asked[:1] == ["ready? bedrock"], "a key opens one of them"
    for name, region in REGIONS:
        assert Chosen.model_validate({"bedrock_region": region}).bedrock_region in name
    assert_nothing_clipped(desk.window)


def test_a_region_that_was_set_where_cortex_was_started_is_there_by_its_name() -> None:
    desk = Desk(claude_through="bedrock", bedrock_region="ca-central-1")
    assert "ca-central-1" in desk.buttons()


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
        lambda work, name: asyncio.create_task(work, name=name), book=cast(Any, None),
        ahead=cast(Any, None),
    )
    claude.choose()
    assert await claude.state() == NO_KEY
    kept["cortex.anthropic"] = FROM_ANTHROPIC
    assert await claude.state() == READY


# -- size, rest, and the end ------------------------------------------------


def test_in_a_large_window_nothing_runs_away() -> None:
    """440 for a paragraph, 640 for a row with its control, and so for the buttons under it."""

    desk = Desk(Drawer("direct"), size=(1400, 900))
    assert place(desk.page.switch, desk.window).right() <= WIDEST - SIDE
    desk.press("Look at one")
    desk.tell()
    request = desk.page.request
    assert request.acts.width() <= WIDEST and request.reading.words.quoted.width() <= WIDEST - 2 * SIDE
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
    desk.store.lose(STOPPED)
    gate.set()
    assert answered.wait(5)
    until(lambda: not errands._asked)
