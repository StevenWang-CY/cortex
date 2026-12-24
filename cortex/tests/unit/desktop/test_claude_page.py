"""The page "Claude": how it stands with it, the key, what goes to it, and what went."""

from __future__ import annotations

import threading
from collections.abc import Callable
from itertools import pairwise
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.theme.metrics import ROOM
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.model import REGIONS, TERMS
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, WIDEST, Leaf
from cortex.apps.desktop_shell.views.settings.page import PLACES, SettingsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.window import _Head
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import PROVIDERS, Provider
from cortex.libs.schemas.settings import Chosen, SettingsAct
from cortex.libs.schemas.views import RequestAct
from cortex.scripts.desktop_scenes import STOPPED
from cortex.scripts.desktop_scenes.claude import claude_page, request, stands, went
from cortex.scripts.desktop_scenes.programs import AtOnce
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

WANTED, AHEAD = "Claude is asked when you want it.", "Claude is asked beforehand."
STANDING = given(LLMConfig(), code=False, at=1_797_949_680_000).model_dump(mode="json")
NOTE = "You said so today, to an example without the code."


class Desk:
    """The page, its settings, a Keychain, and somebody who writes down what it asks."""

    def __init__(
        self, drawer: Drawer | None = None, *, running: bool = True, errands: Errands | None = None,
        size: tuple[int, int] = (660, 640), **settings: Any,
    ) -> None:
        self.sent: list[dict[str, Any]] = []
        self.asked: list[str] = []
        self.pressed: list[tuple[str, str]] = []
        self.went: list[bool] = []
        self._rev = 0
        self.drawer = drawer or Drawer()
        self.store = Store(send=self.sent.append)
        self.holds = {"claude": True, "claude_through": "direct", "dollars_a_day": 1.5, **settings}
        self.store.hear({"settings": self.holds})
        if not running:
            self.store.lose(STOPPED)
        self.page = ClaudePage(self.store, self.drawer, errands=errands or AtOnce())
        self.page.look_wanted.connect(lambda: self.asked.append("how?"))
        self.page.key_changed.connect(lambda: self.asked.append("the key changed"))
        self.page.went_wanted.connect(self.went.append)
        self.page.request.pressed.connect(self._write_down)
        self.window = AppWindow("Test", size, (1, 1))
        Column(self.window).put(self.page, takes_the_rest=True)
        self.window.resize(*size)
        self.window.show()
        self.window.activateWindow()
        pump()

    def _write_down(self, act: RequestAct) -> None:
        self.pressed.append((act.act, act.id))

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

    def says_go_ahead(self) -> None:
        """They have read the example, and press the button under it."""

        self.page.request.asking._came -= 1_000
        self.press("Go ahead")

    # -- what Cortex says -----------------------------------------------------

    def stands(self, state: str = "asked when it is wanted", **changed: Any) -> None:
        through = {"through": self.store.now.claude_through}
        self.page.apply(stands(state).model_copy(update={**through, **changed}))
        pump()

    def tell(self, state: str = "an example", name: str = "a") -> None:
        """A document about the example that somebody has asked for here."""

        self._rev += 1
        view = request(state)
        ours = {"rev": self._rev, "id": view.id and f"ask_{name * 40}", "about": ""}
        self.page.apply_request(view.model_copy(update=ours))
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
    assert desk.words[:2] == [
        "Cortex writes its suggestions itself.",
        "With a key of yours it can ask Claude about an error or a hard problem.",
    ]  # fmt: skip
    assert desk.buttons() == [] and not desk.page.switch.isChecked()
    desk.come_back()
    assert desk.asked == [], "how it stands matters to nobody"
    assert desk.went and not any(desk.went), "what went before may"


def test_switching_it_on_agrees_to_the_terms_first() -> None:
    """Without them Cortex does not take the switch."""

    desk = Desk(claude=False)
    QTest.mouseClick(desk.page.switch, Qt.MouseButton.LeftButton)
    assert desk.sent == [{"change": {"claude_terms": TERMS}}, {"change": {"claude": True}}]
    assert desk.asked == ["how?"], "there may be a key from another day"
    pump()
    assert {"Anthropic", "$1.50"} <= set(desk.buttons())


