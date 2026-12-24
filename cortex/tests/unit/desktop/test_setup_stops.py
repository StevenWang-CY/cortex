"""What three of the stops ask, and what an answer does: the estimate, Claude, browser and editor."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.claude.model import TERMS
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.model import ABOUT, WORKS_WITH
from cortex.apps.desktop_shell.views.programs.rows import ProgramRows
from cortex.apps.desktop_shell.views.programs.this_mac import MISPLACED
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.llm.providers import Provider
from cortex.libs.schemas.settings import Chosen, SettingsAct
from cortex.scripts.desktop_scenes import STOPPED
from cortex.scripts.desktop_scenes.programs import NOT_THERE, SET_UP, OneMac, talking
from cortex.services.presentation.claude import ASKED_WHEN_WANTED
from cortex.tests.support.desktop import notice_the_wait, parts, pump, spoken, until
from cortex.tests.unit.desktop.drawer import FOR_BEDROCK, FROM_ANTHROPIC, Drawer
from cortex.tests.unit.desktop.first_day import Day

# -- focus and strain -------------------------------------------------------


def test_what_is_estimated_is_said_beside_the_switch_and_it_is_on(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.press("Begin")
    said = " ".join(day.words)
    for words in (
        "Cortex can tell how long you stay with one thing.",
        "The line of your day is heavier there. If that is wrong, press it and say so.",
        "From which program and page is in front, and for how long. Never which keys, and never what you"
        " write. It stays on this Mac.",
    ):
        assert words in said
    [switch] = [part for part in parts(day.window) if isinstance(part, Switch)]
    assert switch.isChecked() and spoken(switch) == "Estimate focus and strain"
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton)
    assert day.sent == [{"change": {"keyboard_and_mouse": False}}]
    Chosen.model_validate(SettingsAct.model_validate(day.sent[0]).change)


# -- Claude -----------------------------------------------------------------


@pytest.mark.parametrize(("key", "opens"), [(FROM_ANTHROPIC, "direct"), (FOR_BEDROCK, "bedrock")])
@pytest.mark.parametrize("through", ["direct", "bedrock", "vertex"])
def test_a_key_is_kept_and_claude_switched_on_with_one_press(
    tmp_path: Path, through: str, key: str, opens: str
) -> None:
    """Whatever was chosen before, the key that was pasted here is the one that is used, and
    nobody has to say from whom it is."""

    day = Day(tmp_path, claude_through=through)
    day.go_to("Claude")
    assert day.buttons() == ["Go on without it"], "without a key there is nothing to begin with"
    assert "A key" in day.words and "Keep it" not in day.words, "one press does both"
    assert (
        "From the Claude Console, for a single workspace, or for Amazon Bedrock. It stays in the Keychain"
        " of this Mac. One from Anthropic is tried once."
    ) in day.words
    line = day.key_line
    line.setFocus()
    QTest.keyClicks(line, key)
    assert day.buttons() == ["Let Claude write", "Go on without it"]
    day.press("Let Claude write")
    assert day.keys.kept == {opens: key} and day.key_changed == 1
    assert day.store.now.claude and day.store.now.claude_through == opens
    changed = {name: value for letter in day.sent for name, value in letter["change"].items()}
    assert changed == {"claude": True, "claude_terms": TERMS} | (
        {} if through == opens else {"claude_through": opens}
    )
    if opens == "bedrock":
        # Which region it opens nobody can see in it, so that question comes first.
        assert day.here == "Claude" and "Region" in day.words and "Ohio, us-east-2" in day.words
        day.press("Go on")
    assert day.here == "Browser and editor" and 2 in day.progress.done
    day.go_to("Claude")
    assert set(ASKED_WHEN_WANTED) <= set(day.words) and day.buttons() == ["Go on"]
    assert ("Region" in day.words) is (opens == "bedrock")
    assert line.text() == "" and not line.isVisible() and "A key" not in day.words
    day.press("Go on")
    assert day.here == "Browser and editor"


def test_what_was_pasted_and_is_no_key_goes_nowhere(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Claude")
    day.key_line.setText("sk-ant-admin01-" + "x" * 90)
    day.press("Let Claude write")
    assert "This key manages an account. Make one for the API." in day.words
    assert day.here == "Claude" and day.keys.kept == {} and day.sent == []


def test_whoever_goes_through_google_hears_that_nothing_is_missing_here(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Claude")
    assert "Through Google it needs no key. You can choose that later, in Settings." in day.words


@pytest.mark.parametrize(("chosen", "has", "found", "name"), [
    ("direct", ["direct"], "direct", "Anthropic"),
    ("direct", ["bedrock"], "bedrock", "Amazon Bedrock"),
    ("bedrock", ["direct", "bedrock"], "bedrock", "Amazon Bedrock"),
    ("vertex", ["direct", "bedrock"], "direct", "Anthropic"),
])
def test_a_key_from_before_is_found_and_used_only_after_a_press(
    tmp_path: Path, chosen: str, has: list[str], found: str, name: str
) -> None:
    """It outlives the app that has kept it. If there are several, it is that of whom somebody
    has chosen before."""

    day = Day(tmp_path, keys=Drawer(*has), claude_through=chosen)
    day.go_to("Claude")
    said = day.words[day.words.index(f"A key from {name}") + 1]
    assert said == "There is one in the Keychain." + (
        " Whether it works shows with a request." if found == "bedrock" else ""
    )
    assert day.sent == [] and day.buttons() == ["Let Claude write", "Go on without it"]
    assert not day.key_line.isVisible() and "through Google" not in " ".join(day.words)
    day.press("Let Claude write")
    assert day.store.now.claude and day.store.now.claude_through == found
    assert not [asked for asked in day.keys.asked if not asked.startswith("there?")], "it stays as it is"
    assert day.key_changed == 0, "Anthropic would be asked about it, and nobody has said so here"


def test_whoever_comes_back_from_the_keychain_sees_what_is_in_it_now(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.go_to("Claude")
    assert day.key_line.isVisible()
    day.keys.kept["bedrock"] = FOR_BEDROCK
    day.come_back()
    assert not day.key_line.isVisible() and "Let Claude write" in day.buttons()
    day.keys.kept.clear()
    day.come_back()
    assert day.key_line.isVisible()


def test_a_keychain_that_cannot_be_asked_has_no_key(tmp_path: Path) -> None:
    class Broken(Drawer):
        def there(self, provider: Provider) -> bool:
            raise OSError("no keychain")

    day = Day(tmp_path, keys=Broken())
    day.go_to("Claude")
    assert day.key_line.isVisible() and day.buttons() == ["Go on without it"]


def test_a_keychain_that_refuses_leaves_everybody_where_they_are(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.keys.open = False
    day.go_to("Claude")
    day.key_line.setText(FROM_ANTHROPIC)
    day.press("Let Claude write")
    assert day.here == "Claude" and day.sent == [] and day.key_changed == 0
    assert "The Keychain did not take it." in " ".join(day.words)
    assert day.buttons() == ["Let Claude write", "Go on without it"]


def test_whoever_has_gone_on_is_not_carried_along_by_a_late_answer(tmp_path: Path) -> None:
    keys = Drawer()
    keys.gate = threading.Event()
    day = Day(tmp_path, keys=keys, errands=Errands())
    day.says = ""
    day.go_to("Claude")
    day.key_line.setText(FROM_ANTHROPIC)
    day.press("Let Claude write")
    assert day.buttons() == [day.window.main.words], "the way past it would contradict the press"
    notice_the_wait(day.window)
    assert day.window.main.busy and spoken(day.window.main) == "Keeping the key…"
    day.go_to("What it does")
    assert not day.window.main.busy
    keys.gate.set()
    until(lambda: day.key_changed == 1)
    assert day.here == "What it does" and 2 not in day.progress.done
    day.hears("asked when it is wanted")
    assert day.here == "What it does", "nobody has pressed anything here"
    assert day.store.now.claude and 2 in day.progress.done
    assert spoken(day.window.route.stops[2]) == "Claude, done"


# -- whether the key works --------------------------------------------------


def with_a_key(tmp_path: Path, says: str, key: str = FROM_ANTHROPIC) -> Day:
    """Somebody has pasted one and pressed the button. ``says``: how it stands with Claude then."""

    day = Day(tmp_path)
    day.says = says
    day.go_to("Claude")
    day.key_line.setFocus()
    QTest.keyClicks(day.key_line, key)
    day.press("Let Claude write")
    return day


def test_the_stop_waits_a_moment_for_what_anthropic_says_to_the_key(tmp_path: Path) -> None:
    """What somebody else is told meanwhile, or what is no answer, is none to them."""

    day = with_a_key(tmp_path, says="")
    main = day.window.main
    assert day.here == "Claude" and main.busy
    notice_the_wait(day.window)
    assert spoken(main) == "Asking Anthropic…"
    assert day.buttons() == [] and "Claude is optional." in day.words
    for says, through in (
        ("nobody was asked yet", "direct"), ("asked when it is wanted", "bedrock"),
        ("the key is not taken at Amazon", "bedrock"),
    ):  # fmt: skip
        day.hears(says, through)
        assert day.here == "Claude" and main.busy
    day.hears("asked when it is wanted")
    assert day.here == "Browser and editor" and 2 in day.progress.done and day.store.now.claude


@pytest.mark.parametrize("says", ["no answer the last time", None])
def test_whoever_gets_no_answer_about_the_key_goes_on(tmp_path: Path, says: str | None) -> None:
    """This Mac may be offline. It shows with the first request then, and until that Claude is on."""

    day = with_a_key(tmp_path, says="")
    if says is not None:
        day.hears(says)
    else:
        assert day.window.claude._asked._lost.interval() == Waiting.LOST_MS
        day.window.claude._asked.give_up()
    assert day.here == "Browser and editor" and 2 in day.progress.done and day.store.now.claude


def test_without_a_cortex_nobody_could_ask_and_nobody_waits(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.store.lose(STOPPED)
    day.go_to("Claude")
    day.key_line.setText(FROM_ANTHROPIC)
    day.press("Let Claude write")
    assert day.here == "Browser and editor" and day.store.now.claude


@pytest.mark.parametrize(("says", "title", "text"), [
    ("the key is not taken", "Anthropic does not take the key.", "Paste another one here."),
    (
        "a key for a whole organization", "The key is for a whole organization.",
        "Make one for a single workspace, and paste it here.",
    ),
])
def test_if_nobody_takes_the_key_the_line_is_there_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, says: str, title: str, text: str
) -> None:
    """Whoever has just gone to a page of their browser for a key is still here. Claude is off
    until there is one that works, and nobody is told to go on with this one."""

    heard: list[str] = []
    monkeypatch.setattr("cortex.apps.desktop_shell.views.setup.claude.say", lambda _, words: heard.append(words))
    day = with_a_key(tmp_path, says)
    assert day.here == "Claude" and 2 not in day.progress.done and not day.store.now.claude
    assert title in day.words and text in " ".join(day.words)
    assert heard == [f"{title} {day.window.claude.about.text()}"]
    line = day.key_line
    assert line.isVisible() and line.text() == "" and day.window.focusWidget() is line
    assert day.buttons() == ["Go on without it"]
    day.come_back()
    assert line.isVisible() and title in day.words, "the one in the Keychain is the one nobody takes"
    day.says = "asked when it is wanted"
    QTest.keyClicks(line, FROM_ANTHROPIC.replace("x1Y2", "Z3w4"))
    QTest.keyClick(line, Qt.Key.Key_Return)
    pump()
    assert day.here == "Browser and editor" and day.store.now.claude
    assert "Z3w4" in day.keys.kept["direct"]


def test_whoever_goes_on_without_it_after_that_has_claude_switched_off(tmp_path: Path) -> None:
    day = with_a_key(tmp_path, "the key is not taken")
    day.press("Go on without it")
    assert day.here == "Browser and editor" and not day.store.now.claude
    changed = {name: value for letter in day.sent for name, value in letter["change"].items()}
    assert changed["claude"] is False


def test_what_is_put_right_elsewhere_is_right_here(tmp_path: Path) -> None:
    """Somebody has given another key in Settings meanwhile."""

    day = with_a_key(tmp_path, "the key is not taken")
    for on in (False, True):
        day.store.hear({"settings": {"claude": on}})
    pump()
    assert ASKED_WHEN_WANTED[0] in day.words and day.buttons() == ["Go on"]


def test_the_region_of_a_key_for_amazon_can_be_chosen_where_it_was_given(tmp_path: Path) -> None:
    """Such a key opens the region in which it was made, and no other."""

    day = with_a_key(tmp_path, "", FOR_BEDROCK)
    assert day.here == "Claude" and ASKED_WHEN_WANTED[0] in day.words
    day.press("Ohio, us-east-2")
    day.press("Frankfurt, eu-central-1")
    assert day.sent[-1] == {"change": {"bedrock_region": "eu-central-1"}}
    Chosen.model_validate(SettingsAct.model_validate(day.sent[-1]).change)
    day.press("Go on")
    assert day.here == "Browser and editor"


# -- browser and editor -----------------------------------------------------


def connect(day: Day, name: str) -> None:
    """Press the button in its row."""

    [rows] = day.window.findChildren(ProgramRows)
    QTest.mouseClick(rows.rows[name].act, Qt.MouseButton.LeftButton)
    pump()


def main_words(day: Day) -> list[str]:
    return [part.words for part in parts(day.window) if isinstance(part, Button) and part.kind == "main"]


def test_what_there_is_to_connect_stands_in_the_rows_and_once_only(tmp_path: Path) -> None:
    """The way on is there from the beginning. It is the main button once something is connected."""

    mac = OneMac({"edge": NOT_THERE, "vscode": NOT_THERE})
    day = Day(tmp_path, mac)
    day.go_to("Browser and editor")
    assert day.buttons() == ["Go on"] and main_words(day) == []
    assert [part.words for part in parts(day.window) if isinstance(part, Button)].count("Connect") == 2
    connect(day, "edge")
    assert day.here == "Browser and editor" and "Press “Load unpacked”" in day.words
    assert day.buttons() == ["Go on"] and main_words(day) == []
    mac.found["edge"] = SET_UP
    day.programs.hear(talking("edge"))
    pump()
    assert "Edge is connected." in day.words and main_words(day) == ["Go on"]
    day.press("Go on")
    assert day.here == "Another Mac"


def test_after_one_that_did_not_work_nobody_is_held_up(tmp_path: Path) -> None:
    """To try again is in its row, and the way on is there."""

    day = Day(tmp_path, OneMac({"vscode": NOT_THERE}, refuses="VS Code did not finish within a minute."))
    day.go_to("Browser and editor")
    connect(day, "vscode")
    assert "VS Code did not finish within a minute." in day.words and day.buttons() == ["Go on"]
    day.press("Try again")
    assert day.here == "Browser and editor"


@pytest.mark.parametrize(("found", "speaks", "line"), [
    ({"chrome": SET_UP}, ["chrome"], "Chrome is connected."),
    ({"vscode": NOT_THERE}, ["chrome"], "A browser is connected."),
    ({}, ["Windsurf"], "Windsurf is connected."),
    ({}, [], "Nothing here to connect."),
])
def test_what_is_connected_or_cannot_be_needs_no_press(
    tmp_path: Path, found: dict[str, Any], speaks: list[str], line: str
) -> None:
    day = Day(tmp_path, OneMac(found))
    day.programs.hear(talking(*speaks))
    day.go_to("Browser and editor")
    assert line in day.words and (ABOUT if found or speaks else WORKS_WITH) in " ".join(day.words)
    assert day.buttons() == ["Go on"] == main_words(day)


def test_until_somebody_has_looked_the_stop_only_asks(tmp_path: Path) -> None:
    day = Day(tmp_path, OneMac({"chrome": SET_UP}))
    stop = day.window.stops[3]
    day.programs.hear(talking("chrome"))
    assert stop.first_line.text() == "Connect what you work in."
    day.go_to("Browser and editor")
    assert stop.first_line.text() == "Chrome is connected."


def test_whoever_has_just_installed_a_browser_finds_it_here(tmp_path: Path) -> None:
    mac = OneMac({})
    day = Day(tmp_path, mac)
    day.go_to("Browser and editor")
    assert "Nothing here to connect." in day.words
    mac.found["chrome"] = NOT_THERE
    day.come_back()
    assert "Connect what you work in." in day.words and "Connect" in day.words


def test_from_the_wrong_folder_it_says_what_to_do_and_offers_nothing(tmp_path: Path) -> None:
    """Whoever opens Cortex out of its disk image does so on the first day."""

    mac = OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE}, misplaced=MISPLACED)
    day = Day(tmp_path, mac)
    day.go_to("Browser and editor")
    assert MISPLACED in " ".join(day.words) and day.buttons() == ["Go on"]
    assert "Connect" not in [part.words for part in parts(day.window) if isinstance(part, Button)]
