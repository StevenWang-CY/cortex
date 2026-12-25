"""Settings with the real daemon behind them: what one asks, the other answers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest

from cortex.apps.desktop_shell.views.settings.camera import CameraPage
from cortex.apps.desktop_shell.views.settings.diagnostics import DiagnosticsPage
from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.realtime import LookView, StateUpdatePayload
from cortex.libs.schemas.views import CameraView, DayView
from cortex.scripts.desktop_scenes import STOPPED
from cortex.services.camera import Reading, Value
from cortex.services.keeping import local_time
from cortex.services.looking import LOOK_MS
from cortex.tests.support.desktop import pump, shown
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Browser, Tab
from cortex.tests.support.settings import button, control_of, row_of
from cortex.tests.support.socket import settled, until

SURE = Reading(Value(71.6, 0.97), Value(14.2, 0.95), witnessed=True)


class Host:
    """Whoever builds the app connects the two like this."""

    def __init__(self, mac: Mac) -> None:
        self.mac = mac
        self._read = 0
        self.store = Store(send=lambda letter: self.mac.window.say("SETTINGS_SYNC", **letter))
        self.interruptions = InterruptionsPage(self.store, calendar=local_time.this_mac)
        self.diagnostics = DiagnosticsPage(self.store, calendar=local_time.this_mac, clock=mac.clock.unix_ms)
        self.diagnostics.watching.connect(lambda on: self.mac.window.say("STATE_WATCH", on=on))
        self.camera = CameraPage(self.store, calendar=local_time.this_mac, clock=mac.clock.unix_ms)
        self.camera.look_wanted.connect(lambda on: self.mac.window.say("CAMERA_ACT", what="look", on=on))
        self.camera.seen.changed.connect(lambda on: self.mac.window.say("PAGE_WATCH", page="camera", on=on))
        self.frame = SettingsPage({
            "interruptions": lambda: self.interruptions, "camera": lambda: self.camera,
            "diagnostics": lambda: self.diagnostics,
        }, self.store)  # fmt: skip
        self.window = shown(self.frame, width=860, height=1400)
        self.read()

    def read(self) -> None:
        """Everything that has come goes to the page it is for."""

        heard = self.mac.window.heard
        while self._read < len(heard):
            kind, payload = heard[self._read]["type"], heard[self._read]["payload"]
            self._read += 1
            match kind:
                case "SETTINGS_SYNC":
                    self.store.hear(payload)
                case "DAY_VIEW":
                    self.diagnostics.apply_quieted(DayView.model_validate(payload).quieted)
                case "STATE_UPDATE":
                    self.diagnostics.apply_state(StateUpdatePayload.model_validate(payload))
                case "CAMERA_VIEW":
                    self.camera.apply(CameraView.model_validate(payload))
                case "LOOK_VIEW":
                    self.camera.apply_look(LookView.model_validate(payload))
        pump()

    async def until(self, so: Callable[[], object]) -> None:
        def look() -> object:
            self.read()
            return so()

        await until(look)

    async def comes_again(self, folder: Path) -> None:
        """Cortex stops, and somebody starts it once more."""

        await self.mac.ends()
        self.store.lose(STOPPED)
        self.mac = Mac(folder, clock=self.mac.clock)

    @property
    def line(self) -> str:
        return self.diagnostics.first_line.text()

    @property
    def happened(self) -> list[str]:
        return [row.title.text() for row in self.diagnostics.events.rows]


@pytest.fixture
async def mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Mac]:
    monkeypatch.setattr(local_time, "_WHERE", "/usr/share/zoneinfo/Europe/Berlin")
    monkeypatch.setattr(local_time, "_hours24", lambda: True)
    mac = Mac(tmp_path)
    await mac.begins()
    telling = [asyncio.create_task(each.run()) for each in (mac.parts.diagnostics, mac.parts.pages)]
    yield mac
    for task in telling:
        task.cancel()
    await mac.ends()


def chrome(mac: Mac) -> Browser:
    return Browser(mac.clock, Tab(1, "One", "https://a.org/one"))


# -- Diagnostics ------------------------------------------------------------


async def test_it_says_what_cortex_knows_as_soon_as_cortex_does(mac: Mac) -> None:
    host = Host(mac)
    host.frame.open("diagnostics")
    await host.until(lambda: host.line == "Cortex can’t notice anything yet.")
    browser = chrome(mac)
    await mac.comes(browser)
    await host.until(lambda: host.line == "Everything works.")
    assert row_of(host.diagnostics, "Browser and editor").help.text() == "Chrome is connected."
    assert host.happened[0] == "Chrome connected."
    await browser.goes()
    await host.until(lambda: host.line == "Cortex can’t notice anything yet.")
    assert host.happened[:2] == ["Chrome disconnected.", "Chrome connected."]


async def test_nobody_is_told_who_has_gone_elsewhere(mac: Mac) -> None:
    host = Host(mac)
    host.frame.open("diagnostics")
    await host.until(lambda: mac.window.told("STATE_UPDATE"))
    host.frame.open("interruptions")
    pump()
    await settled(200)
    before = len(mac.window.told("STATE_UPDATE"))
    await mac.comes(chrome(mac))
    await settled(200)
    assert len(mac.window.told("STATE_UPDATE")) == before


# -- the camera -------------------------------------------------------------


async def asks_for_a_minute(mac: Mac) -> Host:
    host = Host(mac)
    host.frame.open("camera")
    await host.until(host.camera.look.isVisible)
    button(host.camera, "Look for a minute").click()
    return host


async def test_a_look_is_a_first_reading_and_then_a_sure_one(mac: Mac) -> None:
    host = await asks_for_a_minute(mac)
    look = host.camera.look
    for found, words in ((Reading(SURE.rate, SURE.breathing), "a first reading"), (SURE, "sure")):
        if not look.going:
            button(host.camera, "Look for a minute").click()
        await host.until(lambda: look.when.text() == f"{LOOK_MS // 1000} seconds left")
        assert mac.eyes.is_open
        mac.eyes.finds(found)
        await host.until(look.values.isVisible)
        assert (look.pulse.text(), look.breathing.text()) == (f"72 a minute, {words}", "14 a minute, sure")
        assert not mac.eyes.is_open and not look.going
    assert mac.eyes.uses == ["look", "look"]
    host.frame.open("diagnostics")
    await host.until(lambda: host.happened and "The camera was open" in host.happened[0])


async def test_why_the_camera_stays_closed_is_said_in_a_sentence(mac: Mac) -> None:
    mac.eyes.opens_by_itself = False
    host = await asks_for_a_minute(mac)
    await until(lambda: mac.eyes.is_at_work)
    mac.eyes.refuses("You are on a call.")
    trouble = host.camera.look.trouble
    await host.until(trouble.isVisible)
    assert trouble.text.text() == "Not now. You are on a call."
    assert button(host.camera, "Look for a minute")


@pytest.mark.parametrize("read_before", [True, False], ids=["it is open", "it opens just then"])
async def test_the_camera_closes_with_the_page(mac: Mac, read_before: bool) -> None:
    host = await asks_for_a_minute(mac)
    await until(lambda: mac.eyes.is_open)
    if read_before:
        host.read()
    host.frame.open("interruptions")
    await host.until(lambda: not mac.eyes.is_open)
    await settled(200)
    host.read()
    look = host.camera.look
    assert not look.going and mac.eyes.uses == ["look"]
    host.frame.open("camera")
    pump()
    assert look.button.words == "Look for a minute" and not look.trouble.isVisible()


async def test_a_pause_closes_the_camera_and_the_page_says_so(mac: Mac) -> None:
    host = await asks_for_a_minute(mac)
    await host.until(lambda: host.camera.look.going and mac.eyes.is_open)
    await mac.pauses(minutes=30)
    await host.until(lambda: host.camera.about.text() == "Cortex is paused.")
    await until(lambda: not mac.eyes.is_open)
    assert not host.camera.look.isVisible()
    await mac.pauses("resume")
    await host.until(host.camera.look.isVisible)
    assert not host.camera.look.going


# -- what somebody chooses --------------------------------------------------


async def test_what_is_chosen_holds_in_cortex(mac: Mac) -> None:
    host = Host(mac)
    host.frame.open("interruptions")
    page = host.interruptions
    often = control_of(page, "How often")
    often.button.click()
    button(page, "4 an hour").click()
    page.quiet_hours.go((0, 9))
    page.quiet_hours.turn()
    control_of(page, "Offer a break").button.click()
    button(page, "Regularly").click()
    names = ("suggestions_an_hour", "quiet_hours", "offer_breaks")
    await host.until(lambda: not any(host.store.asked(name) for name in names))
    now = mac.parts.settings.now
    assert (now.suggestions_an_hour, now.quiet_hours, now.offer_breaks) == (4, {"monday": ((9, 10),)}, "every")
    assert not any(host.store.why_not(name) for name in names)
    assert page.first_line.text() == "Cortex speaks at most four times an hour."


async def test_a_switch_shows_what_cortex_has_taken(mac: Mac) -> None:
    host = Host(mac)
    host.frame.open("interruptions")
    switch = control_of(host.interruptions, "Videos and social sites")
    switch.click()
    assert not switch.isChecked()
    await host.until(lambda: host.store.asked("reasons_off") is None)
    holds = mac.settings["settings"].get("reasons_off", [])
    said = row_of(host.interruptions, "Videos and social sites").trouble.text()  # type: ignore[attr-defined]
    assert switch.isChecked() is ("adrift" not in holds) and bool(said) is switch.isChecked()


async def test_what_is_changed_while_cortex_is_not_running_waits_for_it(mac: Mac, tmp_path: Path) -> None:
    host = Host(mac)
    await host.comes_again(tmp_path)
    breaks = control_of(host.interruptions, "Offer a break")
    breaks.button.click()
    button(host.interruptions, "Not at all").click()
    assert host.frame.notice.text.text() == "Cortex has stopped. What you change here waits."
    host._read = 0
    again = host.mac
    await again.begins()
    await host.until(lambda: again.parts.settings.now.offer_breaks == "never")
    await host.until(lambda: host.store.asked("offer_breaks") is None)
    assert breaks.button.words == "Not at all" and not host.frame.notice.isVisible()
    await again.ends()