def test_switching_it_off_takes_back_nothing_else() -> None:
    desk = Desk()
    QTest.mouseClick(desk.page.switch, Qt.MouseButton.LeftButton)
    assert desk.sent == [{"change": {"claude": False}}]
    assert desk.words[0] == "Cortex writes its suggestions itself."


def test_if_cortex_refuses_it_the_page_says_why_and_it_is_off() -> None:
    desk = Desk(claude=False)
    QTest.mouseClick(desk.page.switch, Qt.MouseButton.LeftButton)
    desk.store.hear({"settings": {"claude": False}, "refused": {"claude": "The terms have changed."}})
    pump()
    assert not desk.page.switch.isChecked() and "The terms have changed." in desk.words


# -- how it stands ----------------------------------------------------------


@pytest.mark.parametrize("state", [
    "asked when it is wanted", "it goes ahead", "the key is not taken for days", "at the limit",
    "no answer since yesterday", "the other Macs are out of reach", "a key for a whole organization",
])  # fmt: skip
def test_the_first_line_is_that_of_cortex(state: str) -> None:
    desk = Desk(Drawer("direct"))
    assert desk.words[0] == "Claude is switched on.", "nobody knows more yet"
    desk.stands(state)
    view = stands(state)
    assert desk.words[:2] == [view.title, view.text] and view.limit in desk.words
    assert_nothing_clipped(desk.window)


def test_how_it_stands_is_asked_each_time_somebody_comes_or_comes_back() -> None:
    desk = Desk()
    assert desk.asked == ["how?"]
    desk.window.close()
    desk.window.show()
    pump()
    assert desk.asked == ["how?"] * 2
    desk.asked.clear()
    desk.come_back()
    assert desk.asked[:1] == ["how?"]


def test_what_is_said_about_another_way_counts_for_nothing() -> None:
    desk = Desk()
    desk.stands()
    desk.press("Anthropic")
    desk.press("Google Vertex AI")
    assert desk.sent == [{"change": {"claude_through": "vertex"}}] and desk.asked == ["how?"] * 2
    assert desk.words[0] == "Claude is switched on."
    desk.page.apply(stands("asked when it is wanted"))
    assert desk.words[0] == "Claude is switched on.", "that was still about Anthropic"
    desk.page.apply(stands("no sign-in"))
    assert desk.words[0] == "Claude needs a sign-in."


def test_what_has_changed_is_read_out(monkeypatch: pytest.MonkeyPatch) -> None:
    desk = Desk()
    heard = everything_read_out(monkeypatch)
    for _ in range(2):
        desk.stands("no key")
    assert heard == ["Claude needs a key."]


@pytest.mark.parametrize("through", PROVIDERS)
def test_nobody_waits_for_ever(through: str) -> None:
    desk = Desk(Drawer("direct", "bedrock"), claude_through=through)
    waiting = desk.page._answer
    assert waiting.on and waiting._lost.interval() == 15_000
    waiting.lost.emit()
    pump()
    assert "Cortex didn’t answer." in desk.words and "Read an example" in desk.buttons()
    desk.asked.clear()
    desk.press("Try again")
    assert desk.asked == ["how?"] and "Cortex didn’t answer." not in desk.words
    desk.stands()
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
        desk.stands()
    assert "Cortex didn’t answer." not in desk.words


def test_a_cortex_that_is_not_running_is_not_asked() -> None:
    desk = Desk(Drawer("direct"), running=False)
    assert desk.asked == [] and not desk.page._answer.on
    desk.come_back()
    assert desk.asked == []
    desk.store.hear({"settings": {"claude": True}})
    pump()
    assert desk.asked == ["how?"], "as soon as it runs"
    desk.stands()
    desk.store.lose(STOPPED)
    pump()
    assert desk.words[0] == "Claude is switched on.", "nobody knows how it stands now"


