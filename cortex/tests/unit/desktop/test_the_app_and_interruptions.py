"""The whole app with the real daemon in it: how often Cortex speaks, what it has stopped speaking
about, and when it offers a break."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.tests.support.app import App
from cortex.tests.support.desktop import passes, until
from cortex.tests.support.mac import Mac
from cortex.tests.support.settings import button, control_of, row_of

Open = Callable[[], App]


@pytest.fixture
def opens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Open]:
    apps: list[App] = []

    def open_it() -> App:
        """The same Mac each time."""

        clock = apps[-1].clock if apps else None
        apps.append(App(tmp_path, monkeypatch, clock=clock))
        return apps[-1].begins()

    yield open_it
    for app in apps:
        if not app.is_over:
            app.goes()


def mac_of(app: App) -> Mac:
    assert app.mac is not None
    return app.mac


def interruptions(app: App) -> InterruptionsPage:
    app.window.show_place("settings", "interruptions")
    page = app.window.settings.findChild(InterruptionsPage)
    assert page is not None
    until(page.first_line.isVisible)
    return page


def lets_it_pass(app: App, reason: str, times: int) -> None:
    """Cortex speaks for the same reason again and again, and nobody takes it up."""

    helpfulness = mac_of(app).daemon.desk.helpfulness

    async def pass_by() -> None:
        for number in range(times):
            await helpfulness.shown(f"{reason} {number}", reason)
            await helpfulness.ended(f"{reason} {number}", "turned_down")

    app.there(pass_by())


def test_cortex_speaks_again_about_what_it_was_silent_about(opens: Open) -> None:
    app = opens()
    lets_it_pass(app, "adrift", 4)
    helpfulness = mac_of(app).daemon.desk.helpfulness
    assert not helpfulness.may_say("adrift")
    page = interruptions(app)
    app.reads("In the last four weeks Cortex spoke four times.")
    app.reads("Silent until")
    row = row_of(page, "Videos and social sites")
    assert control_of(page, "Videos and social sites").isChecked()
    button(row, "Speak again").click()
    until(lambda: "Silent until" not in app.words())
    assert helpfulness.may_say("adrift") and control_of(page, "Videos and social sites").isChecked()


@pytest.mark.parametrize(("answer", "kept"), [("Regularly", "every"), ("Not at all", "never")])
def test_what_somebody_says_about_breaks_holds_after_a_restart(opens: Open, answer: str, kept: str) -> None:
    app = opens()
    page = interruptions(app)
    ask = control_of(page, "Offer a break")
    assert ask.button.words == "Now and then"
    ask.button.click()
    [press] = [one for one in ask.choices if one.words == answer]
    passes(0.1)
    press.click()
    until(lambda: mac_of(app).parts.settings.now.offer_breaks == kept)
    passes(0.1)
    app.goes()
    again = opens()
    page = interruptions(again)
    until(lambda: mac_of(again).parts.settings.now.offer_breaks == kept)
    assert control_of(page, "Offer a break").button.words == answer
    ask = control_of(page, "Offer a break")
    ask.button.click()
    ask.choices[0].click()
    until(lambda: mac_of(again).parts.settings.now.offer_breaks == "now and then")


def test_the_page_is_told_only_while_it_is_seen(opens: Open) -> None:
    app = opens()
    pages = mac_of(app).parts.pages
    interruptions(app)
    until(lambda: bool(pages._windows["interruptions"]))
    app.window.show_place("days")
    until(lambda: not pages._windows["interruptions"])
