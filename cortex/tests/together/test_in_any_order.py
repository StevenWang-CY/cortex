"""Somebody who presses whatever there is, on whichever surface, and does other things in between.

After each step all surfaces have to say the same, nothing may wait for ever, and whatever was pressed
has to show somewhere. A number is a person, and does the same each time:

    SEEDS=1,2,3 STEPS=60 pytest cortex/tests/together/test_in_any_order.py
"""

from __future__ import annotations

import os
import random
import time
from collections.abc import Callable
from datetime import datetime

import pytest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.libs.schemas.realtime import BreathingDone
from cortex.tests.support.desktop import passes, until
from cortex.tests.support.played import CHROME, CODE, TERMINAL, ZOOM
from cortex.tests.support.somebody import at_the_keys, now_and_then
from cortex.tests.together.beside import Page
from cortex.tests.together.conftest import Begin
from cortex.tests.together.said import Moment, Table
from cortex.tests.together.whole import FILES, Whole

SEEDS = [int(seed) for seed in os.environ.get("SEEDS", "3").split(",")]
STEPS = int(os.environ.get("STEPS", "25"))
GOALS = ("Write the parser", "Answer the reviewers", "写解析器的第三章", "Migrate the database before Friday")
SITES = {
    "a site": "https://www.reddit.com/r/cats", "a video": "https://www.youtube.com/watch?v=1",
    "a page about code": "https://docs.python.org/3/library/stdtypes.html",
    "letters": "https://mail.google.com/mail/u/0", "a page": "https://letter.test/a",
}  # fmt: skip
ERRORS = (
    ("Expected 1 positional argument", 44, "reportCallIssue"),
    ('"count" is not defined', 86, "reportUndefinedVariable"),
)
ELSEWHERE = ("Open Cortex", "Quit Cortex", "Settings…", "Show the log")
"""These end the story, or lead to another page of the window."""


@pytest.mark.parametrize("seed", SEEDS)
def test_whatever_somebody_presses_everybody_says_the_same(begin: Begin, seed: int) -> None:
    whole = begin(datetime(2026, 12, 14, 8, 50))
    whole.everybody_comes()
    whole.app.life._cortex.breathe = lambda asked: BreathingDone(  # type: ignore[method-assign]
        elapsed_seconds=300, completed=True
    )
    whole.beside.new_tab("newtab")
    whole.beside.in_the_editor("opens", file="src/parser.py", line=40)
    whole.beside.in_the_editor("focus", on=True)
    whole.hands(at_the_keys(seed))
    whole.passes(1)
    table, them = Table(whole), Somebody(whole, random.Random(seed))
    before, in_vain = table.looks("nobody has pressed anything yet"), []
    try:
        for _ in range(STEPS):
            them.expects = False
            outside = them.outside()
            if (step := them.does_something()) is not None:
                until(lambda: not them.waits, 10)
                after = table.looks(step)
                if them.expects and _shows(before) == _shows(after) and outside == them.outside():
                    in_vain.append(step)
                before = after
    finally:
        table.writes_down(f"in any order {seed}")
    assert in_vain == [], "a button that does nothing"
    assert whole.beside.complaints() == []


def _shows(moment: Moment) -> object:
    """All that somebody can see of it."""

    return moment.places, moment.bar, moment.mark


