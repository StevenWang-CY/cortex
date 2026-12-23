"""Whether everything works, what helps if not, and what a report says about it. No Qt."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final, Literal

from cortex.apps.desktop_shell.views.settings.macs_sight import first_sentence
from cortex.apps.desktop_shell.views.settings.store import MOMENT, as_said
from cortex.libs.schemas.realtime import StateUpdatePayload
from cortex.libs.schemas.views import MacsView, Quieted
from cortex.services.presentation.words import Calendar, count, listed, number, sentence

FORM: Final = "https://github.com/StevenWang-CY/cortex/issues/new?template=bug_report.yml"
"""Where a problem is reported. Whoever opens it has sent nothing yet, so nothing is in it."""
_REPORTED: Final = 20
"""Events. What was before them has little to do with what is wrong now."""

Helps = Literal["", "start", "macs", "programs"]
"""To start Cortex, or a page of Settings by its name."""


@dataclass(frozen=True, slots=True)
class Health:
    """All that is known about how Cortex is doing."""

    away: tuple[str, str] | None = None
    """A title and a text, while it isn't there at all."""
    stopped: bool = False
    """It can be started."""
    paused: Quieted | None = None
    silent: bool = False
    """It was asked, and nothing has come for a while."""
    update: StateUpdatePayload | None = None
    """What it has said last."""
    troubles: Mapping[str, str] = field(default_factory=dict)
    """What is switched on and does not work, by the names the daemon has for it, and why."""
    macs: MacsView | None = None
    resting: str = ""
    """Why it says nothing by itself just now, though all is well."""

    @property
    def awake(self) -> bool:
        """Nothing is known against it: it is there, measures, and answers."""

        return self.away is None and self.paused is None and not self.silent

    @property
    def programs(self) -> frozenset[str]:
        """Those that are connected and see what somebody works on. This app does not."""

        return frozenset(self.update.connected_clients if self.update is not None else ()) & _PROGRAMS.keys()


_PROGRAMS: Final = {"chrome": "Chrome", "edge": "Edge", "vscode": "the editor"}


# -- does it work? ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Said:
    line: str
    about: str = ""
    helps: Helps = ""


_TROUBLES: Final = {
    "keyboard_and_mouse": "Cortex can’t tell whether you are at the keyboard.",
    "front": "Cortex can’t tell which program is in front.",
    "settings": "Settings can’t be written down.",
}


def first_line(health: Health) -> Said:
    """The worst comes first. That everything works is only said if Cortex could speak now."""

    update, macs = health.update, health.macs
    if health.away is not None:
        return Said(*health.away, "start" if health.stopped else "")
    if health.paused is not None:
        return Said(sentence(health.paused.title), health.paused.detail)
    if health.silent:
        return Said("Cortex does not answer.", (
            "It may be busy. If this stays, quit Cortex in the menu bar and open it again."
        ))
    if update is not None and update.store.degraded:
        return Said("What you do now is not kept.", (
            "Cortex can’t write it down. Look whether the disk is full, then open Cortex again."
        ))
    for name, why in health.troubles.items():
        if why:
            return Said(_TROUBLES.get(name, "Something does not work."), as_said(why))
    if macs is not None and macs.trouble is not None:
        return Said(macs.trouble.title, macs.trouble.text, "macs")
    if macs is not None and macs.state == "apart":
        return Said(*first_sentence(macs.line), "macs")
    if update is None or (macs is not None and macs.state == "connecting"):
        return Said(MOMENT)
    if not health.programs:
        return Said("Cortex can’t notice anything yet.", "Connect a browser or your editor.", "programs")
    return Said("Everything works.", health.resting)


# -- what it needs ----------------------------------------------------------


def stored_line(update: StateUpdatePayload) -> str:
    store = update.store
    if store.degraded:
        return "What you do now is lost: it can’t be written down."
    line = "Your days are written down on this Mac."
    if store.set_aside:
        damaged = count(store.set_aside, "suggestion").capitalize()
        left = "was damaged and is" if store.set_aside == 1 else "were damaged and are"
        line += f" {damaged} from earlier {left} left aside."
    return line


def programs_line(programs: frozenset[str]) -> str:
    names = [name for kind, name in _PROGRAMS.items() if kind in programs]
    if not names:
        return "Neither a browser nor an editor is connected."
    return sentence(f"{listed(names)} {'is' if len(names) == 1 else 'are'} connected")


def macs_line(macs: MacsView | None) -> str:
    """Nothing if there is no link: somebody with one Mac is missing nothing. What it means if
    they are apart stands at the head of the page."""

    if macs is None or (macs.trouble is None and len(macs.macs) < 2):
        return ""
    return macs.trouble.title if macs.trouble is not None else first_sentence(macs.line)[0]


# -- a report ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class System:
    cortex: str
    macos: str
    machine: str

    @property
    def line(self) -> str:
        return f"macOS {self.macos}, {'Apple silicon' if self.machine == 'arm64' else self.machine}"


def report(system: System, health: Health, calendar: Calendar) -> str:
    """What goes along with a report. A stranger reads it, perhaps weeks later: nobody and nothing
    of theirs is named, and an event has its date."""

    update, macs = health.update, health.macs
    lines = [f"Cortex {system.cortex}", system.line, f"running: {_running(health)}"]
    if update is not None:
        lines.append(f"written down: {'no' if update.store.degraded else 'yes'}")
        lines += [f"damaged: {update.store.set_aside}"] if update.store.set_aside else []
        lines.append(f"connected: {', '.join(sorted(health.programs)) or 'nothing'}")
    if macs is not None:
        lines.append(f"Macs: {number(len(macs.macs))}, {macs.state}")
    lines += [f"{name}: {why}" for name, why in health.troubles.items() if why]
    for event in update.happened[:_REPORTED] if update is not None else ():
        day = calendar.short_date(calendar.moment(event.at).date())
        lines.append(f"{day} {calendar.clock(event.at)} {event.text}")
    return "\n".join(lines)


def _running(health: Health) -> str:
    if health.away is not None:
        return "no"
    if health.paused is not None:
        return "paused"
    if health.silent:
        return "yes, but it does not answer"
    return "unknown" if health.update is None else "yes"


__all__ = [
    "FORM", "Health", "Helps", "Said", "System", "first_line", "macs_line", "programs_line", "report",
    "stored_line",
]
