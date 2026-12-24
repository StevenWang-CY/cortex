"""Cortex ends while something is being done or taken back, and while it begins, again and again."""

from __future__ import annotations

import ctypes
import gc
import os
import threading
import weakref
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.app import App
from cortex.tests.support.desktop import passes, until
from cortex.tests.support.settings import button
from cortex.tests.support.socket import Socket


@pytest.fixture
def patch() -> Iterator[pytest.MonkeyPatch]:
    """It outlives the app, which may still be ending."""

    with pytest.MonkeyPatch.context() as patch:
        yield patch


def _dies(app: App) -> None:
    """Something in its thread asks Python to end there and then."""

    thread = next(one for one in threading.enumerate() if one.name == "cortex-daemon")
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(thread.ident or 0), ctypes.py_object(SystemExit))
    assert app.loop is not None
    app.loop.call_soon_threadsafe(lambda: None)
    app.is_("stopped")


@pytest.mark.parametrize(("doing", "how"), [
    ("Open it", "quits"), ("Undo", "quits"), ("Undo", "dies"), ("Undo", "quits at once"),
])  # fmt: skip
def test_the_browser_is_as_it_was_or_somebody_can_take_it_back(
    tmp_path: Path, patch: pytest.MonkeyPatch, doing: str, how: str
) -> None:
    """The browser hangs just then, and goes on when Cortex is gone. After the next start either
    everything is as before, or the card says how to get there."""

    app = App(tmp_path, patch).begins()
    browser = app.has_an_error_for_long()
    before, card = browser.addresses, app.card
    assert card is not None and app.loop is not None and app.mac is not None
    if doing == "Undo":
        button(card, "Open it").click()
        app.reads("One tab opened.", card)
        app.there(app.mac.waits(1))
    app.loop.call_soon_threadsafe(browser.hang)
    passes(0.01)
    button(card, doing).click()
    if how != "quits at once":
        passes(0.02)
    if how == "dies":
        _dies(app)
    app.goes()
    browser.go_on()

    again = App(tmp_path, patch, clock=app.clock).begins()
    assert again.mac is not None
    for one in (browser, app.editor):
        one.socket = Socket(one.hear)
        again.there(again.mac.comes(one))
    passes(0.3)
    left = [address for address in browser.addresses if address not in before]
    offered = again.card is not None and again.card.isVisible() and "Undo" in again.words(again.card)
    again.goes()
    assert not left or offered, f"{left} stays, and nobody is told"


def test_many_lives_one_after_the_other_leave_nothing(tmp_path: Path, patch: pytest.MonkeyPatch) -> None:
    """Somebody has a disk that comes and goes, and Cortex begins and ends all day in one app."""

    app = App(tmp_path, patch).begins()
    engine, made = app.life.engine, []
    whole = app._make

    def make(this: App) -> CortexDaemon:
        daemon = whole(this)
        made.append(weakref.ref(daemon))
        return daemon

    app._make = make

    def left() -> tuple[int, int, int]:
        """Threads, files that are open, and daemons that are still remembered."""

        gc.collect()
        return threading.active_count(), len(os.listdir("/dev/fd")), sum(one() is not None for one in made)

    begun = 0
    first: tuple[int, int, int] | None = None
    for life in range(14):
        assert app.mac is not None and app.loop is not None
        if life % 2:
            app.there(app.mac.daemon.stop())
        else:
            app.loop.call_soon_threadsafe(app.mac.daemon._over.set)
        app.is_("stopped")
        app.life.start()
        if life % 3 == 0:
            # Somebody thinks better of it while it begins.
            passes(0.02 * (life % 5))
            engine.stop()
            until(lambda: engine.standing.running == "stopped", 20)
            app.life.start()
        app.is_("running")
        begun += 1
        if life == 3:
            first = left()
    assert first is not None and left()[0] <= first[0] and left()[1] <= first[1] + 1
    assert left()[2] == 1, "only the one that is there"
    app.goes()
    assert app.went_well