def test_how_it_stands_is_asked_after_cortex_has_heard_that_it_is_on() -> None:
    """Whoever opens Cortex and switches it on at once is faster than the first word about the
    settings. The change waits for that. Asked before, Cortex would say that it is off."""

    desk = Desk(claude=False)
    desk.store.find()
    [switch] = [part for part in parts(desk.window) if isinstance(part, Switch)]
    switch.click()
    assert desk.sent == []
    desk.asked.clear()
    desk.settings()
    assert desk.sent[-1]["change"]["claude"] is True and "how?" in desk.asked


# -- whether there is a key -------------------------------------------------


@pytest.mark.parametrize(("there", "running", "state", "key", "asks_for_one"), [
    (False, True, "", "From the Claude Console, for a single workspace.", True),
    (False, True, "no key", "From the Claude Console, for a single workspace.", True),
    (False, True, "asked when it is wanted", "Cortex has found one where it was started.", True),
    (False, False, "", "From the Claude Console, for a single workspace.", True),
    (True, True, "", "There is one in the Keychain.", False),
    (True, True, "nobody was asked yet", "There is one in the Keychain.", False),
    (True, True, "asked when it is wanted", "", False),
    (True, True, "no key", "Open Keychain Access, unlock “login” there, and try again.", False),
    (True, False, "", "There is one in the Keychain.", False),
])
def test_a_key_that_is_in_the_keychain_is_never_asked_for(
    there: bool, running: bool, state: str, key: str, asks_for_one: bool
) -> None:
    """Whether or not Cortex runs, answers, or gets at it. This Mac knows by itself."""

    desk = Desk(Drawer(*["direct"] * there), running=running)
    if state:
        desk.stands(state)
    help = desk.page.key.row.help.text()
    assert help.startswith(key) if key else help == ""
    assert desk.page.key.field.isVisible() is asks_for_one and ("Remove it" in desk.buttons()) is there
    assert_nothing_clipped(desk.window)


def test_whoever_has_named_a_project_meanwhile_comes_back_to_a_cortex_that_looks() -> None:
    desk = Desk(claude_through="vertex")
    desk.stands("nobody pays at Google")
    assert desk.words[0] == "Google asks which project pays." and "Read an example" not in desk.buttons()
    assert "set-quota-project" in desk.page.key.row.help.text()
    desk.asked.clear()
    desk.come_back()
    assert desk.asked[0] == "how?"
    assert_nothing_clipped(desk.window)


@pytest.mark.parametrize("there", [True, False])
def test_a_locked_keychain_is_asked_again_only_by_a_press(there: bool) -> None:
    """macOS asks for a password then, in a window of its own. Whoever closes that one comes back
    to this page, and without this would find the next one in front of it."""

    desk = Desk(Drawer(*["direct"] * there))
    desk.stands("a key that cannot be read")
    assert desk.words[0] == "Cortex can’t get at the key." and "Read an example" not in desk.buttons()
    desk.asked.clear()
    for _ in range(3):
        desk.come_back()
    assert desk.asked == []
    desk.press("Try again")
    assert desk.asked == ["how?"]
    assert desk.words[0] == "Claude is switched on.", "nobody knows until there is an answer"
    desk.stands()
    assert desk.words[0] == WANTED and "Try again" not in desk.buttons()


def test_whoever_comes_back_from_the_keychain_sees_what_is_in_it_now() -> None:
    desk = Desk(Drawer("direct"))
    desk.stands("no key")
    desk.asked.clear()
    desk.come_back()
    assert desk.asked[:1] == ["how?"], "nobody is asked about a key that is not new"
    desk.drawer.kept.clear()
    desk.come_back()
    assert desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()


def test_a_keychain_that_cannot_be_asked_has_no_key() -> None:
    class Broken(Drawer):
        def there(self, provider: Provider) -> bool:
            raise OSError("no keychain")

    desk = Desk(Broken("direct"))
    assert desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()


