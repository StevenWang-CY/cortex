"""Whether Cortex works, what a report says about it, and what the camera has told: in words."""

from __future__ import annotations

from typing import Any, get_args
from urllib.parse import parse_qs, urlsplit

import pytest

from cortex.apps.desktop_shell.views.now import while_away
from cortex.apps.desktop_shell.views.settings.health import (
    FORM,
    Health,
    Said,
    System,
    first_line,
    macs_line,
    programs_line,
    report,
    stored_line,
)
from cortex.apps.desktop_shell.views.settings.look import breathing, left, pulse, when
from cortex.apps.desktop_shell.views.settings.macs_sight import first_sentence
from cortex.apps.desktop_shell.views.settings.page import PLACES
from cortex.libs.schemas.realtime import LookView, Measured
from cortex.libs.schemas.views import MacsView, Quieted
from cortex.scripts.desktop_scenes import documents
from cortex.scripts.desktop_scenes.settings import AT, HAPPENED, calendar, told
from cortex.services.camera.answers import Why

SYSTEM = System("0.7.0", "15.6", "arm64")
PAUSED = Quieted(kind="pause", title="Paused until 16:32", detail="Nothing is measured or suggested.")
DAY_MS = 86_400_000
WELL = told("chrome", "vscode")
LOST = told("chrome", "vscode", degraded=True)
NO_FRONT = {"front": "macOS does not say"}


def macs(state: str, /, **changes: Any) -> MacsView:
    return MacsView.model_validate({**documents("macs")[state], **changes})


# -- does it work? ----------------------------------------------------------


@pytest.mark.parametrize(("health", "line"), [
    (Health(), "One moment."),
    (Health(update=WELL), "Everything works."),
    (Health(update=WELL, macs=macs("linked")), "Everything works."),
    (Health(update=WELL, macs=macs("a copy")), "This Mac is a copy."),
    (Health(update=WELL, macs=macs("out of touch")), "Cortex can’t reach the other."),
    (Health(update=WELL, macs=macs("to be unlinked")), "Cortex can’t reach the other."),
    (Health(update=told(), macs=macs("out of touch")), "Cortex can’t reach the other."),
    (Health(macs=macs("out of touch")), "Cortex can’t reach the other."),
    (Health(update=told()), "Cortex can’t notice anything yet."),
    (Health(update=told("edge")), "Everything works."),
    (Health(update=told("vscode")), "Everything works."),
    (Health(update=WELL, troubles=NO_FRONT, macs=macs("a copy")), "Cortex can’t tell which program is in front."),
    (Health(update=WELL, troubles={"front": ""}), "Everything works."),
    (Health(update=WELL, troubles={"something new": "It broke"}), "Something does not work."),
    (Health(update=LOST, troubles=NO_FRONT), "What you do now is not kept."),
    (Health(silent=True, macs=macs("a copy")), "Cortex does not answer."),
    (Health(paused=PAUSED, silent=True), "Paused until 16:32."),
    (Health(away=while_away("stopped"), paused=PAUSED, silent=True, update=LOST), "Cortex isn’t running on this Mac."),
    (Health(away=while_away("starting")), "Starting Cortex."),
])
def test_the_worst_is_said_first(health: Health, line: str) -> None:
    assert first_line(health).line == line


@pytest.mark.parametrize("state", documents("macs"))
def test_that_everything_works_is_said_only_if_cortex_could_speak_now(state: str) -> None:
    view = macs(state)
    reachable = view.trouble is None and view.state != "apart"
    for programs in ((), ("chrome",), ("vscode",)):
        said = first_line(Health(update=told(*programs), macs=view))
        assert (said.line == "Everything works.") is (reachable and bool(programs)), said
    dialling = macs(state, state="connecting", trouble=None)
    assert first_line(Health(update=WELL, macs=dialling)).line == "One moment.", "nobody can tell yet"


