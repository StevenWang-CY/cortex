"""Somebody sets the clock of this Mac during a pause, or macOS does."""

from __future__ import annotations

from pathlib import Path

import pytest

from cortex.libs.schemas.realtime import MacNews
from cortex.libs.schemas.views import PauseAct
from cortex.services.keeping.local_time import this_mac
from cortex.tests.support.app import App
from cortex.tests.support.daemon import Wire
from cortex.tests.support.desktop import until
from cortex.tests.support.programs import Browser, Editor

HOUR_MS = 3_600_000


@pytest.mark.parametrize("by", [HOUR_MS, -2 * HOUR_MS])
def test_every_surface_has_the_new_hour_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, by: int
) -> None:
    """The page and the menu, the popup and the editor's panel. Otherwise somebody comes back at an hour
    at which it is not over."""

    # Nobody comes upon it by themselves.
    monkeypatch.setattr("cortex.services.keeping.quiet.next_look", lambda every, now: now + 3_600)
    app = App(tmp_path, monkeypatch).begins()
    assert app.mac is not None
    wire = Wire(app.mac.daemon)
    browser, editor = Browser(app.clock), Editor(app.clock, "/work/shop/parser.py")
    for program in (browser, editor):
        app.there(program.comes(wire))
    app.window.today.paused.emit(PauseAct(kind="pause", minutes=90))

    def told() -> list[str]:
        """By each of the four, the first line that speaks of the pause."""

        documents = [program.days[-1].title for program in (browser, editor)]
        lines = [app.words().split(" / "), app.menu(), documents[:1], documents[1:]]
        return [next((line for line in some if "Paused" in line), "") for some in lines]

    def until_then() -> str:
        return f"Paused until {this_mac().clock(app.clock.unix_ms() + 90 * 60_000)}"

    before = until_then()
    until(lambda: all(before in line for line in told()))
    app.clock.jump_wall(by)
    assert until_then() != before
    app.life.hear(MacNews(what="clock was set"), waits=False)
    until(lambda: all(until_then() in line for line in told()), 5)

    for program in (browser, editor):
        app.there(program.goes())
    app.goes()