def test_what_somebody_is_typing_stays_when_they_come_back() -> None:
    desk = Desk()
    desk.page.key.field.line.line.setFocus()
    QTest.keyClicks(desk.page.key.field.line.line, FROM_ANTHROPIC[:20])
    desk.come_back()
    assert desk.page.key.field.line.text == FROM_ANTHROPIC[:20]


# -- keeping it, and taking it away -----------------------------------------


def test_a_key_is_kept_and_can_be_taken_away_again() -> None:
    desk = Desk()
    desk.stands("no key")
    desk.asked.clear()
    desk.page.key.field.line.line.setText(FROM_ANTHROPIC)
    desk.press("Keep it")
    assert desk.drawer.kept == {"direct": FROM_ANTHROPIC} and desk.asked == ["the key changed", "how?"]
    assert desk.words[0] == "Claude is switched on." and "There is one in the Keychain." in desk.words
    desk.stands()
    assert desk.words[0] == WANTED
    desk.press("Remove it")
    assert desk.drawer.kept, "that was only the question"
    desk.press("Remove the key")
    assert not desk.drawer.kept and desk.asked[-1] == "the key changed"
    assert desk.sent == [{"change": {"claude": False}}], "Cortex may still remember it"
    assert desk.words[0] == "Cortex writes its suggestions itself."


def test_a_key_that_nobody_takes_can_be_replaced_at_once() -> None:
    """Without taking it away first, which would switch Claude off."""

    desk = Desk(Drawer("direct"))
    desk.stands("the key is not taken")
    assert desk.words[0] == "Anthropic does not take the key." and "Read an example" not in desk.buttons()
    assert "Paste another one here." in desk.words and "Remove it" in desk.buttons()
    assert_nothing_clipped(desk.window)
    desk.page.key.field.line.line.setText(FROM_ANTHROPIC)
    desk.press("Keep it")
    assert desk.drawer.kept == {"direct": FROM_ANTHROPIC} and desk.store.now.claude
    assert desk.words[0] == "Claude is switched on." and not desk.page.key.field.isVisible()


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
    assert not desk.page.key.field.isVisible()
    desk.press("Remove it")
    desk.press("Remove the key")
    assert desk.drawer.kept == {"bedrock": FOR_BEDROCK} and not desk.store.now.claude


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


def test_what_the_keychain_says_too_late_about_another_provider_counts_for_nothing() -> None:
    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    desk.store.change("claude_through", "bedrock")
    slowly.out.reverse()
    slowly.come_back()
    assert desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()


def test_nothing_is_said_about_a_key_before_somebody_has_looked() -> None:
    """Cortex can be quicker than the Keychain. What it has may then well be the one in there. And
    what was known about one says nothing about another."""

    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    desk.stands()
    assert not desk.page.key.field.isVisible() and "Remove it" not in desk.buttons()
    assert desk.page.key.row.help.text().startswith("From the Claude Console")
    slowly.come_back()
    assert "Remove it" in desk.buttons()
    desk.store.change("claude_through", "bedrock")
    pump()
    assert "Remove it" not in desk.buttons() and not desk.page.key.field.isVisible()
    slowly.come_back()
    assert desk.page.key.field.isVisible()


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


def test_news_does_not_wake_a_button_that_waits() -> None:
    slowly = Slowly()
    desk = Desk(Drawer("direct"), errands=slowly)
    slowly.come_back()
    desk.press("Remove it")
    desk.press("Remove the key")
    remove = desk.page.key.remove.button
    assert remove.busy
    desk.stands()
    assert remove.busy and remove.isVisible(), "the Keychain is still at it"
    slowly.come_back()
    assert not remove.busy and desk.sent == [{"change": {"claude": False}}]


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


