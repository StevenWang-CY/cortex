"""What the estimate knows is for the person alone. It is not in what Claude is asked, not in a
study, not in a log, and in no document while somebody else can see the screen.

Somebody works in one repository, says that it is hard going, and an error stays. Then everything
that is written or told is searched for it, letter by letter.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.services.llm_engine.client import PlannerError
from cortex.tests.eval.test_study import config as a_study
from cortex.tests.support.mac import Mac
from cortex.tests.support.planner import PlayedPlanner
from cortex.tests.support.played import CHROME, CODE
from cortex.tests.support.programs import Browser, Editor, until
from cortex.tests.support.somebody import DOCS, HERE, MINUTE, PAPER, SHOP

MORNING = round(datetime(2026, 12, 21, 9, tzinfo=UTC).timestamp() * 1000)
IN_WORDS = ("hard going", "one piece", "sooner", "hands rested", "undivided")


class Desk(Mac):
    def __init__(self, folder: Path, **config: Any) -> None:
        super().__init__(
            folder, clock=FakeClock(wall_unix_ms=MORNING, mono_ns=10**15), calendar=HERE, **config
        )
        self.folder = folder
        self.asks_claude = "planner" in config
        self.editor = Editor(self.clock, "/work/shop/src/parser.py", 22, 58, repository=SHOP)
        self.browser = Browser(self.clock, DOCS, PAPER)

    async def works(self) -> None:
        await self.begins(self.editor, self.browser)
        await self.chooses(offer_breaks="never")
        if self.asks_claude:
            await self.switches_claude_on()
            await self.says_go_ahead(code=True)
        self.editor.comes_to_the_front()
        await self.passes(20 * MINUTE)
        self.editor.comes_to_the_front(gone=True)
        self.played.front = CHROME
        self.browser.comes_to_the_front(PAPER.title)
        await self.passes(4 * MINUTE)
        self.browser.comes_to_the_front()
        self.played.front = CODE
        self.editor.comes_to_the_front()
        self.window.say("SAID_ACT", word="hard")
        await self.passes(20 * MINUTE)
        self.touched = 4.0
        self.editor.finds("Expected 1 argument", 44, source="Pyright", code="reportCallIssue")
        await self.passes(7.5 * MINUTE)
        self.touched = 12.0
        await self.passes(MINUTE / 6)

    @property
    def digests(self) -> list[str]:
        """What stands for each thing in the rows of the estimate."""

        names = [self.parts.names.digest(name) for name in (SHOP, PAPER.site)]
        kept = self.kept_in("estimate")
        assert names[0] in kept and SHOP not in kept, "that is what this test looks for"
        return names

    def kept_in(self, *names: str) -> str:
        """Every value in the tables that are called something like this."""

        with closing(sqlite3.connect(self.folder / "cortex.sqlite3")) as there:
            tables = [name for (name,) in there.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            found = [name for name in tables if name.startswith(names)]
            assert found, names
            return "\n".join(str(row) for name in found for row in there.execute(f"SELECT * FROM {name}"))


async def test_claude_is_told_of_the_error_and_not_of_them(tmp_path: Path) -> None:
    claude = PlayedPlanner(PlannerError("no_step", went=True))
    desk = Desk(tmp_path, planner=claude)
    await desk.works()
    why = " ".join(desk.window.card.why)
    assert "Sooner than usual" in why and "until your hands rested" in why
    [asked] = claude.sent
    assert "The same error" in asked.words
    for word in (*IN_WORDS, "hard", SHOP, *desk.digests):
        assert word not in asked.words, word
    await desk.ends()


async def test_a_study_hears_nothing_of_it(tmp_path: Path) -> None:
    desk = Desk(tmp_path, eval=a_study())
    await desk.works()
    kept = desk.kept_in("policy", "research", "intervention")
    assert "same error" in kept, "somebody has drawn"
    for word in (*IN_WORDS, "hard", SHOP, *desk.digests):
        assert word not in kept, word
    await desk.ends()


async def test_no_log_says_anything_of_it(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    desk = Desk(tmp_path)
    await desk.works()
    digests = desk.digests
    desk.window.say("FORGET_FOCUS", "question_1")
    await desk.window.hears("FORGET_FOCUS")
    await desk.ends()
    said = "\n".join(record.getMessage() for record in caplog.records)
    assert "desktop is there" in said
    for word in (*IN_WORDS, "hard", SHOP, "parser.py", *digests):
        assert word not in said, word


async def test_whoever_else_sees_the_screen_reads_when_they_worked_and_no_more(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    await desk.works()
    for page in ("focus", "interruptions"):
        desk.window.say("PAGE_WATCH", page=page, on=True)
    await desk.window.hears("SPOKEN_VIEW")
    assert "hard going" in str(desk.window.heard)
    desk.played.mirrored = True
    desk.window.heard.clear()
    desk.parts.today.changed()
    await until(lambda: desk.window.told("DAY_VIEW"))
    desk.window.say("REQUEST_DAYS")
    await desk.window.hears("DAYS_VIEW")
    desk.parts.pages.tell()
    await until(lambda: desk.window.told("SPOKEN_VIEW"))
    told, table = str(desk.window.heard), desk.window.day.table
    for word in (*IN_WORDS, "the same error", SHOP, "parser", *desk.digests):
        assert word not in told, word
    assert table.strokes and not any(stroke.weight for stroke in table.strokes)
    assert not table.underlined and not table.parts
    await desk.ends()
