"""Letters come in any order, twice, late and from before a restart, and for windows that nobody has
opened yet. In the end every window says what a fresh one says that has heard only the last."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from cortex.apps.desktop_shell.app.pages import MET, Shared
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.app.windows import Windows
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup import progress
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.settings import Chosen, SettingsReport
from cortex.scripts.desktop_scenes import documents
from cortex.scripts.desktop_scenes.programs import NOT_THERE, OneMac
from cortex.tests.support.desktop import application, pump
from cortex.tests.support.reading import read
from cortex.tests.support.settings import button
from cortex.tests.unit.desktop.drawer import Drawer
from cortex.tests.unit.desktop.played_engine import PlayedEngine

HOUR = 3_600_000
KINDS = {"DAY_VIEW": "day", "SUGGESTION_VIEW": "suggestion", "MACS_VIEW": "macs"}
"""The letters that say how something stands, and their states in the contract."""
PAST = {
    "REQUEST_DAYS": ("DAYS_VIEW", "days", "some days"),
    "REQUEST_WENT": ("WENT_VIEW", "went", "nothing went"),
}
"""What is asked about the past, and the letter with the answer."""


class Desk:
    """Every window there is, and somebody who opens, closes and leaves them."""

    def __init__(self) -> None:
        application()
        self.at, self.kept = [0], dict[str, str]()
        self.engine = PlayedEngine()
        cortex, errands = Presenter(self.engine), Errands()  # type: ignore[arg-type]
        programs = OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE})
        self.windows = Windows(Shared(
            cortex=cortex, config=CortexConfig(), store=Store({}, cortex.change),
            programs=Programs(programs, lambda _: None, errands=errands), keys=Drawer(), errands=errands,
            kept=self.kept, remedy=lambda _: None, clock=lambda: self.at[0],
        ))  # type: ignore[arg-type]  # fmt: skip

    def answers(self) -> None:
        """Cortex tells of the past what it is asked."""

        engine = self.engine
        said = [(about, name) for (about, _), (name, _) in zip(engine.said, engine.names, strict=True)]
        engine.said.clear()
        engine.names.clear()
        for about, name in said:
            if about in PAST:
                letter, kind, state = PAST[about]
                engine.tells(letter, documents(kind)[state], name)

    def says(self) -> dict[str, Any]:
        """What can be read in every place there is."""

        found: dict[str, Any] = {}
        for place in ("", "interruptions", "diagnostics", "macs"):
            self.windows.show(place)
            if not place:
                self.windows.main.show_place("today")
            pump()
            self.answers()
            pump()
            found[place or "today"] = sorted(one.words for one in read(self.windows.main))
        assert self.windows.menu is not None
        menu = self.windows.menu.menu
        menu.aboutToShow.emit()
        found["menu"] = [row.text() for row in menu.actions() if row.isVisible()]
        card = self.windows._card
        if card is not None:
            # That something is being done stands there after a moment, and by now that is over.
            card._slow.stop()
            card._show_the_wait()
            pump()
        found["card"] = [one.words for one in read(card)] if card is not None and card.isVisible() else []
        return found


@pytest.fixture
def first_day_is_over(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    over = tmp_path / "over"
    over.write_text("completed 2\n")
    monkeypatch.setattr(progress, "finished_path", lambda: over)
    monkeypatch.setattr(progress, "progress_path", lambda: tmp_path / "first day.json")
    yield


@pytest.mark.usefixtures("first_day_is_over")
def test_whoever_presses_as_soon_as_cortex_is_there_is_heard() -> None:
    """It says first what holds, and that takes a moment."""

    desk = Desk()
    desk.engine.is_("stopped")
    desk.windows.show("privacy")
    desk.engine.is_("running")
    button(desk.windows.main, "Make a new one").click()
    assert "Cortex isn’t running" not in str([one.words for one in read(desk.windows.main)])


class Story:
    """What Cortex says, and what somebody does, in no order at all."""

    def __init__(self, seed: int) -> None:
        self.dice = random.Random(seed)
        self.numbers = dict.fromkeys(KINDS, 0)
        self.told: list[tuple[str, dict[str, Any]]] = []

    def document(self, about: str, *, last: bool = False) -> tuple[str, dict[str, Any]]:
        """The next one of its kind, or one that is older than that."""

        self.numbers[about] += 1
        number = self.numbers[about] - (0 if last else self.dice.choice([0, 0, 0, 2]))
        said = self.dice.choice(list(documents(KINDS[about]).values()))
        self.told.append((about, {**said, "rev": max(0, number)}))
        return self.told[-1]

    def settings(self) -> tuple[str, dict[str, Any]]:
        now = Chosen(suggestions=self.dice.random() < 0.5, break_after_minutes=self.dice.choice([30, 50]))
        report = SettingsReport(execution_mode="authorized", minimum_consent_revision=0, settings=now)
        return "SETTINGS_SYNC", report.model_dump(mode="json")

    def goes_on(self, desk: Desk) -> None:
        engine, windows = desk.engine, desk.windows

        def restarts() -> None:
            for running in ("stopping", "stopped", "starting", "running"):
                engine.is_(running)  # type: ignore[arg-type]
            # The next one counts its documents anew, and nothing is sent twice from before.
            self.numbers = dict.fromkeys(KINDS, 0)
            self.told.clear()

        what: Callable[[], object] = self.dice.choice([
            *[lambda: engine.tells(*self.document(self.dice.choice(list(KINDS))))] * 6,
            lambda: self.told and engine.tells(*self.dice.choice(self.told[-6:])),
            lambda: engine.tells(*self.settings()),
            lambda: engine.tells("CONNECTED", {"programs": self.dice.choice([[], [{"kind": "chrome"}]])}),
            lambda: engine.tells("LOOK_VIEW", {"open": self.dice.random() < 0.5}),
            lambda: engine.tells("RAISE_DASHBOARD", {"target": self.dice.choice([None, "privacy", "nonsense", 7])}),
            lambda: engine.tells("ERROR", {"code": "no_answer", "detail": "it makes no sense"}),
            restarts,
            lambda: windows.show(self.dice.choice(["", "settings", "diagnostics"])),
            lambda: windows._main and windows._main.close(),
            desk.answers,
        ])
        what()
        desk.at[0] += self.dice.choice([0, 60_000, HOUR])
        if self.dice.random() < 0.3:
            pump(1)


@pytest.mark.usefixtures("first_day_is_over")
@pytest.mark.parametrize("seed", range(3))
def test_every_window_says_what_was_told_last(seed: int) -> None:
    story, desk, fresh = Story(seed), Desk(), Desk()
    desk.at[0] = documents("day")["two Macs"]["table"]["now"]
    for _ in range(60):
        story.goes_on(desk)
    if MET in desk.kept:
        # That a browser was there once is no news. It is remembered, also over a restart.
        fresh.kept[MET] = desk.kept[MET]
    last = [story.document(about, last=True) for about in KINDS]
    last += [story.settings(), ("CONNECTED", {"programs": []}), ("LOOK_VIEW", {"open": False})]
    day = next(said for about, said in last if about == "DAY_VIEW")
    for one in (desk, fresh):
        one.at[0] = day["table"]["now"] or day["table"]["start"] + HOUR
        for about, said in last:
            one.engine.tells(about, said)
    assert desk.says() == fresh.says()
