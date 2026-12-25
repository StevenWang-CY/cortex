"""The window of the first day, for whoever knows an older Cortex: what is new, and what has gone."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.now import STARTING
from cortex.apps.desktop_shell.views.setup.progress import Progress
from cortex.scripts.desktop_scenes import after
from cortex.scripts.desktop_scenes.programs import NOT_THERE, OLD, SET_UP, OneMac, talking
from cortex.tests.support.desktop import assert_nothing_clipped, parts, pump, spoken
from cortex.tests.unit.desktop.first_day import NAMES, Day, files_in, used_before

GONE = (
    "Closing sites to you by itself, and notifications. The camera is closed now. It looks while you work"
    " only if you switch that on in Settings, Camera."
)
WHERE = "once more in the browser, where it says which sites wait."
TWO = {"auto_distraction_block_custom_domains": ["example.org", "example.net"]}


@pytest.fixture
def before(tmp_path: Path) -> Path:
    """The home of somebody who has been through the first day of Cortex 0.6."""

    used_before(tmp_path)
    return tmp_path


def what_has_gone(day: Day) -> str:
    pump()
    return day.words[day.words.index("What has gone") + 1]


# -- what is new ------------------------------------------------------------


def test_they_begin_at_what_is_new(before: Path) -> None:
    """And read at once why there is a window like on the first day."""

    day = Day(before)
    assert day.here == "Focus and strain"
    assert "New in Cortex: it estimates how long you stay with one thing." in " ".join(day.words)
    for name, past in (("Focus and strain", "Go on"), ("Another Mac", "Show my day")):
        assert day.here == name
        day.press(past)
    assert day.ended == [""] and Progress(*files_in(before)).is_over


def test_it_counts_as_told_only_once_it_was_on_the_screen(before: Path) -> None:
    """Whoever has seen it is not shown it again at every start, whatever they have pressed. Whoever
    has not, because the window was made and never shown, still is."""

    day = Day(before, show=False)
    assert not Progress(*files_in(before)).is_over
    day.window.show()
    pump()
    assert Progress(*files_in(before)).is_over
    day.window.close()
    assert day.ended == [""]


def test_a_window_that_opens_behind_a_locked_screen_was_read_by_nobody(
    before: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After an update in the night, or if somebody opens it from afar. For Qt it is open."""

    in_sight, tell = [False], []
    monkeypatch.setattr(mac_native, "is_in_sight", lambda _: in_sight[0])
    monkeypatch.setattr(mac_native, "follow_sight", lambda changed: tell.append(changed) or (lambda: None))
    day = Day(before)
    pump()
    assert day.window.isVisible() and not Progress(*files_in(before)).is_over
    in_sight[0] = True
    for changed in tell:
        changed()
    pump()
    assert Progress(*files_in(before)).is_over


def test_to_somebody_new_it_is_no_news_and_nothing_has_gone(tmp_path: Path) -> None:
    day = Day(tmp_path)
    day.press("Begin")
    assert "Cortex can tell how long you stay with one thing." in " ".join(day.words)
    assert "New in Cortex" not in " ".join(day.words) and not day.progress.is_over
    assert "What has gone" not in day.words


# -- what has gone ----------------------------------------------------------


def test_what_has_gone_is_said_beside_what_is_new(before: Path) -> None:
    assert what_has_gone(Day(before)) == GONE


@pytest.mark.parametrize(("kept", "said"), [
    (None, ""), ("", ""), ([], ""), (3, ""), ([" ", 4], ""),
    ("example.org", f"You had a site of your own: example.org. Name it {WHERE}"),
    (["example.org", " example.net "], f"You had sites of your own: example.org and example.net. Name them {WHERE}"),
    ([f"{one}.org" for one in "abcdef"], f"You had sites of your own: a.org, b.org, c.org, d.org, e.org and f.org. Name them {WHERE}"),
    ([f"{one}.org" for one in "abcdefghij"], f"You had sites of your own: a.org, b.org, c.org, d.org, e.org, f.org and four more. Name them {WHERE}"),
])
def test_the_sites_of_their_own_are_named(before: Path, kept: Any, said: str) -> None:
    """Nothing takes that list over, and nobody would remember it. The preferences give it back in one
    of several ways."""

    day = Day(before, kept={"auto_distraction_block_custom_domains": kept})
    day.window.apply_others(False)
    assert what_has_gone(day) == f"{GONE} {said}".strip()


def test_they_are_named_only_while_nobody_else_can_read_it(before: Path) -> None:
    """Which sites keep somebody from their work is nobody else's business."""

    day = Day(before, kept=dict(TWO))
    assert what_has_gone(day) == f"{GONE} You had sites of your own. Name them {WHERE}", "nobody knows yet"
    day.window.apply_others(True)
    assert what_has_gone(day) == (
        f"{GONE} You had sites of your own. Others may see this screen, so they are hidden meanwhile."
    )
    day.window.apply_others(False)
    assert "example.org and example.net" in what_has_gone(day)
    day.window.apply_others(True)
    assert "example" not in " ".join(day.words)


def test_it_comes_again_until_they_were_named(before: Path) -> None:
    """Whoever is on a call when they open Cortex for the first time reads them the next time."""

    day = Day(before, kept=dict(TWO))
    day.window.apply_others(True)
    day.press("Go on")
    day.press("Show my day")
    assert day.ended == [""] and not Progress(*files_in(before)).is_over
    again = Day(before, kept=dict(TWO))
    assert again.here == "Focus and strain" and not Progress(*files_in(before)).is_over
    again.window.apply_others(False)
    assert Progress(*files_in(before)).is_over


