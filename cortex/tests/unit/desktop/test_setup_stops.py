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
from cortex.apps.desktop_shell.views.claude.model import ON, TERMS
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.model import ABOUT, WORKS_WITH
from cortex.apps.desktop_shell.views.programs.this_mac import MISPLACED
from cortex.libs.llm.providers import Provider
from cortex.libs.schemas.settings import Chosen, SettingsAct
from cortex.scripts.desktop_scenes.programs import NOT_THERE, SET_UP, OneMac, talking
from cortex.tests.support.desktop import parts, pump, spoken, until
from cortex.tests.unit.desktop.drawer import FOR_BEDROCK, FROM_ANTHROPIC, Drawer
from cortex.tests.unit.desktop.first_day import Day

# -- focus and strain -------------------------------------------------------


def test_what_is_estimated_is_said_beside_the_switch_and_it_is_on(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.press("Begin")
    said = " ".join(day.words)
    for words in (
        "Cortex can tell how long you stay with one thing.",
        "From which program and page is in front, and whether anything goes on at the keyboard.",
        "Never which keys, and never what you write.",
        "It draws the line of your day heavier there, and it speaks when you save, when a run ends or"
        " when your hands rest, not in the middle of a line.",
        "It stays on this Mac.",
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
        " of this Mac. If it is from Anthropic, Cortex asks there once whether it works. Nothing but the"
        " key goes along."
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
    assert day.here == "Browser and editor" and 2 in day.progress.done
    day.go_to("Claude")
    assert "Claude is switched on." in day.words and day.buttons() == ["Go on"]
    assert line.text() == "" and not line.isVisible() and "A key" not in day.words
    assert ON in " ".join(day.words)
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
    said = " ".join(day.words)
    assert "through Google" in said and "It needs no key" in said and "in Settings, under Claude" in said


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
    assert day.words[day.words.index(f"A key from {name}") + 1] == (
        "There is one in the Keychain. Whether it is good shows with the first request."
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
    day.go_to("Claude")
    day.key_line.setText(FROM_ANTHROPIC)
    day.press("Let Claude write")
    assert day.window.main.busy and spoken(day.window.main) == "Keeping the key…"
    assert day.buttons() == [day.window.main.words], "the way past it would contradict the press"
    day.go_to("What it does")
    assert not day.window.main.busy
    keys.gate.set()
    until(lambda: day.key_changed == 1)
    assert day.here == "What it does", "nobody has pressed anything here"
    assert day.store.now.claude and 2 in day.progress.done
    assert spoken(day.window.route.stops[2]) == "Claude, done"


# -- browser and editor -----------------------------------------------------


def test_the_main_button_connects_the_first_one_and_then_leads_on(tmp_path: Path) -> None:
    mac = OneMac({"edge": NOT_THERE, "vscode": NOT_THERE})
    day = Day(tmp_path, mac)
    day.go_to("Browser and editor")
    assert day.buttons() == ["Connect Edge", "Go on without it"]
    day.press("Connect Edge")
    assert day.here == "Browser and editor" and "Press “Load unpacked”" in day.words
    assert day.buttons() == ["Go on"]
    mac.found["edge"] = SET_UP
    day.programs.hear(talking("edge"))
    pump()
    assert "Edge is connected." in day.words
    day.press("Go on")
    assert day.here == "Another Mac"


def test_after_one_that_did_not_work_nobody_is_held_up(tmp_path: Path) -> None:
    """To try again is in its row. The main button leads on."""

    day = Day(tmp_path, OneMac({"vscode": NOT_THERE}, refuses="VS Code did not finish within a minute."))
    day.go_to("Browser and editor")
    day.press("Connect VS Code")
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
    first = "Connect VS Code" if found == {"vscode": NOT_THERE} else "Go on"
    assert day.buttons()[0] == first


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
    assert "Connect what you work in." in day.words and day.buttons()[0] == "Connect Chrome"


def test_from_the_wrong_folder_it_says_what_to_do_and_offers_nothing(tmp_path: Path) -> None:
    """Whoever opens Cortex out of its disk image does so on the first day."""

    mac = OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE}, misplaced=True)
    day = Day(tmp_path, mac)
    day.go_to("Browser and editor")
    assert MISPLACED in " ".join(day.words) and day.buttons() == ["Go on"]
    assert "Connect" not in [part.words for part in parts(day.window) if isinstance(part, Button)]
