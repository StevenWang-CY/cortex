"""The place "Days" with the real daemon behind it: what one asks, the other answers."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.libs.schemas.realtime import SessionsReply
from cortex.libs.schemas.views import DaysView
from cortex.services.keeping import local_time
from cortex.tests.support.desktop import pump
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import until
from cortex.tests.support.reading import read

MINUTE = 60.0


@pytest.fixture
async def mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Mac]:
    """Wherever this runs, it is early in the evening there."""

    monkeypatch.setattr(local_time, "_WHERE", "/usr/share/zoneinfo/Europe/Berlin")
    monkeypatch.setattr(local_time, "_hours24", lambda: True)
    mac = Mac(tmp_path)
    await mac.begins()
    yield mac
    await mac.ends()


class Host:
    """Whoever builds the app connects the two like this."""

    def __init__(self, mac: Mac) -> None:
        self.mac = mac
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.page = DaysPage(calendar=local_time.this_mac, clock=mac.clock.unix_ms)
        self.page.days_wanted.connect(
            lambda before: self.asked.append(("REQUEST_DAYS", {"before": before or None}))
        )
        self.page.report_wanted.connect(
            lambda day: self.asked.append(("REQUEST_SESSIONS", {"day": day}))
        )
        self.page.apply_away(None)
        self.window = AppWindow("Test", DaysPage.SIZE, DaysPage.LEAST)
        Column(self.window).put(self.page, takes_the_rest=True)
        self.window.show()
        pump()

    async def answers(self) -> None:
        """Every question goes to the daemon, and what comes back to the page."""

        while self.asked:
            question, payload = self.asked.pop(0)
            if question == "REQUEST_DAYS":
                said = await self._ask(question, "DAYS_VIEW", **payload)
                self.page.apply_days(DaysView.model_validate(said))
            else:
                reply = SessionsReply.model_validate(await self._ask(question, "SESSIONS", **payload))
                reports = None if reply.error else tuple(reply.sessions)
                self.page.apply_day_report(reply.day, reports, reply.error or "")
        pump()

    async def _ask(self, question: str, answer: str, **payload: Any) -> Any:
        heard, before = self.mac.window.heard, len(self.mac.window.heard)
        self.mac.window.say(question, **payload)
        await until(lambda: any(one["type"] == answer for one in heard[before:]))
        return next(one["payload"] for one in heard[before:] if one["type"] == answer)

    @property
    def words(self) -> str:
        return " / ".join(one.words for one in read(self.window))


async def works(mac: Mac, goal: str, minutes: int) -> None:
    mac.window.say("GOAL_SET", title=goal)
    await until(lambda: mac.window.day.title == goal)
    for _ in range(minutes):
        mac.parts.sessions.look()
        await mac.passes(MINUTE)
    mac.parts.sessions.look()


async def test_a_day_of_work_can_be_listed_and_opened_while_it_goes_on(mac: Mac) -> None:
    await mac.passes(MINUTE)
    await works(mac, "finish the parser", 14)
    host = Host(mac)
    await host.answers()
    assert [row.day.date for row in host.page.list.days.rows] == ["2030-03-17"]
    assert "Today / 17 Mar / 14 min" in host.words
    host.page.open_day("2030-03-17")
    await host.answers()
    assert host.words.endswith("18:46 / – / 19:01 / finish the parser")

    await works(mac, "answer the mail", 6)
    host.page.apply_day(mac.window.day)
    await host.answers()
    assert host.words.endswith(
        "18:46 / – / 19:01 / finish the parser / 19:01 / – / 19:07 / answer the mail"
    )


async def test_cortex_says_what_goes_with_a_day_except_while_others_look_on(mac: Mac) -> None:
    await mac.passes(MINUTE)
    await works(mac, "finish the parser", 14)
    host = Host(mac)
    today = await host._ask("REQUEST_SESSIONS", "SESSIONS", day="2030-03-17")
    assert today["erasing"].endswith("are erased for good, on this Mac. The goal you have now stays.")
    assert today["erasing"].startswith("Its hours until now, its goals, every suggestion,")
    earlier = await host._ask("REQUEST_SESSIONS", "SESSIONS", day="2030-03-16")
    assert earlier["erasing"].startswith("Its hours, ") and "stays" not in earlier["erasing"]
    # A copy that was made on that day has it, and none of what came after it.
    copy = mac.daemon.home.database.backup_dir / "cortex.pre-schema-1.1.sqlite3"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes(b"")
    noon = datetime(2030, 3, 16, 12).timestamp()
    os.utime(copy, (noon, noon))
    said = [
        (await host._ask("REQUEST_SESSIONS", "SESSIONS", day=f"2030-03-{day}"))["erasing"] for day in (15, 16, 17)
    ]
    assert ["Copies from before an update go with it: they hold this day, too." in one for one in said] == [
        True, True, False,
    ]  # fmt: skip
    mac.played.mirrored = True
    assert (await host._ask("REQUEST_SESSIONS", "SESSIONS", day="2030-03-17"))["erasing"] == ""


async def test_what_was_erased_is_missing_from_then_on_and_said_to_be(mac: Mac) -> None:
    host = Host(mac)
    await host.answers()
    assert host.words == "Nothing yet. / Your days will be listed here."
    await mac.passes(MINUTE)
    await works(mac, "a private goal", 12)
    async with mac.parts.sessions.forget():
        pass
    await works(mac, "write chapter two", 6)
    host.window.hide()
    pump()
    host.window.show()
    pump()
    await host.answers()
    host.page.open_day("2030-03-17")
    await host.answers()
    assert "private" not in host.words
    assert "Only the times were kept." in host.words and host.words.endswith("write chapter two")