def test_a_sign_in_that_somebody_else_keeps_cannot_be_taken_away_here() -> None:
    desk = Desk(Drawer("direct", "bedrock"), claude_through="vertex")
    desk.stands()
    assert "Remove it" not in desk.buttons() and not desk.page.key.field.isVisible()
    said = desk.words
    assert said[said.index("Sign-in") + 1] == "Cortex uses the sign-in that Google’s command line keeps on this Mac."
    assert "Key" not in said


# -- through Amazon, and the limit ------------------------------------------


def test_a_region_is_chosen_where_the_key_is_and_only_for_amazon() -> None:
    desk = Desk(Drawer("bedrock"))
    assert "Region" not in desk.words
    desk.press("Anthropic")
    desk.press("Amazon Bedrock")
    said = desk.words
    assert said.index("Through") < said.index("Region") < said.index("Key") and "Ohio, us-east-2" in said
    desk.stands("the key is not taken at Amazon")
    assert "Choose the one where you have made it, or paste another one here." in " ".join(desk.words)
    desk.asked.clear()
    desk.press("Ohio, us-east-2")
    desk.press("Frankfurt, eu-central-1")
    assert desk.sent[-1] == {"change": {"bedrock_region": "eu-central-1"}}
    assert desk.asked == ["how?"] and desk.words[0] == "Claude is switched on.", "a key opens one of them"
    for name, region in REGIONS:
        assert Chosen.model_validate({"bedrock_region": region}).bedrock_region in name
    assert_nothing_clipped(desk.window)


def test_a_region_that_was_set_where_cortex_was_started_is_there_by_its_name() -> None:
    desk = Desk(claude_through="bedrock", bedrock_region="ca-central-1")
    assert "ca-central-1" in desk.buttons()


def test_the_limit_is_chosen_with_one_press_and_can_be_none() -> None:
    desk = Desk()
    desk.press("$1.50")
    question = next(part for part in parts(desk.window) if isinstance(part, Ask) and part.is_open)
    assert [button.words for button in question.choices] == ["$0.50", "$1.50", "$5", "$20", "None", "Never mind"]
    desk.press("None")
    assert desk.sent == [{"change": {"dollars_a_day": None}}] and "None" in desk.buttons()


# -- what goes to it --------------------------------------------------------


def test_once_there_is_a_key_all_of_it_fits_into_the_window() -> None:
    """Nobody scrolls to find out what goes to Claude, or to take it back."""

    class Whole(AppWindow):
        """As large as it opens on a Mac, whatever this screen has."""

        def _room(self) -> QRect:
            return QRect(0, 0, 4_000, 4_000)

    for state in ("asked when it is wanted", "it goes ahead"):
        page = claude_page(state, what_went="a week")
        places = {name: (lambda it=page: it) if name == "claude" else Leaf for name, _ in PLACES}
        settings = SettingsPage(places, page._store)
        settings.open("claude")
        window = Whole("Test", ROOM)
        column = Column(window)
        column.put(_Head())
        column.put(settings, takes_the_rest=True)
        window.resize(*ROOM)
        window.show()
        pump()
        assert window.height() == ROOM[1] and page.leaf.verticalScrollBar().maximum() == 0, state
        said = [one.words for one in read(page.leaf)]
        for row in ("Let Claude write", "Through", "Key", "Limit", "The code in sight",
                    "Show me each request", "Go ahead", "What went in the last seven days"):  # fmt: skip
            assert row in said
        window.close()


def test_the_code_goes_along_only_if_somebody_switches_that_on() -> None:
    desk = Desk(Drawer("direct"))
    desk.stands()
    code = desk.page.what_goes.code.target
    assert isinstance(code, Switch) and not code.isChecked()
    QTest.mouseClick(code, Qt.MouseButton.LeftButton)
    assert desk.sent == [{"change": {"claude_code": True}}]


def test_as_long_as_nobody_has_said_otherwise_each_request_is_shown() -> None:
    desk = Desk(Drawer("direct"))
    desk.stands()
    said = desk.words
    assert said[said.index("Show me each request") + 1] == "now" and said.count("now") == 1
    assert "Show me again" not in desk.buttons() and "Read an example" in desk.buttons()