def test_what_was_never_on_the_screen_was_not_read(before: Path) -> None:
    day = Day(before, show=False, kept=dict(TWO))
    day.window.apply_others(False)
    assert not Progress(*files_in(before)).is_over
    day.window.show()
    pump()
    assert Progress(*files_in(before)).is_over


def test_whoever_had_sites_reads_it_also_if_they_never_got_to_the_end_then(tmp_path: Path) -> None:
    day = Day(tmp_path, kept=dict(TWO))
    day.window.apply_others(False)
    day.press("Begin")
    assert "example.org and example.net" in what_has_gone(day)
    assert "New in Cortex" not in " ".join(day.words) and not day.progress.is_over


@pytest.mark.parametrize("size", [(640, 480), (820, 620)])
def test_the_longest_of_it_has_room(before: Path, size: tuple[int, int]) -> None:
    day = Day(before, kept={"auto_distraction_block_custom_domains": [f"{'long' * 9}{n}.example" for n in range(12)]})
    day.window.resize(*size)
    for others in (True, False):
        day.window.apply_others(others)
        pump()
        assert_nothing_clipped(day.window)
        assert day.buttons() == ["Go on"]


# -- the old one still runs -------------------------------------------------


def test_an_older_cortex_that_still_runs_can_be_quit_from_here(before: Path) -> None:
    """This window is the first that somebody sees after an update. That the other one takes a while
    to go is said for as long."""

    day = Day(before)
    day.store.lose(after("older"))
    pump()
    assert "An older Cortex is still running. What you choose here waits." in day.words
    [edge] = [edge for edge in day.window._edges if edge.isVisible()]
    assert not edge._cut, "every word is there, so nothing says that the page goes on below"
    day.press("Quit the other one")
    assert day.remedies == ["replace"]
    day.store.lose(after("giving way"))
    pump()
    assert "Stopping the other Cortex. What you choose here waits." in day.words
    assert day.buttons() == ["Go on"]
    day.store.hear({"settings": {}})
    pump()
    assert not day.window.away.isVisible()


# -- an editor with the old extension ----------------------------------------


def rows(day: Day) -> dict[str, str]:
    """What can be pressed beside each of them."""

    buttons = [part for part in parts(day.window) if isinstance(part, Button)]
    return {spoken(part): part.words for part in buttons if part.words in ("Connect", "Update")}


def test_an_editor_with_the_old_extension_gets_a_stop_of_its_own(before: Path) -> None:
    """That one cannot speak to this Cortex. Nothing is put into an editor before somebody says so."""

    mac = OneMac({"chrome": SET_UP, "vscode": OLD})
    day = Day(before, mac)
    day.press("Go on")
    assert day.here == "Browser and editor" and "VS Code needs the new extension." in day.words
    assert mac.found["vscode"] == OLD and day.buttons() == ["Go on"]
    day.press("Update")
    assert mac.found["vscode"] == SET_UP and "Connect what you work in." in day.words
    assert "choose “Reload Window”" in " ".join(day.words), "the rest is theirs, and it says what"
    day.programs.hear(talking("vscode"))
    pump()
    assert "VS Code is connected." in day.words
    day.press("Go on")
    assert day.here == "Another Mac"


def test_so_does_one_beside_a_browser_that_is_connected(before: Path) -> None:
    day = Day(before, OneMac({"chrome": SET_UP, "vscode": OLD, "cursor": OLD}))
    day.programs.hear(talking("chrome"))
    day.press("Go on")
    assert "VS Code and Cursor need the new extension." in day.words
    assert not [part for part in parts(day.window) if isinstance(part, Button) and part.kind == "main"]


@pytest.mark.parametrize("found", [{}, {"chrome": NOT_THERE, "vscode": NOT_THERE}, {"chrome": SET_UP, "vscode": SET_UP}])
def test_nobody_else_is_asked_about_browser_and_editor_again(before: Path, found: dict[str, Any]) -> None:
    day = Day(before, OneMac(found))
    day.press("Go on")
    assert day.here == "Another Mac"


def test_whoever_goes_on_without_it_is_asked_once(before: Path) -> None:
    mac = OneMac({"vscode": OLD})
    day = Day(before, mac)
    day.press("Go on")
    day.press("Go on")
    assert day.here == "Another Mac" and 2 in day.progress.done
    day.programs.look()
    pump()
    assert 2 in day.progress.done and spoken(day.window.route.stops[2]) == "Browser and editor, done"
    day.press("Show my day")
    assert day.ended == [""] and Progress(*files_in(before)).is_over


def test_they_are_looked_for_once_cortex_runs(before: Path) -> None:
    """What a browser says of itself is asked of a helper that is started for it, and just now Cortex
    itself wants to start."""

    day = Day(before, OneMac({"vscode": OLD}), show=False)
    day.store.lose(STARTING)
    day.window.show()
    pump()
    assert not day.programs.looked and spoken(day.window.route.stops[2]) == "Browser and editor, done"
    day.store.hear({"settings": {}})
    pump()
    assert day.programs.looked and spoken(day.window.route.stops[NAMES.index("Browser and editor")]) == "Browser and editor"


def test_somebody_new_is_not_looked_at_before_they_come_to_that_stop(tmp_path: Path) -> None:
    day = Day(tmp_path, OneMac({"vscode": OLD}))
    day.press("Begin")
    assert not day.programs.looked
