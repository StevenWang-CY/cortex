"""Cortex is ended in one place and started in another, and everybody else is there all the while."""

from __future__ import annotations

from datetime import datetime

from cortex.tests.support.desktop import until
from cortex.tests.support.somebody import at_the_keys
from cortex.tests.together.conftest import Begin
from cortex.tests.together.said import Table

GONE = ("Cortex isn’t running on this Mac.", "Your day so far is kept.")


def test_whoever_ends_it_in_the_browser_starts_it_there_and_it_is_still_paused(begin: Begin) -> None:
    whole = begin(datetime(2026, 12, 14, 8, 50))
    whole.everybody_comes()
    beside, table = whole.beside, Table(whole)
    beside.new_tab("newtab")
    beside.in_the_editor("opens", file="src/parser.py", line=40)
    beside.in_the_editor("focus", on=True)
    whole.app.window.today.goal_set.emit("Write the parser")
    until(lambda: whole.day.title == "Write the parser", 10)
    whole.hands(at_the_keys(1))
    whole.passes(22)
    beside.popup()
    beside.presses("popup", "Pause", "Until I say")
    beside.closes("popup")
    until(lambda: whole.day.quieted is not None, 10)
    before = table.looks("she has worked for twenty-two minutes, and pauses")

    beside.popup()
    beside.presses("popup", "Quit Cortex")
    until(lambda: whole.app.is_over, 20)
    until(lambda: GONE[0] in beside.browser()["mark"], 10)
    for name in ("popup", "newtab", "panel"):
        page = beside.page_when(name, lambda page: all(words in page.text for words in GONE))
        assert page.buttons == ("Start Cortex",), name
    [bar] = beside.editor()["bar"]
    assert (bar["text"], bar["tooltip"]) == ("Cortex isn’t running", GONE[0])
    # It has ended by itself. The native host only has to see that the process is gone.
    assert beside.wanted == ["stop"]

    beside.presses("popup", "Start Cortex")
    until(lambda: beside.wanted == ["stop", "start"], 10)
    for name in ("popup", "newtab"):
        beside.page_when(name, lambda page: "Starting Cortex." in page.text)
    beside.closes("popup")
    whole.is_opened_again()
    after = table.looks("it is there again, and still paused")
    assert after.day.title == before.day.title and after.day.quieted == before.day.quieted
    assert after.day.table.strokes == before.day.table.strokes
    beside.presses("panel", "Resume")
    until(lambda: whole.day.quieted is None, 10)
    whole.passes(1)
    table.looks("she goes on in the editor")
    assert whole.day.title == "Write the parser"
    assert beside.wanted == ["stop", "start"], "once is enough"
    assert beside.complaints() == []