@pytest.mark.parametrize("state", ["no key", "a key that cannot be read", "the key is not taken"])
def test_what_nobody_could_ask_for_is_not_offered(state: str) -> None:
    desk = Desk(Drawer("direct"))
    desk.stands(state)
    assert "Read an example" not in desk.buttons()
    assert not {"The code in sight", "Show me each request", "Go ahead"} & set(desk.words)


def test_what_went_stands_under_the_heading_like_the_row_that_is_not_there() -> None:
    def under_the_heading(state: str) -> int:
        desk = Desk(Drawer("direct"))
        desk.stands(state)
        goes = desk.page.what_goes
        first = next(row for row in (goes.code, goes.went) if row.isVisible())
        return place(first, desk.window).top() - place(goes.heading, desk.window).bottom()

    assert under_the_heading("no key") == under_the_heading("asked when it is wanted")


def test_go_ahead_is_said_to_an_example_and_to_nothing_else() -> None:
    """There is no switch for it. The way there leads over a request that somebody can read."""

    desk = Desk(Drawer("direct"))
    desk.stands()
    desk.press("Read an example")
    assert desk.pressed == [("show", "")] and desk.page.what_goes.example.busy
    desk.tell()
    assert desk.words[0] == "An example of what Claude would get." and desk.sent == []
    assert "Let Claude write" not in desk.words
    desk.says_go_ahead()
    assert desk.pressed[-1] == ("go ahead", f"ask_{'a' * 40}") and desk.sent == [], "Cortex has the example"
    desk.settings(claude_ahead=STANDING, note=NOTE)
    desk.tell("put away")
    desk.stands("it goes ahead")
    said = desk.words
    assert said[0] == AHEAD
    assert said[said.index("Go ahead") + 1 :][:2] == ["now", NOTE] and said.count("now") == 1


def test_whoever_has_said_it_can_still_read_what_goes() -> None:
    desk = Desk(Drawer("direct"), claude_ahead=STANDING)
    desk.stands("it goes ahead")
    desk.press("Read an example")
    desk.tell()
    desk.press("Back")
    assert desk.words[0] == AHEAD and desk.pressed[-1][0] == "close"
    assert desk.store.now.claude_ahead is not None, "to read one changes nothing"


def test_it_is_taken_back_with_one_press_and_at_once() -> None:
    desk = Desk(Drawer("direct"), claude_ahead=STANDING)
    desk.stands("it goes ahead")
    desk.press("Show me again")
    assert desk.sent == [{"change": {"claude_ahead": None}}]
    Chosen.model_validate(SettingsAct.model_validate(desk.sent[0]).change)
    said = desk.words
    assert said[said.index("Show me each request") + 1] == "now" and "Show me again" not in said


@pytest.mark.parametrize("without", ["a key", "Cortex"])
def test_it_can_be_taken_back_also_while_nobody_can_be_asked(without: str) -> None:
    desk = Desk(Drawer("direct"), claude_ahead=STANDING)
    desk.stands("no key" if without == "a key" else "it goes ahead")
    if without == "Cortex":
        desk.store.lose(STOPPED)
        pump()
    desk.press("Show me again")
    assert desk.store.now.claude_ahead is None


def test_that_it_is_over_is_said_where_it_was_given() -> None:
    desk = Desk(Drawer("direct"), claude_ahead=STANDING)
    desk.stands("it goes ahead")
    why = "“Go ahead” was for Anthropic. It ended when you chose Amazon Bedrock."
    bar = desk.page.leaf.verticalScrollBar()
    bar.setValue(0)
    desk.settings(claude_ahead=None, trouble=why)
    assert why in desk.words
    assert desk.page.what_goes.ahead.trouble.text() == why and bar.value() == 0, "it comes by itself"