@pytest.mark.parametrize(("health", "said"), [
    (Health(update=told()), Said(
        "Cortex can’t notice anything yet.", "Connect a browser or your editor.", "programs"
    )),
    (Health(update=WELL, macs=macs("out of touch")), Said(
        "Cortex can’t reach the other.",
        "It makes no suggestions until it can. Three changes wait here.", "macs",
    )),
    (Health(update=WELL, macs=macs("a copy")), Said(
        "This Mac is a copy.", str(documents("macs")["a copy"]["trouble"]["text"]), "macs"
    )),
    (Health(update=WELL, troubles=NO_FRONT), Said(
        "Cortex can’t tell which program is in front.", "macOS does not say."
    )),
    (Health(away=("Cortex isn’t running.", "Start it."), stopped=True), Said(
        "Cortex isn’t running.", "Start it.", "start"
    )),
    (Health(away=("Starting Cortex.", "")), Said("Starting Cortex.")),
    (Health(paused=PAUSED), Said("Paused until 16:32.", "Nothing is measured or suggested.")),
    (Health(update=WELL, resting="No suggestions until 16:32."), Said(
        "Everything works.", "No suggestions until 16:32."
    )),
])
def test_it_says_what_it_means_and_what_helps(health: Health, said: Said) -> None:
    assert first_line(health) == said
    assert said.helps in ("", "start", *(name for name, _ in PLACES))


def test_what_was_damaged_is_told_beside_what_is_kept() -> None:
    assert stored_line(told()) == "Your days are written down on this Mac."
    assert stored_line(told(set_aside=1)).endswith("One suggestion from earlier was damaged and is left aside.")
    assert stored_line(told(set_aside=3)).endswith("Three suggestions from earlier were damaged and are left aside.")
    assert stored_line(told(degraded=True, set_aside=3)) == "What you do now is lost: it can’t be written down."


def test_who_is_connected_is_said_by_name() -> None:
    def line(*programs: str) -> str:
        return programs_line(Health(update=told(*programs)).programs)

    assert line() == "Neither a browser nor an editor is connected."
    assert line("vscode") == "The editor is connected."
    assert line("vscode", "chrome") == "Chrome and the editor are connected."
    assert line("something new") == line(), "nobody knows what that could notice"
    assert first_line(Health(update=told("something new"))) == first_line(Health(update=told()))
    assert line("edge", "vscode", "chrome") == "Chrome, Edge and the editor are connected."


@pytest.mark.parametrize("state", documents("macs"))
def test_nobody_with_one_mac_is_told_that_others_are_missing(state: str) -> None:
    view = macs(state)
    line = macs_line(view)
    assert bool(line) is (len(view.macs) > 1 or view.trouble is not None)
    assert line == "" or line == (view.trouble.title if view.trouble else first_sentence(view.line)[0])
    assert macs_line(None) == ""


# -- a report ---------------------------------------------------------------


@pytest.mark.parametrize("state", documents("macs"))
def test_a_report_names_nobody(state: str) -> None:
    view = macs(state)
    words = report(SYSTEM, Health(update=told("chrome", happened=HAPPENED), macs=view), calendar())
    private = {mac.label for mac in view.macs} | {view.relay or "relay.example.org", "relay"}
    private |= {view.invitation.code} if view.invitation else set()
    private |= {view.arrival.label, view.arrival.model} if view.arrival else set()
    assert not [name for name in private if name in words]


def test_a_report_says_how_it_is_in_a_few_lines() -> None:
    health = Health(update=told("chrome", "vscode", happened=HAPPENED), macs=macs("kept back"), troubles=NO_FRONT)
    assert report(SYSTEM, health, calendar()).splitlines() == [
        "Cortex 0.7.0", "macOS 15.6, Apple silicon", "running: yes", "written down: yes",
        "connected: chrome, vscode", "Macs: two, connected", "front: macOS does not say",
        "22 Dec 15:28 Chrome has connected.",
        "22 Dec 15:24 The camera was open for 60 seconds: somebody asked for a look.",
        "22 Dec 13:58 The editor has left.",
        "21 Dec 19:28 Cortex has begun.",
    ]


