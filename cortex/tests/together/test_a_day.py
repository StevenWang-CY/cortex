"""One person at one Mac, from the first start of Cortex to the next morning."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime

import pytest
from PySide6.QtCore import QTimer

from cortex.apps.desktop_shell.views.breathing import screen as breathing
from cortex.tests.support.desktop import passes, until
from cortex.tests.support.played import CHROME, CODE, ZOOM
from cortex.tests.support.settings import button
from cortex.tests.support.somebody import at_the_keys, now_and_then
from cortex.tests.together.conftest import Begin
from cortex.tests.together.said import Table
from cortex.tests.together.whole import Whole

MONDAY = datetime(2026, 12, 14, 8, 50)
PARSER, LEXER, README = "src/parser.py", "src/lexer.py", "README.md"
FORUM, LECTURE = "https://forum.example/threads", "https://www.youtube.com/watch?v=1"


def test_a_day(begin: Begin, monkeypatch: pytest.MonkeyPatch) -> None:
    whole = begin(MONDAY, first=True)
    monkeypatch.setattr(breathing, "SYSTEM_CLOCK", whole.clock)
    table = Table(whole)
    try:
        for chapter in (
            the_first_start, a_goal, the_same_error, a_site_of_her_own, somewhere_else, staying_on_it,
            a_call, a_pause, a_break, after_lunch, the_afternoon, the_evening, the_next_morning,
        ):  # fmt: skip
            chapter(whole, table)
    finally:
        table.writes_down("a day")
    assert whole.beside.complaints() == []
    log = whole.beside.editor()["log"]
    assert not [line for line in log if line.startswith(("warn", "error"))]


# -- in the morning ---------------------------------------------------------------------


def the_first_start(whole: Whole, table: Table) -> None:
    windows = whole.app.life.windows
    first = windows.first_day
    assert first is not None
    for words in ("Begin", "Go on"):
        _presses_on(whole, words)
    whole.everybody_comes()
    for words in ("Go on", "Go on without it", "Show my day"):
        _presses_on(whole, words)
    until(lambda: windows.first_day is None)
    whole.beside.new_tab("newtab")
    moment = table.looks("the first day is over, and nothing has happened yet")
    assert moment.day.title == "What are you working on?"


def a_goal(whole: Whole, table: Table) -> None:
    beside = whole.beside
    beside.in_the_editor("opens", file=PARSER, line=40)
    beside.in_the_editor("focus", on=True)
    beside.popup()
    beside.presses("popup", "What are you working on?")
    beside.writes("popup", "Write the parser")
    until(lambda: whole.day.title == "Write the parser", 10)
    beside.closes("popup")
    table.looks("she writes a goal into the popup")
    whole.hands(at_the_keys(1))
    whole.passes(25)
    beside.in_the_editor("saves")
    moment = table.looks("twenty-five minutes in the editor")
    assert moment.day.detail.startswith("Twenty-")


def the_same_error(whole: Whole, table: Table) -> None:
    """The card, the tab that it opens, and Undo two minutes later on another surface."""

    beside = whole.beside
    beside.in_the_editor("finds", message="Expected 1 positional argument", line=44, code="reportCallIssue")
    whole.passes(3)
    beside.in_the_editor("ran", code=1)
    whole.passes(5)
    _waits_for_a_card(whole)
    moment = table.looks("the same error for eight minutes")
    assert moment.suggestion is not None and "The same error" in moment.suggestion.title
    before = beside.browser()["tabs"]
    _presses_on_the_card(whole, "Open it")
    until(lambda: _phase(whole) == "done", 10)
    table.looks("she presses Open it on the card")
    [opened] = [tab for tab in beside.browser()["tabs"] if tab not in before]
    assert "pyright" in opened and "reportCallIssue" in opened
    whole.mac.front = CHROME
    whole.hands(now_and_then(2, 6, 20))
    whole.passes(2)
    table.looks("two minutes later, on that page")
    beside.popup()
    beside.presses("popup", "Undo")
    until(lambda: _phase(whole) == "undone", 10)
    beside.closes("popup")
    table.looks("she presses Undo in the popup")
    assert beside.browser()["tabs"] == before, "and the tab is gone"
    whole.mac.front = CODE
    beside.in_the_editor("solves")
    whole.hands(at_the_keys(3))
    whole.passes(12)


def a_site_of_her_own(whole: Whole, table: Table) -> None:
    """Nobody but her knows that it keeps her from her work."""

    beside = whole.beside
    beside.popup()
    beside.presses("popup", "Stay on this", "Eleven sites will wait.", "Let it wait")
    # Nothing was written there yet, so that press has only brought the cursor.
    beside.writes("popup", "forum.example")
    beside.presses("popup", "Done")
    beside.page_when("popup", lambda page: "Twelve sites will wait." in page.buttons)
    beside.presses("popup", "Never mind")
    beside.closes("popup")


def somewhere_else(whole: Whole, table: Table) -> None:
    beside = whole.beside
    beside.opens("forum", FORUM)
    beside.goes_to("forum")
    # The browser says a second later where somebody has gone.
    passes(1.1)
    whole.mac.front = CHROME
    whole.hands(now_and_then(4, 6, 25))
    whole.passes(10)
    _waits_for_a_card(whole)
    moment = table.looks("ten minutes on the site that she has named")
    assert moment.suggestion is not None and moment.suggestion.title.endswith("on forum.example.")
    beside.presses("panel", "Not now")
    until(lambda: whole.suggestion is None, 10)
    moment = table.looks("she presses Not now in the editor")
    assert moment.day.quieted is not None and moment.day.quieted.kind == "quiet"
    beside.closes("forum")


def staying_on_it(whole: Whole, table: Table) -> None:
    beside = whole.beside
    beside.popup()
    beside.presses("popup", "Stay on this", "25 min")
    beside.closes("popup")
    beside.opens("away", LECTURE)
    passes(0.5)
    moment = table.looks("she stays on this, and a site has to wait", "away")
    [until_when] = re.findall(r"YouTube can wait until (\d+:\d+)", moment.pages["away"].text)
    assert f"wait until {until_when}" in moment.pages["popup"].text
    beside.presses("away", "Always let this site through")
    until(lambda: LECTURE in beside.browser()["tabs"], 10)
    beside.closes("away")
    whole.mac.front = CODE
    whole.hands(at_the_keys(5))
    whole.passes(16)
    moment = table.looks("a quarter of an hour later the quiet is over")
    assert moment.day.quieted is None


# -- before noon ----------------------------------------------------------------------------


def a_call(whole: Whole, table: Table) -> None:
    beside, mac = whole.beside, whole.mac
    mac.front, mac.on_a_call = ZOOM, True
    beside.in_the_editor("focus", on=False)
    whole.hands(now_and_then(6, 6, 55))
    whole.passes(1)
    moment = table.looks("a call has begun")
    assert moment.day.hide_words, "a call can show the screen to others"
    whole.passes(19)
    mac.on_a_call, mac.front = False, CODE
    beside.in_the_editor("focus", on=True)
    whole.hands(at_the_keys(7))
    whole.passes(1)
    moment = table.looks("the call is over")
    assert moment.day.title == "Write the parser"
    mac.mirrored = True
    whole.passes(1)
    moment = table.looks("others see the screen")
    assert not any("parser" in " ".join(words) for words in moment.places.values())
    mac.mirrored = False
    whole.passes(1)


def a_pause(whole: Whole, table: Table) -> None:
    beside = whole.beside
    beside.popup()
    beside.presses("popup", "Pause", "1 hour")
    beside.closes("popup")
    until(lambda: whole.day.quieted is not None, 10)
    moment = table.looks("she pauses in the popup")
    assert moment.day.title.startswith("Paused until ")
    whole.passes(12)
    after = table.looks("twelve minutes later it is still paused")
    assert after.day.title == moment.day.title
    menu = whole.app.life.windows.menu
    assert menu is not None
    menu.menu.aboutToShow.emit()
    menu.resume.trigger()
    menu.menu.aboutToHide.emit()
    until(lambda: whole.day.quieted is None, 10)
    whole.passes(1)
    table.looks("she goes on in the menu bar")


def a_break(whole: Whole, table: Table) -> None:
    whole.passes(60)
    _waits_for_a_card(whole, 100)
    moment = table.looks("it is time for a break")
    assert moment.suggestion is not None and moment.suggestion.title.endswith("without a break.")
    whole.hands()
    _breathes(whole, table)
    table.looks("after five minutes of breathing")


def _breathes(whole: Whole, table: Table) -> None:
    """The screen for it has a loop of its own, so whatever goes on meanwhile begins in there."""

    windows = whole.app.life.windows
    went_wrong: list[BaseException] = []

    def meanwhile() -> None:
        there = windows._breathing
        if there is None or there._loop is None:
            QTimer.singleShot(50, meanwhile)
            return
        try:
            table.looks("while she breathes")
            assert whole._loop is not None
            passed = asyncio.run_coroutine_threadsafe(whole._passes(305), whole._loop)
            until(passed.done, 30)
            passed.result()
        except BaseException as error:
            went_wrong.append(error)
            there.close()

    QTimer.singleShot(600, meanwhile)
    _presses_on_the_card(whole, "Breathe for five")
    until(lambda: windows._breathing is not None and windows._breathing._loop is None, 60)
    if went_wrong:
        raise went_wrong[0]


# -- the rest of the day ------------------------------------------------------------------------


def after_lunch(whole: Whole, table: Table) -> None:
    mac, beside = whole.mac, whole.beside
    mac.locked = True
    whole.passes(45)
    mac.locked = False
    mac.is_typed_on()
    beside.in_the_editor("opens", file=LEXER, line=12)
    whole.hands(at_the_keys(8))
    whole.passes(1)
    table.looks("she is back from lunch")
    whole.passes(4)
    beside.opens("lecture", LECTURE)
    beside.goes_to("lecture")
    passes(1.1)
    mac.front = CHROME
    whole.hands(now_and_then(10, 6, 25))
    whole.passes(22)
    moment = table.looks("she watches a lecture on a site that is always let through")
    assert moment.suggestion is None, "after twenty minutes of any other video she would be asked"
    beside.closes("lecture")
    mac.front = CODE


def the_afternoon(whole: Whole, table: Table) -> None:
    whole.hands(at_the_keys(11))
    whole.passes(40)
    moment = table.looks("forty minutes more, in another file")
    assert len(moment.day.table.strokes) >= 2


def the_evening(whole: Whole, table: Table) -> None:
    button(whole.app.window, "End the day").click()
    until(lambda: whole.day.quieted is not None, 10)
    moment = table.looks("she ends the day")
    begin = moment.day.begin
    # In the last three hours she was longer in the other file, but this is where she stops.
    assert begin is not None and begin.title.startswith("lexer.py")
    whole.beside.presses("newtab", f"{begin.title} {begin.detail}")
    until(lambda: whole.day.begin is not None and whole.day.begin.note is not None, 10)
    table.looks("tomorrow begins there")


def the_next_morning(whole: Whole, table: Table) -> None:
    mac = whole.mac
    mac.locked = True
    whole.hands()
    whole.passes(5)
    whole.clock.sleep(17 * 3_600_000)
    mac.locked = False
    mac.is_typed_on()
    whole.beside.in_the_editor("opens", file=README, line=5)
    whole.hands(at_the_keys(9))
    whole.passes(0.2)
    moment = table.looks("the next morning")
    [row] = [row for row in moment.day.pick_up if row.title.startswith("lexer.py")]
    whole.beside.presses("newtab", f"{row.title} {row.detail}")
    until(lambda: _phase(whole) == "done", 10)
    table.looks("she goes on where she wanted to begin")
    assert "[lexer.py:12]" in whole.beside.editor()["files"]


# -- what goes with it -----------------------------------------------------------------------------


def _presses_on(whole: Whole, words: str) -> None:
    """The button at the foot of the first run that says this."""

    first = whole.app.life.windows.first_day
    assert first is not None
    until(lambda: any(one.isVisible() and one.words == words for one in (first.main, first.aside)))
    next(one for one in (first.main, first.aside) if one.isVisible() and one.words == words).click()


def _presses_on_the_card(whole: Whole, words: str) -> None:
    """They read it first. Whatever comes sooner was meant for the window behind it."""

    passes(0.45)
    assert whole.app.card is not None
    button(whole.app.card, words).click()


def _phase(whole: Whole) -> str:
    return "" if whole.suggestion is None else whole.suggestion.phase


def _waits_for_a_card(whole: Whole, minutes: float = 6) -> None:
    """It comes at a moment when hands rest."""

    for _ in range(round(4 * minutes)):
        if whole.app.card is not None and whole.app.card.isVisible():
            return
        whole.passes(0.25)
    raise AssertionError(f"no card came until {whole.now}")
