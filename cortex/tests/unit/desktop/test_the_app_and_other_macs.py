"""The app on one Mac, and Cortex on another of the same person: with the real daemon in both, and
a real relay between them."""

from __future__ import annotations

import asyncio
import signal
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from cortex.apps.desktop_shell.app import elsewhere
from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.pages import _follow_macs
from cortex.apps.desktop_shell.app.presenter import Latest
from cortex.apps.desktop_shell.views.settings.linking import Help
from cortex.apps.desktop_shell.views.settings.macs import MacsPage
from cortex.apps.desktop_shell.views.settings.privacy import PrivacyPage
from cortex.libs.schemas.realtime import MacNews
from cortex.libs.schemas.views import MacsView
from cortex.scripts.desktop_scenes import documents
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.link.driver import DOOR_KEY
from cortex.tests.support.app import App
from cortex.tests.support.desktop import passes, pump, until
from cortex.tests.support.linked import Patient, Pocket, Wall, WholeMac, runs_on
from cortex.tests.support.mac import Mac
from cortex.tests.support.settings import button, control_of


@pytest.fixture(scope="module")
def relay(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    program = Patient(tmp_path_factory.mktemp("relay"))
    asyncio.run(program.start())
    yield program.address
    program.end(signal.SIGKILL)


class Two:
    """Somebody sits at the app. Their other Mac has everything but a window, and runs in the
    thread of the app's daemon."""

    def __init__(self, folder: Path, patch: pytest.MonkeyPatch) -> None:
        self.folder, self.patch = folder, patch
        self.pocket, self.clock = Pocket(), Wall.now()
        self.app = self._opened()
        self.book = WholeMac(folder, "MacBook Pro")
        self.app.there(self.book.begins())
        self.book.mac.played.was_left(300)

    def _opened(self) -> App:
        app = App(self.folder / "Mac Studio", self.patch, clock=self.clock, make=self._daemon)
        return app.begins()

    def _daemon(self, app: App) -> CortexDaemon:
        app.loop = asyncio.get_running_loop()
        app.mac = Mac(app.folder / "data", clock=app.clock, api=app.api, secrets=self.pocket)
        runs_on("Mac Studio", app.mac.parts.link)
        return app.mac.daemon

    def opens_again(self) -> None:
        """The other Mac goes with it: it lives in the same process."""

        self.app.there(self.book.dies())
        self.app.goes()
        self.app = self._opened()

    @property
    def page(self) -> MacsPage:
        page = self.app.window.findChild(MacsPage)
        assert isinstance(page, MacsPage)
        return page

    def shows(self, place: str) -> None:
        self.app.window.show_place("settings", place)
        pump()

    def links(self, relay: str) -> None:
        """By hand on this one, as somebody does it who has read the guide."""

        self.shows("macs")
        until(lambda: self.page._latest.view is not None)
        button(self.page, "Link another Mac").click()
        form = self.page.beginning.form
        assert form is not None
        for field, text in zip(form.fields, (relay, DOOR_KEY), strict=True):
            field.line.setText(text)
        button(self.page, "Show a code").click()
        until(lambda: self._code != "")
        self.app.there(self.book.parts.macs.join(relay, self._code))
        until(self.page.door.isVisible)
        assert "MacBook Pro with an Apple M4" in self.app.words()
        button(self.page, "Let it in").click()
        self.app.reads(f"Connected through {relay}.")
        until(lambda: self.book.is_up)

    @property
    def _code(self) -> str:
        view = self.page._latest.view
        return view.invitation.code if view is not None and view.invitation is not None else ""

    def goes(self) -> None:
        if not self.app.is_over:
            self.app.there(self.book.dies())
            self.app.goes()


@pytest.fixture
def two(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Two]:
    there = Two(tmp_path, monkeypatch)
    yield there
    there.goes()


def test_two_macs_are_linked_by_hand_and_share_a_pause(two: Two, relay: str) -> None:
    app, book = two.app, two.book
    two.shows("privacy")
    app.reads("Nothing leaves this Mac.")
    two.links(relay)
    assert [row.row.title.text() for row in two.page.rows] == ["Mac Studio", "MacBook Pro"]
    two.shows("privacy")
    app.reads("Only your own Macs hear of it.")

    app.window.show_place("today")
    app.there(book.mac.pauses("pause", 60))
    app.reads("From MacBook Pro")
    app.window.today.pause_or_resume()
    until(lambda: book.parts.quiet.now is None)


def test_what_is_pressed_there_happens(two: Two, relay: str) -> None:
    two.links(relay)
    page, book = two.page, two.book
    control_of(page, "Goals").click()
    until(lambda: page._latest.view is not None and not page._latest.view.shares_goals)
    [mine, other] = page.rows
    mine.renamed.emit("Studio upstairs")
    until(lambda: any(mac.name == "Studio upstairs" for mac in book.link.status().macs))
    other.unlinked.emit()
    until(lambda: len(page.rows) == 1 and not book.link.belongs)
    two.app.reads("Only this Mac so far.")


def test_a_day_says_what_it_was_for_wherever_that_was(two: Two, relay: str) -> None:
    two.links(relay)
    app, book = two.app, two.book

    async def works() -> None:
        await book.parts.goals.set("Write the thesis")
        for minute in range(4):
            book.mac.played.wait(60)
            book.mac.played.was_left(1)
            # In the end somebody locks the screen.
            book.mac.played.locked = minute == 3
            book.parts.day.look()
            book.parts.sessions.look()

    app.there(works())
    app.window.show_place("days")
    app.reads("2 min")
    app.window.days.open_day(book.window.day.day)
    app.reads("On MacBook Pro.")
    assert "Write the thesis" in app.words() and "Details are on" not in app.words()


def test_a_cortex_that_has_just_begun_may_count_from_anywhere() -> None:
    """Somebody has set the clock back meanwhile."""

    standing, macs, shown = Latest(Standing("running")), Latest[MacsView](), []
    _follow_macs(
        SimpleNamespace(standing=standing, macs=macs),  # type: ignore[arg-type]
        lambda view, anew: shown.append((view.rev, anew)),
    )
    view = MacsView.model_validate(documents("macs")["alone"])
    for running, rev in (("running", 8), ("running", 9), ("stopped", 0), ("running", 3), ("running", 4)):
        standing.tell(Standing(running))  # type: ignore[arg-type]
        if running == "running":
            macs.tell(view.model_copy(update={"rev": rev}))
    assert shown == [(8, True), (9, False), (3, True), (4, False)]


def test_what_comes_to_nothing_says_why_where_it_was_pressed(two: Two) -> None:
    two.shows("macs")
    until(lambda: two.page._latest.view is not None)
    button(two.page, "Link another Mac").click()
    form = two.page.beginning.form
    assert form is not None
    # Nothing listens there.
    for field, text in zip(form.fields, ("127.0.0.1:9", DOOR_KEY), strict=True):
        field.line.setText(text)
    button(two.page, "Show a code").click()
    until(lambda: form.fields[0].trouble.text() != "")
    assert form.fields[0].trouble.text().startswith("The relay can’t be reached.")
    assert form.fields[1].text == DOOR_KEY, "nobody has to type that again"


def test_after_a_restart_it_is_linked_and_says_so(two: Two, relay: str) -> None:
    two.links(relay)
    two.opens_again()
    two.shows("macs")
    two.app.reads("MacBook Pro")
    two.app.reads(f"Connected through {relay}.")


def test_cortex_has_a_moment_before_the_lid_is_closed(two: Two, relay: str) -> None:
    two.links(relay)
    app = two.app
    assert app.mac is not None
    link, played = app.mac.parts.link, app.mac.played
    played.was_left(0)
    link.look_now()
    until(lambda: link.may_speak().may)
    began = time.monotonic()
    app.life.hear(MacNews(what="falls asleep"), waits=True)
    assert not link.may_speak().may, "it was done when macOS could go on"
    assert time.monotonic() - began < 2.5
    two.clock.passes(20)
    app.life.hear(MacNews(what="is awake"), waits=False)
    until(lambda: link.may_speak().may)


def test_macos_does_not_wait_for_long(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cortex.apps.desktop_shell.app.life._BEFORE_SLEEP", 0.3)
    app = App(tmp_path, monkeypatch).begins()
    assert app.mac is not None
    link, asleep = app.mac.parts.link, asyncio.Event()

    async def takes_longer() -> None:
        await asyncio.sleep(1)
        asleep.set()

    monkeypatch.setattr(link, "falls_asleep", takes_longer)
    for within in (0.3, 0.6):
        began = time.monotonic()
        app.life.hear(MacNews(what="falls asleep"), waits=True)
        assert 0.25 < time.monotonic() - began < within + 0.4
    until(asleep.is_set)
    passes(1.2)
    began = time.monotonic()
    app.life.hear(MacNews(what="falls asleep"), waits=False)
    assert time.monotonic() - began < 0.2, "the screen has gone dark, and macOS waits for nobody"
    passes(1.2)
    app.goes()
    began = time.monotonic()
    app.life.hear(MacNews(what="falls asleep"), waits=True)
    assert time.monotonic() - began < 0.2, "and not at all for a Cortex that is not there"


def test_everything_can_be_erased_on_all_of_them(two: Two, relay: str) -> None:
    two.links(relay)
    app, book = two.app, two.book
    app.window.today.goal_set.emit("Finish the chapter")
    until(lambda: book.parts.goals.title == "Finish the chapter")
    two.shows("privacy")
    page = app.window.findChild(PrivacyPage)
    assert isinstance(page, PrivacyPage)
    # Goals are stamped with the time. What is erased is what was there before.
    two.clock.passes(1)
    book.clock.passes(1)
    page.erase_wanted.emit(True)
    until(lambda: not book.parts.goals.title and not app.mac.parts.goals.title)  # type: ignore[union-attr]
    assert book.link.belongs


def test_a_clock_is_set_where_macos_keeps_it(two: Two, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(elsewhere, "show_page", opened.append)
    two.shows("macs")
    two.page.pressed.emit(Help("check_clock"))
    passes(0.05)
    assert opened == ["x-apple.systempreferences:com.apple.Date-Time-Settings.extension"]