def test_an_example_that_was_no_longer_there_is_not_agreed_to_and_the_next_one_can_be() -> None:
    desk = Desk(Drawer("direct"))
    desk.stands()
    desk.press("Read an example")
    desk.tell()
    desk.says_go_ahead()
    desk.settings(refused="The example was no longer there. Read another one")
    assert not desk.page.request.is_open and "The example was no longer there. Read another one." in desk.words
    desk.press("Read an example")
    desk.tell("an example", "b")
    desk.stands()
    assert desk.page.request.is_open, "that was about the one before"


@pytest.mark.parametrize("goes", ["back", "ahead"])
def test_whoever_reads_an_example_with_the_keyboard_keeps_it(
    monkeypatch: pytest.MonkeyPatch, goes: str
) -> None:
    """Return twice does not go on to press what stands there then, neither way."""

    desk = Desk(Drawer("direct"))
    monkeypatch.setattr(Ask, "JUST_NOW", 0.4)
    desk.stands()
    button, request = desk.page.what_goes.example, desk.page.request
    before = place(desk.page.leaf.first_line, desk.window).topLeft()
    button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(button, Qt.Key.Key_Return)
    desk.tell()
    assert place(request.reading.first_line, desk.window).topLeft() == before, "it stands where the page stood"
    at = desk.window.focusWidget()
    assert at is request.leave and ring_of(at).around is at
    QTest.keyClick(at, Qt.Key.Key_Return)
    pump()
    assert request.is_open
    QTest.qWait(450)
    if goes == "ahead":
        request.asking._came -= 1_000
        request.send.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        desk.settings(claude_ahead=STANDING)
        desk.tell("put away")
    for _ in range(2):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    at = desk.window.focusWidget()
    assert at is button and ring_of(at).around is at and not request.is_open
    assert not button.busy and desk.pressed[-1][0] == ("close" if goes == "back" else "go ahead")


@pytest.mark.parametrize(("happens", "line"), [
    ("Claude is switched off", "Cortex writes its suggestions itself."), ("Cortex stops", "Claude is switched on."),
])
def test_nothing_stays_there_to_be_agreed_to_that_could_not_be(happens: str, line: str) -> None:
    """In another window, or by itself."""

    desk = Desk(Drawer("direct"))
    desk.press("Read an example")
    desk.tell()
    if happens == "Cortex stops":
        desk.store.lose(STOPPED)
    else:
        desk.store.change("claude", False)
    pump()
    assert desk.words[0] == line and desk.pressed[-1][0] == "close"
    assert "Go ahead" not in desk.buttons()


# -- what went to it --------------------------------------------------------


def test_what_went_has_a_page_of_its_own_and_can_be_read_word_for_word() -> None:
    desk = Desk(Drawer("direct"))
    desk.stands()
    desk.page.apply_went(went("nothing went"))
    pump()
    assert "Nothing went in the last seven days." in desk.words and "Read it" not in desk.buttons()
    desk.page.apply_went(went("one"))
    pump()
    assert "What went in the last seven days" in desk.words
    desk.press("Read it")
    whole, said = went("one"), desk.words
    [row] = whole.rows
    assert said[:4] == [whole.title, whole.text, row.title, row.line]
    assert "Pylance" not in " ".join(said), "folded, until somebody wants it"
    desk.press("Read it")
    said = " ".join(desk.words)
    for line in (*row.words.split("\n"), row.came, *row.reply.split("\n")):
        assert line.strip() in said, line
    assert_nothing_clipped(desk.window)
    desk.press("Put it away")
    assert "Pylance" not in " ".join(desk.words)
    desk.press("Back")
    assert "Let Claude write" in desk.words


def reads_what_went(state: str = "one", **settings: Any) -> Desk:
    desk = Desk(Drawer("direct"), **settings)
    desk.page.apply_went(went(state))
    desk.press("Read it")
    return desk