def test_a_report_says_what_is_not_so_as_well() -> None:
    lost = Health(paused=PAUSED, update=told(degraded=True, set_aside=2), troubles={"front": ""})
    assert report(SYSTEM, lost, calendar()).splitlines()[2:] == [
        "running: paused", "written down: no", "damaged: 2", "connected: nothing",
    ]
    for health, running in (
        (Health(away=while_away("stopped")), "no"), (Health(silent=True), "yes, but it does not answer"),
        (Health(), "unknown"),
    ):
        assert report(SYSTEM, health, calendar()).splitlines()[2:] == [f"running: {running}"]
    assert report(System("1", "15", "x86_64"), Health(), calendar()).startswith("Cortex 1\nmacOS 15, x86_64\n")


def test_a_report_has_the_latest_events_and_no_end_of_them() -> None:
    events = [(minute * 60_000, f"event {minute}") for minute in range(100)]
    words = report(SYSTEM, Health(update=told("chrome", happened=events)), calendar())
    assert [line.split("event ")[1] for line in words.splitlines() if "event" in line] == [str(at) for at in range(20)]


def test_the_address_of_the_form_says_nothing_about_anybody() -> None:
    parts = urlsplit(FORM)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "github.com", "/StevenWang-CY/cortex/issues/new")
    assert parse_qs(parts.query) == {"template": ["bug_report.yml"]}


# -- a minute with the camera, in words -------------------------------------


@pytest.mark.parametrize(("found", "of_the_pulse", "of_the_breathing"), [
    (Measured(value=71.6, sure=0.97, witnessed=True), "72 a minute, sure", "72 a minute, sure"),
    (Measured(value=71.6, sure=0.97), "72 a minute, a first reading", "72 a minute, sure"),
    (Measured(value=14.2, sure=0.84, witnessed=True), "14 a minute, fairly sure", "14 a minute, fairly sure"),
    (Measured(value=60, sure=0.9, witnessed=True), "60 a minute, sure", "60 a minute, sure"),
    *((found, words, words) for found, words in (
        (Measured(why="you moved"), "could not be read: you moved"),
        (Measured(why="too dark"), "could not be read: it was too dark"),
        (Measured(why="no face"), "could not be read: your face was not in the picture"),
        (Measured(why="no shoulders"), "could not be read: your shoulders were not in the picture"),
        (Measured(why="too short"), "could not be read: it was too short"),
        (Measured(why="not sure"), "could not be read: it was not clear enough"),
        (Measured(why="somebody else sat down"), "could not be read: somebody else sat down"),
        (Measured(), "could not be read"),
    )),
])
def test_a_number_comes_with_its_doubt_or_says_why_there_is_none(
    found: Measured, of_the_pulse: str, of_the_breathing: str
) -> None:
    assert (pulse(found), breathing(found)) == (of_the_pulse, of_the_breathing)


def test_every_reason_of_the_reading_becomes_something_to_read() -> None:
    for why in get_args(Why):
        said = breathing(Measured(why=why))
        assert said == "could not be read: you moved" if why == "you moved" else why not in said.split(": ")


def test_the_seconds_that_are_left_never_say_that_it_is_over_before_it_is() -> None:
    assert [left(rest) for rest in (60_000, 59_999, 41_001, 1_001, 1_000, 1)] == [
        "60 seconds left", "60 seconds left", "42 seconds left", "2 seconds left", "1 second left",
        "1 second left",
    ]


def test_when_it_was_is_told_on_the_same_day_alone() -> None:
    look = LookView(at=AT, pulse=Measured(value=72, sure=1))
    assert when(look, AT + 3_600_000, calendar()) == "Read at 15:28. None of it is medical."
    assert when(look, AT + 3_600_000, calendar(hours24=False)) == "Read at 3:28 pm. None of it is medical."
    assert when(look, AT + DAY_MS, calendar()) == "" and when(LookView(), AT, calendar()) == ""
