"""The page "Privacy": whether anything leaves this Mac, and what is kept on it."""

from __future__ import annotations

import asyncio
import typing
from pathlib import Path
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from cortex.application.clock import FakeClock
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.settings import privacy
from cortex.apps.desktop_shell.views.settings.privacy import PrivacyPage, ask_where
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.storage import StorageDeleteScope
from cortex.scripts.desktop_scenes import STOPPED
from cortex.storage.database import SQLiteDatabase
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.whole_copy import WholeCopy
from cortex.tests.support.desktop import parts, pump, shown, spoken
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.at_rest import assert_at_rest_for_a_while

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
AS_BUILT = privacy._Erase.JUST_NOW
"""So many seconds a question that has just come takes no answer that erases something."""
HERE = "/some/where/my copy.json"


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test has read the question before it is there. Those about that take the time."""

    monkeypatch.setattr(privacy._Erase, "JUST_NOW", 0.0)


class Desk:
    """The page in a window, and somebody who writes down what it asks for."""

    def __init__(self, *, claude: bool = False, linked: bool = False, file: str = HERE) -> None:
        self.said: list[tuple[Any, ...]] = []
        self.proposed: list[str] = []
        self.file = file
        self.store = Store()
        self.store.hear({"settings": {"claude": claude}})
        self.page = PrivacyPage(self.store, where=self._where)
        for name in ("place_wanted", "copy_wanted", "erase_wanted", "new_key_wanted"):
            getattr(self.page, name).connect(lambda *what, name=name: self.said.append((name, *what)))
        self.page.apply_linked(linked)
        self.window: AppWindow = shown(self.page, width=660, height=640)

    def _where(self, over: QWidget, name: str) -> str:
        assert over.window() is self.window
        self.proposed.append(name)
        return self.file

    @property
    def words(self) -> list[str]:
        return [one.words for one in read(self.window)]

    def button(self, words: str) -> Button:
        [found] = [part for part in parts(self.window) if isinstance(part, Button) and part.words == words]
        self.page.ensureWidgetVisible(found)
        pump()
        return found

    def press(self, words: str) -> None:
        QTest.mouseClick(self.button(words), LEFT)
        pump()


# -- whether anything leaves this Mac ---------------------------------------


def test_the_first_line_says_whether_anything_leaves_this_mac() -> None:
    desk = Desk()
    assert desk.words[0] == "Nothing leaves this Mac."
    desk.page.apply_linked(True)
    assert desk.words[0] == "Only your own Macs hear of it."
    assert desk.page.about.text() == "", "the row about them says how"
    desk.store.change("claude", True)
    pump()
    assert desk.words[0] == "Nothing of yours goes to Claude unread."
    desk.store.hear({"settings": {"claude": True, "claude_ahead": {"receiver": "Anthropic"}}})
    pump()
    assert desk.words[0] == "Cortex asks Claude without showing you."
    assert "and ends it" in desk.page.about.text()
    desk.store.hear({"settings": {"claude": False, "claude_ahead": None}})
    desk.page.apply_linked(False)
    pump()
    assert desk.words[0] == "Nothing leaves this Mac." and desk.page.about.text() == "", "that is all there is to say"


def test_until_somebody_knows_whether_there_are_other_macs_nothing_is_claimed() -> None:
    """That comes with a document. Without Cortex there is none, and nothing leaves then."""

    store = Store()
    store.hear({"settings": {"claude": False}})
    page = PrivacyPage(store, where=lambda _, name: name)
    assert page.first_line.text() == "One moment." and page.about.text() == ""
    store.change("claude", True)
    assert page.first_line.text() == "Nothing of yours goes to Claude unread."
    store.change("claude", False)
    store.lose(STOPPED)
    assert page.first_line.text() == "Nothing leaves this Mac."


@pytest.mark.parametrize("claude", [False, True])
def test_the_other_macs_have_a_row_as_long_as_there_are_any(claude: bool) -> None:
    """Also while the first line is about Claude: something goes to both."""

    desk = Desk(claude=claude)
    sealed = "What passes between them is sealed. The relay can’t read it."
    assert not {"Your other Macs", sealed} & set(desk.words)
    desk.page.apply_linked(True)
    pump()
    assert {"Your other Macs", sealed} <= set(desk.words)
    desk.press("Your Macs")
    assert desk.said == [("place_wanted", "macs")]


@pytest.mark.parametrize(("claude", "said"), [
    (False, "Switched off."), (True, "Switched on."),
])
def test_what_may_go_to_claude_is_chosen_in_one_place_and_this_leads_there(claude: bool, said: str) -> None:
    desk = Desk(claude=claude)
    assert said in desk.words
    desk.press("Claude’s page")
    assert desk.said == [("place_wanted", "claude")]


# -- a copy -----------------------------------------------------------------


def test_a_copy_goes_where_somebody_wants_it() -> None:
    desk = Desk()
    desk.press("Save a copy")
    [name] = desk.proposed
    assert name.startswith("Cortex 20") and name.endswith(".json")
    assert desk.said == [("copy_wanted", HERE)] and desk.page.kept_here.save.busy
    desk.page.apply_copy(HERE)
    pump()
    assert "Saved as my copy.json." in desk.words and not desk.page.kept_here.save.busy


def test_whoever_thinks_better_of_it_gets_none() -> None:
    desk = Desk(file="")
    desk.press("Save a copy")
    assert desk.said == [] and not desk.page.kept_here.save.busy


def test_a_copy_that_was_not_made_is_not_said_to_be_there() -> None:
    desk = Desk()
    desk.press("Save a copy")
    desk.page.apply_copy(HERE, "The disk is full.")
    pump()
    assert "Nothing was saved. The disk is full." in desk.words
    assert not any("Saved as" in words for words in desk.words)


def test_it_is_macos_that_asks_where(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[Any, ...]] = []

    def dialog(*what: Any) -> tuple[str, str]:
        asked.append(what)
        return HERE, "JSON (*.json)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", dialog)
    over = QWidget()
    assert ask_where(over, "Cortex 2026-12-24.json") == HERE
    [(above, _, proposed, kinds)] = asked
    assert above is over and proposed.endswith("/Documents/Cortex 2026-12-24.json") and kinds == "JSON (*.json)"


# -- everything -------------------------------------------------------------


@pytest.mark.parametrize(("linked", "answers", "chosen", "everywhere"), [
    (False, ["Erase it all", "Never mind"], "Erase it all", False),
    (True, ["Erase it on this Mac", "Erase it on all my Macs", "Never mind"], "Erase it on this Mac", False),
    (True, ["Erase it on this Mac", "Erase it on all my Macs", "Never mind"], "Erase it on all my Macs", True),
])
def test_everything_is_erased_only_after_one_question(
    linked: bool, answers: list[str], chosen: str, everywhere: bool
) -> None:
    desk = Desk(linked=linked)
    desk.press("Erase everything")
    assert desk.said == []
    asked = desk.page.kept_here.erase_all if linked else desk.page.kept_here.erase_here
    assert [button.words for button in asked.choices] == answers
    assert [button.kind for button in asked.choices[:-1]] == ["stop"] * (len(answers) - 1)
    desk.press("Never mind")
    assert desk.said == []
    desk.press("Erase everything")
    desk.press(chosen)
    assert desk.said == [("erase_wanted", everywhere)] and asked.button.busy
    desk.page.apply_erased(["One tab in Chrome may stay open."])
    pump()
    assert "It is gone. One tab in Chrome may stay open." in desk.words and not asked.button.busy


@pytest.mark.parametrize("clicks", [2, 3, 4])
@pytest.mark.parametrize("linked", [False, True])
def test_quick_clicks_erase_nothing(monkeypatch: pytest.MonkeyPatch, clicks: int, linked: bool) -> None:
    """Whatever stands under the pointer by then."""

    monkeypatch.setattr(privacy._Erase, "JUST_NOW", AS_BUILT)
    assert AS_BUILT >= 2 * QApplication.doubleClickInterval() / 1000, "a Mac may be set to a slow one"
    desk = Desk(linked=linked)
    button = desk.button("Erase everything")
    at = button.mapTo(desk.window, button.rect().center())
    below = desk.window.windowHandle()
    QTest.mouseDClick(below, LEFT, NONE, at)
    for _ in range(clicks - 2):
        QTest.mouseClick(below, LEFT, NONE, at)
    pump()
    assert desk.said == []
    asked = desk.page.kept_here.erase_all if linked else desk.page.kept_here.erase_here
    asked.close_question()
    asked.open()
    pump()
    danger, *_ = asked.choices
    QTest.mouseDClick(below, LEFT, NONE, danger.mapTo(desk.window, danger.rect().center()))
    pump()
    assert desk.said == [], "nor on the answer itself, when it has just come"


def test_return_pressed_twice_keeps_it() -> None:
    desk = Desk(linked=True)
    desk.button("Erase everything").setFocus(Qt.FocusReason.TabFocusReason)
    for _ in range(2):
        QTest.keyClick(desk.window.focusWidget(), Qt.Key.Key_Return)
        pump()
    assert desk.said == [] and not desk.page.kept_here.erase_all.is_open


def test_what_could_not_be_erased_is_not_said_to_be_gone() -> None:
    desk = Desk()
    desk.press("Erase everything")
    desk.press("Erase it all")
    desk.page.apply_erased(trouble="The database is in use, so nothing was erased.")
    pump()
    assert "The database is in use, so nothing was erased." in desk.words
    assert not any("It is gone." in words for words in desk.words)


def test_what_goes_and_what_stays_is_said_in_full_to_whoever_is_about_to_do_it() -> None:
    """Those who listen hear the name of the button first, and this as the help to it. macOS may
    read a description in place of the name, and then nobody would know what is pressed."""

    desk = Desk()
    short = "Your days, your goals and every suggestion."
    assert short in desk.words and "taken back" not in " ".join(desk.words)
    desk.press("Erase everything")
    [said] = [words for words in desk.words if "This can’t be taken back." in words]
    for what in (
        "Your days and what Cortex has estimated of them, your goals, every suggestion and what went to Claude",
        "here and in the browser and the editor", "What you have set stays",
    ):
        assert what in said
    desk.press("Never mind")
    assert short in desk.words and said not in desk.words
    button = desk.button("Erase everything")
    assert spoken(button) == "Erase everything"
    assert button.whatsThis() == said and button.accessibleDescription() == ""


def test_whoever_erases_one_of_several_macs_knows_that_it_is_linked_no_longer() -> None:
    desk, alone = Desk(linked=True), "A Mac on which you erase it alone is no longer linked"
    for linked in (True, False):
        desk.page.apply_linked(linked)
        pump()
        help = desk.button("Erase everything").whatsThis()
        desk.press("Erase everything")
        [said] = [words for words in desk.words if "This can’t be taken back." in words]
        assert (alone in said) is linked and help == said
        desk.press("Never mind")


# -- one after the other ----------------------------------------------------


def test_nothing_is_erased_while_a_copy_of_it_is_made_and_the_other_way_round() -> None:
    """Whoever erases in the middle of it would get a copy of nothing."""

    desk = Desk()
    here = desk.page.kept_here
    desk.press("Erase everything")
    desk.press("Save a copy")
    assert not here.erase_here.is_open and here.erase_here.button.busy
    desk.press("Erase everything")
    assert not here.erase_here.is_open and desk.said == [("copy_wanted", HERE)]
    desk.page.apply_copy(HERE)
    desk.said.clear()
    desk.press("Erase everything")
    desk.press("Erase it all")
    assert here.save.busy
    desk.press("Save a copy")
    assert desk.said == [("erase_wanted", False)] and len(desk.proposed) == 1
    desk.page.apply_erased()
    assert not here.save.busy and not here.erase_here.button.busy


def test_a_copy_that_somebody_has_put_somewhere_else_outlives_the_erasing(tmp_path: Path) -> None:
    """With the real storage, which also clears away every copy that it has made itself."""

    kept, copy = tmp_path / "Cortex", tmp_path / "Documents" / "my copy.json"
    copy.parent.mkdir()

    async def run() -> None:
        clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        database = SQLiteDatabase(kept / "cortex.db")
        await database.start()
        storage = StorageMaintenance(database, storage_root=kept, clock=clock)
        desk = Desk(file=str(copy))
        assert "Everything Cortex has kept on this Mac, in one file." in desk.words
        desk.press("Save a copy")
        [(_, wanted)] = desk.said
        everything = WholeCopy(
            database, storage_root=kept, settings_root=tmp_path / "settings", clock=clock
        )
        (await everything.make()).replace(wanted)
        desk.page.apply_copy(wanted)
        desk.press("Erase everything")
        assert "so does a copy you have put somewhere else" in " ".join(desk.words)
        desk.press("Erase it all")
        gone = await storage.erase(typing.get_args(StorageDeleteScope))
        desk.page.apply_erased(gone.may_stay)
        pump()
        assert "It is gone." in desk.words and "Saved as my copy.json." in desk.words
        await database.close()

    asyncio.run(run())
    assert "Everything that Cortex has kept about you on this Mac." in copy.read_text()
    assert not list((kept / "exports").glob("*"))


# -- the key of browser and editor ------------------------------------------


def test_browser_and_editor_can_have_a_new_key() -> None:
    desk = Desk()
    desk.press("Make a new one")
    assert desk.said == [("new_key_wanted",)] and desk.page.kept_here.renew.busy
    desk.page.apply_new_key()
    pump()
    assert "Done. They come back by themselves in a few seconds." in desk.words
    desk.press("Make a new one")
    desk.page.apply_new_key("There is no room left on the disk, so the old one stays.")
    pump()
    assert "There is no room left on the disk, so the old one stays." in desk.words


# -- when nobody answers ----------------------------------------------------


@pytest.mark.parametrize(("presses", "silence"), [
    (["Save a copy"], "Cortex didn’t answer, so there may be no copy. Try again in a moment."),
    (["Erase everything", "Erase it all"], "Cortex can’t tell if it is gone. Try again in a moment."),
    (["Make a new one"], "Cortex can’t tell if there is a new one. Try again in a moment."),
])
def test_nobody_waits_for_ever_and_nothing_is_claimed(presses: list[str], silence: str) -> None:
    desk = Desk()
    for words in presses:
        desk.press(words)
    here = desk.page.kept_here
    [waiting] = [row._answer for row in (here.copy, here.erase, here.key) if row._answer.on]
    assert waiting._lost.interval() == 60_000, "a copy of a year takes a while"
    waiting.lost.emit()
    pump()
    assert silence in desk.words
    for words in ("Save a copy", "Erase everything", "Make a new one"):
        assert not desk.button(words).busy


def test_a_cortex_that_is_not_running_is_asked_for_nothing() -> None:
    desk = Desk()
    desk.store.lose(STOPPED)
    for words in ("Save a copy", "Make a new one", "Erase everything", "Erase it all"):
        desk.press(words)
    assert desk.said == [] and desk.proposed == [], "nobody has to choose a place for nothing"
    assert desk.words.count("Cortex isn’t running on this Mac, so nothing has happened.") == 3


# -- rest, and the end ------------------------------------------------------


def test_at_rest_nothing_moves() -> None:
    desk = Desk(claude=True)
    desk.press("Save a copy")
    desk.page.apply_copy(HERE)
    assert_at_rest_for_a_while(desk.window)


def test_a_page_that_is_gone_hears_nothing_more() -> None:
    desk = Desk()
    shiboken6.delete(desk.window)
    desk.store.change("claude", True)