class Somebody:
    def __init__(self, whole: Whole, dice: random.Random) -> None:
        self._whole, self._beside, self._dice = whole, whole.beside, dice
        self._tabs: list[str] = []
        self.expects = False
        """They have pressed something, and it has to show somewhere."""

    def outside(self) -> object:
        """The tabs of the browser, and the files of the editor."""

        return self._beside.browser()["tabs"], self._beside.editor()["files"]

    @property
    def waits(self) -> bool:
        """What they have pressed has not come to anything yet."""

        view = self._whole.suggestion
        return view is not None and view.phase in ("working", "undoing")

    def does_something(self) -> str | None:
        """What it was, in words, or ``None`` if there was nothing to press."""

        ways: dict[Callable[[], str | None], int] = {
            self._waits_a_while: 5, self._presses: 9, self._goes_somewhere: 3, self._writes_code: 3,
            self._browses: 3, self._is_looked_at: 1,
        }  # fmt: skip
        return self._dice.choices([*ways], [*ways.values()])[0]()

    # -- without a press ------------------------------------------------------------

    def _waits_a_while(self) -> str:
        minutes = self._dice.choice([0.2, 0.5, 1, 2, 4, 9, 12, 16, 31, 55])
        self._whole.passes(minutes)
        return f"{minutes} minutes pass"

    def _goes_somewhere(self) -> str:
        mac, seed = self._whole.mac, self._dice.randrange(10_000)
        where = self._dice.choice(["editor", "editor", "browser", "terminal", "nowhere", "call"])
        mac.front = {"browser": CHROME, "terminal": TERMINAL, "call": ZOOM}.get(where, CODE)
        mac.on_a_call = where == "call"
        self._beside.in_the_editor("focus", on=mac.front == CODE)
        reads = where in ("browser", "call")
        hands = now_and_then(seed, 6, 40) if reads else at_the_keys(seed)
        self._whole.hands(iter(()) if where == "nowhere" else hands)
        return f"they go to: {where}"

    def _writes_code(self) -> str:
        what = self._dice.choice(["opens", "finds", "finds", "solves", "ran", "saves"])
        if what == "opens":
            name = self._dice.choice([*FILES])
            self._beside.in_the_editor("opens", file=name, line=self._dice.randrange(1, FILES[name]))
            return f"in the editor they open {name}"
        if what == "finds":
            said, line, code = self._dice.choice(ERRORS)
            self._beside.in_the_editor("solves")
            self._beside.in_the_editor("opens", file="src/parser.py", line=line - 3)
            self._beside.in_the_editor("finds", message=said, line=line, code=code)
            return f"there is an error in line {line}"
        self._beside.in_the_editor(what, **({"code": self._dice.randrange(2)} if what == "ran" else {}))
        return f"in the editor: {what}"

    def _browses(self) -> str:
        if self._tabs and self._dice.random() < 0.4:
            name = self._tabs.pop(self._dice.randrange(len(self._tabs)))
            self._beside.closes(name)
            what = f"they close {name}"
        else:
            name = self._dice.choice([*SITES])
            what = f"they go to {name}"
            if name in self._tabs:
                self._beside.goes_to(name)
            else:
                self._beside.opens(name, SITES[name])
                self._tabs.append(name)
        # The browser says a second later where somebody has gone.
        passes(1.05)
        return what

    def _is_looked_at(self) -> str:
        mac = self._whole.mac
        mac.mirrored = not mac.mirrored
        self._whole.passes(0.5)
        return "others see the screen" if mac.mirrored else "nobody else sees the screen any more"

    # -- a press ----------------------------------------------------------------------

    def _presses(self) -> str | None:
        where = self._dice.choice(
            ["popup", "popup", "newtab", "panel", "panel", "window", "window", "card", "menu"]
        )
        if where in ("popup", "newtab", "panel"):
            return self._on_a_page(where)
        return {"window": self._in_the_window, "card": self._on_the_card, "menu": self._in_the_menu}[where]()

    def _on_a_page(self, name: str) -> str | None:
        beside = self._beside
        if name == "popup":
            beside.popup()
            passes(0.1)
        try:
            before = beside.page(name)
            if not (there := [one for one in before.buttons if _can_be_pressed(one)]):
                return None
            words = self._dice.choice(there)
            try:
                beside.presses(name, words)
            except AssertionError:
                assert words not in beside.page(name).buttons, f"{words!r} cannot be pressed: {name}"
                return f"{name}: {words!r} has gone before they could press it"
            now = self._what_comes_of_it(name, before)
            opened = [one for one in now.buttons if one not in before.buttons]
            if "Never mind" not in opened:
                self.expects = now == before
                return f"{name}: {words!r}"
            return f"{name}: {words!r}, and {self._answers(name, opened)}"
        finally:
            if name == "popup":
                beside.closes("popup")

    def _what_comes_of_it(self, name: str, before: Page) -> Page:
        """On a busy Mac it takes its time. A page that stays as it was has not answered."""

        end = time.monotonic() + 3
        passes(0.1)
        while (now := self._beside.page(name)) == before and time.monotonic() < end:
            passes(0.05)
        return now

    def _answers(self, name: str, choices: list[str]) -> str:
        """A question has opened on that page."""

        if "Set the goal" in choices and self._dice.random() < 0.7:
            goal = self._dice.choice(GOALS)
            self._beside.writes(name, goal)
            passes(0.2)
            return f"writes {goal!r}"
        words = "Never mind" if "Set the goal" in choices else self._dice.choice(choices)
        self._beside.presses(name, words)
        passes(0.2)
        return repr(words)

    def _in_the_window(self) -> str | None:
        window = self._whole.app.window
        window.show_place("today")
        today = window.today
        if (one := self._one_of(today)) is None:
            return None
        words = one.words
        one.click()
        passes(0.05)
        if today.foot.pause.is_open:
            answer = self._dice.choice(today.foot.pause.choices)
            chosen = answer.words
            answer.click()
            self.expects = chosen != "Never mind"
            return f"window: {words!r}, and {chosen!r}"
        if today.goal.field is not None:
            goal = self._dice.choice(GOALS)
            line = today.goal.field.line
            line.clear()
            line.insert(goal)
            line.returnPressed.emit()
            return f"window: {words!r}, and writes {goal!r}"
        self.expects = True
        return f"window: {words!r}"

    def _on_the_card(self) -> str | None:
        card = self._whole.app.card
        if card is None or not card.isVisible():
            return None
        # They read it first. Whatever comes sooner was meant for the window behind it.
        passes(0.45)
        if (one := self._one_of(card)) is None:
            return None
        words = one.words
        one.click()
        self.expects = True
        return f"card: {words!r}"

    def _in_the_menu(self) -> str | None:
        found = self._whole.app.life.windows.menu
        assert found is not None
        found.menu.aboutToShow.emit()
        rows = [*found.menu.actions(), *(found.pause.actions() if found.pause.menuAction().isVisible() else ())]
        rows = [
            row for row in rows
            if row.isVisible() and row.isEnabled() and row.menu() is None and row not in found.title
            and row.text() and _can_be_pressed(row.text())
        ]  # fmt: skip
        row = self._dice.choice(rows) if rows else None
        found.menu.aboutToHide.emit()
        if row is None:
            return None
        words = row.text()
        row.trigger()
        self.expects = True
        return f"menu: {words!r}"

    def _one_of(self, window: QWidget) -> Pressable | None:
        there = [
            one for one in window.findChildren(Pressable)
            if one.isVisible() and one.isEnabled() and one.words and _can_be_pressed(one.words)
        ]  # fmt: skip
        return self._dice.choice(there) if there else None


def _can_be_pressed(words: str) -> bool:
    return not words.endswith("(off)") and not words.startswith(ELSEWHERE)
