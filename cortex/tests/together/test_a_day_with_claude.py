"""The same person with Claude switched on. A small server on this Mac answers in its place."""

from __future__ import annotations

from datetime import datetime

import pytest

from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.settings.claude import ClaudePage
from cortex.tests.support.claude import ANSWER, KEY, Reply, Server, message, text
from cortex.tests.support.desktop import until
from cortex.tests.support.played import CODE
from cortex.tests.support.settings import button, control_of
from cortex.tests.support.somebody import at_the_keys
from cortex.tests.together.conftest import Begin
from cortex.tests.together.said import Table
from cortex.tests.together.whole import Whole

MONDAY = datetime(2026, 12, 14, 8, 50)
PARSER = "src/parser.py"
IT_WORKS = Reply({"id": "claude", "type": "model"})
FROM_CLAUDE = ANSWER["headline"]
LATE = 9.0
"""Seconds. Nobody waits for longer than eight."""
A_LOT = {"input_tokens": 400_000, "output_tokens": 4_000}
"""More than half a dollar."""


def test_a_day_with_claude(begin: Begin, claude: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Asking, "UNREAD_MS", 0)
    whole = begin(MONDAY, claude=claude)
    whole.everybody_comes()
    whole.beside.new_tab("newtab")
    # Of an error that was there before the file was open, nobody speaks.
    whole.beside.in_the_editor("opens", file=PARSER, line=40)
    whole.beside.in_the_editor("focus", on=True)
    whole.app.window.today.goal_set.emit("Write the parser")
    until(lambda: whole.day.title == "Write the parser", 10)
    table = Table(whole)
    try:
        for chapter in (
            each_request_is_read_first, a_standing_yes, an_answer_that_is_late, an_answer_that_is_none,
            the_limit,
        ):  # fmt: skip
            chapter(whole, table, claude)
    finally:
        table.writes_down("a day with claude")
    assert whole.beside.complaints() == []


def each_request_is_read_first(whole: Whole, table: Table, claude: Server) -> None:
    app = whole.app
    app.window.show_place("settings", "claude")
    control_of(app.window, "Let Claude write").click()
    app.reads("Claude needs a key.")
    claude.replies = [IT_WORKS]
    page = app.window.findChild(ClaudePage)
    assert page is not None
    page.key.field.line.line.setText(KEY)
    button(app.window, "Keep it").click()
    app.reads("Claude is asked when you want it.")
    app.window.show_place("today")
    whole.hands(at_the_keys(1))
    whole.passes(15)

    _an_error(whole, "Expected 1 positional argument", 44, "reportCallIssue")
    moment = table.looks("the same error, and Claude could be asked")
    assert "Ask Claude" in moment.pages["popup"].buttons and _asked(claude) == []
    whole.beside.popup()
    whole.beside.presses("popup", "Ask Claude")
    windows = app.life.windows
    until(lambda: windows._request is not None and windows._request.isVisible(), 10)
    whole.beside.closes("popup")
    moment = table.looks("she reads what Claude would get")
    assert moment.places["card"] == () and _asked(claude) == [], "nothing has gone yet"

    claude.replies = [Reply(message(), after=0.5)]
    request = windows.request
    send = button(request, "Send it once")
    until(lambda: send.isEnabled() and not send.busy, 10)
    send.click()
    until(lambda: not request.isVisible() and _title(whole) == FROM_CLAUDE, 15)
    moment = table.looks("Claude has answered")
    assert "Written by Claude." in moment.pages["panel"].text
    [question] = _asked(claude)
    assert "Expected 1 positional argument" in question and str(whole.work) not in question
    _presses_in_the_panel(whole, "Open it")
    table.looks("she takes it, in the editor")
    whole.passes(6)


def a_standing_yes(whole: Whole, table: Table, claude: Server) -> None:
    app = whole.app
    app.window.show_place("settings", "claude")
    app.reads("Read an example")
    button(app.window, "Read an example").click()
    app.reads("An example of what Claude would get.")
    button(app.window, "Go ahead").click()
    app.reads("Claude is asked beforehand.")
    app.window.show_place("today")
    whole.passes(30)
    table.looks("from now on nobody shows her a request")