def test_what_somebody_reads_stays_when_another_one_comes() -> None:
    """They come back to the window, and the page asks what has gone meanwhile."""

    desk, older = reads_what_went(), went("one")
    desk.press("Read it")
    newer = older.rows[0].model_copy(update={"id": "newer"})
    desk.page.apply_went(older.model_copy(update={"rows": (newer, *older.rows)}))
    pump()
    assert desk.buttons().count("Put it away") == desk.buttons().count("Read it") == 1
    assert [entry.row.id for entry in desk.page.went.rows] == ["newer", older.rows[0].id]
    assert "Pylance" in " ".join(desk.words)


def test_it_is_forgotten_only_after_somebody_has_said_so_twice() -> None:
    desk = reads_what_went()
    desk.went.clear()
    desk.press("Erase it")
    desk.press("Never mind")
    assert desk.went == []
    desk.press("Erase it")
    desk.press("Erase all of it")
    assert desk.went == [True]
    desk.page.apply_went(went("nothing went"))
    pump()
    assert desk.words[0] == "Nothing went in the last seven days." and desk.buttons() == ["Back"]
    assert desk.window.focusWidget() is desk.page.went.leave


def test_with_claude_off_what_went_before_is_still_there_to_be_read() -> None:
    desk = Desk(claude=False)
    assert desk.went == [False] and "What goes to Claude" not in desk.words
    desk.page.apply_went(went("one"))
    pump()
    assert "What went in the last seven days" in desk.words and desk.buttons() == ["Read it"]
    desk.page.apply_went(went("nothing went"))
    pump()
    assert "What goes to Claude" not in desk.words


def test_while_others_look_on_nothing_of_it_is_there() -> None:
    desk = reads_what_went()
    desk.press("Read it")
    desk.went.clear()
    desk.page.apply_others(True)
    assert desk.went == [False], "Cortex says what may stand here then"
    desk.page.apply_went(went("others look on"))
    pump()
    said = " ".join(desk.words)
    assert desk.words[0] == "Others may see this screen." and "parser.py" not in said
    assert "Nothing went" not in said
    desk.press("Back")
    assert "Others may see this screen." in desk.words and "Nothing went" not in " ".join(desk.words)


def test_if_nobody_says_what_went_nobody_claims_that_nothing_did() -> None:
    desk = Desk(Drawer("direct"))
    desk.page.apply_went(None)
    pump()
    said = " ".join(desk.words)
    assert "Cortex doesn’t say. Try again in a moment." in said and "Nothing went" not in said
    desk.page.apply_went(went("one"))
    desk.page.apply_went(None)
    pump()
    assert "Read it" in desk.buttons(), "what is known already stays"


def test_whoever_reads_what_went_with_the_keyboard_keeps_it(monkeypatch: pytest.MonkeyPatch) -> None:
    desk = Desk(Drawer("direct"))
    desk.page.apply_went(went("one"))
    monkeypatch.setattr(Ask, "JUST_NOW", 0.0)
    read_it = desk.page.what_goes.read
    read_it.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(read_it, Qt.Key.Key_Return)
    pump()
    at = desk.window.focusWidget()
    assert at is desk.page.went.leave and ring_of(at).around is at
    QTest.keyClick(at, Qt.Key.Key_Escape)
    pump()
    assert desk.window.focusWidget() is read_it and desk.window.isVisible()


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


# -- size, rest, and the end ------------------------------------------------


def test_in_a_large_window_nothing_runs_away() -> None:
    """440 for a paragraph, 640 for a row with its control, and so for the buttons under it."""

    desk = Desk(Drawer("direct"), size=(1400, 900))
    assert place(desk.page.switch, desk.window).right() <= WIDEST - SIDE
    desk.press("Read an example")
    desk.tell()
    request = desk.page.request
    assert request.reading.words.width() <= WIDEST - 2 * SIDE
    assert request.reading.about.block.width <= 440


def test_the_same_again_moves_nothing() -> None:
    desk = Desk()
    for _ in range(2):
        desk.stands()
        desk.page.apply_went(went("one"))
        pump(20)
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
    desk.store.change("claude_code", True)
    desk.store.lose(STOPPED)
    gate.set()
    assert answered.wait(5)
    until(lambda: not errands._asked)