def an_answer_that_is_late(whole: Whole, table: Table, claude: Server) -> None:
    before, headline = len(_asked(claude)), "This came after nine seconds."
    claude.replies = [Reply(message(text({**ANSWER, "headline": headline})), after=LATE)]
    _an_error(whole, 'Cannot access attribute "kind" for class "None"', 61, "reportOptionalMemberAccess")
    assert len(_asked(claude)) == before + 1
    moment = table.looks("the answer does not come in time")
    assert moment.suggestion is not None and moment.suggestion.title.startswith("The same error")
    whole.passes(0.5)
    moment = table.looks("it would be there by now, and changes nothing any more")
    assert moment.suggestion is not None and moment.suggestion.title.startswith("The same error")
    _presses_in_the_panel(whole, "Not now")
    whole.passes(40)


def an_answer_that_is_none(whole: Whole, table: Table, claude: Server) -> None:
    before = len(_asked(claude))
    claude.replies = [Reply(message(text("I am sorry, but I cannot help with that.")))] * 3
    _an_error(whole, '"count" is not defined', 86, "reportUndefinedVariable")
    assert len(_asked(claude)) == before + 2, "once more, and not for ever"
    moment = table.looks("the answer makes no sense")
    assert moment.suggestion is not None and moment.suggestion.title.startswith("The same error")
    # Of three that are put away in a row nothing more would come for two days.
    _presses_in_the_panel(whole, "Open it")
    whole.passes(40)


def the_limit(whole: Whole, table: Table, claude: Server) -> None:
    app = whole.app
    app.life.windows._shared.store.change("dollars_a_day", 0.5)
    claude.replies = [Reply(message(usage=A_LOT))]
    _an_error(whole, 'Argument of type "None" is not assignable', 101, "reportArgumentType")
    moment = table.looks("an answer that takes all that was left")
    assert moment.suggestion is not None and moment.suggestion.title == FROM_CLAUDE
    _presses_in_the_panel(whole, "Not now")
    app.window.show_place("settings", "claude")
    app.reads("Claude is at its limit.")
    app.window.show_place("today")
    whole.passes(40)
    before = len(_asked(claude))
    _an_error(whole, 'Import "shop" could not be resolved', 121, "reportMissingImports")
    assert len(_asked(claude)) == before, "nothing goes there any more"
    moment = table.looks("the limit is reached, and Cortex writes by itself")
    assert moment.suggestion is not None and moment.suggestion.title.startswith("The same error")


# -- what goes with it ---------------------------------------------------------------------


def _asked(claude: Server) -> list[str]:
    """What has gone to Claude, a text for each time."""

    return [str(one.body["messages"][0]["content"]) for one in claude.seen if one.method == "POST"]


def _an_error(whole: Whole, said: str, line: int, code: str) -> None:
    """She has it in sight for as long as it takes, and runs into it. Then there is a card."""

    beside = whole.beside
    whole.mac.front = CODE
    beside.in_the_editor("solves")
    beside.in_the_editor("opens", file=PARSER, line=line - 4)
    beside.in_the_editor("focus", on=True)
    beside.in_the_editor("finds", message=said, line=line, code=code)
    whole.hands(at_the_keys(line))
    whole.passes(2)
    beside.in_the_editor("ran", code=1)
    whole.passes(6)
    # It comes at a moment when her hands rest.
    for _ in range(150):
        view = whole.suggestion
        if view is not None and view.phase == "proposed" and whole.app.card and whole.app.card.isVisible():
            return
        whole.passes(0.1)
    raise AssertionError(f"no card came until {whole.now}")


def _presses_in_the_panel(whole: Whole, words: str) -> None:
    """And it is over: somebody has taken it, or has put it away."""

    whole.beside.presses("panel", words)
    until(lambda: whole.suggestion is None or whole.suggestion.phase == "done", 10)


def _title(whole: Whole) -> str:
    return "" if whole.suggestion is None else whole.suggestion.title
