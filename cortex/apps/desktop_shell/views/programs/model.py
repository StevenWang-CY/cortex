"""How a browser or an editor stands with Cortex, and what there is to say about it.

"Connected" is said for one reason only: its extension is talking to Cortex now. That a
file is in its place, or that a page was opened, is less, and the words say how much less.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from cortex.apps.desktop_shell.views.programs.known import KNOWN, Program
from cortex.libs.schemas import realtime
from cortex.services.presentation.words import listed, sentence

Phase = Literal["looking", "apart", "doing", "yours", "lost", "off", "old", "set up", "connected"]


_OLD: Final = "Its extension is from an earlier Cortex."


@dataclass(frozen=True, slots=True)
class Found:
    """What a look at one of them has shown."""

    extension: bool
    """Cortex's extension is in it."""
    reaches: bool = True
    """It can find Cortex. An editor always can; a browser has to be told where it is."""
    enabled: bool = True
    """Nobody has switched the extension off. Of an editor that cannot be seen."""
    old: bool = False
    """It came with an earlier Cortex. An editor keeps what was put into it. A browser has it from the
    folder in the app, and so it gets another one with the app."""


@dataclass(frozen=True, slots=True)
class Standing:
    """All that is known about one of them. ``phase`` is what it comes to."""

    program: Program
    found: Found | None = None
    doing: bool = False
    """Cortex is connecting it at this moment."""
    handed_over: bool = False
    """Cortex has done its part, and the rest only a person can do. Of an editor that is connected:
    a new extension is in it, and the old one runs until they load the window anew."""
    page_open: bool | None = None
    """Whether the page on which they do it could be opened. ``None`` if there was no need,
    because the extension was there already. If it is taken away then, all begins anew."""
    trouble: str = ""
    """Why the last attempt came to nothing, and what to do about it."""
    heard: bool = False
    """Its extension is talking to Cortex now."""
    can_connect: bool = True
    """Cortex is in a place where others can find it. Elsewhere nothing would come of a press."""

    @property
    def is_old(self) -> bool:
        """Somebody has to have it replaced, also if it still understands Cortex."""

        return self.found is not None and self.found.old

    @property
    def _failed(self) -> bool:
        """The last press came to nothing, and there is still something to press for."""

        return bool(self.trouble) and not self.doing and (self.is_old or not self.heard)

    @property
    def phase(self) -> Phase:
        if self.heard and not (self.doing and self.is_old):
            return "connected"
        if self.doing:
            return "doing"
        if self.found is None:
            return "looking"
        if self.found.extension and not self.found.enabled:
            return "off"
        is_theirs = self.handed_over and self.program.kind == "browser" and self.found.reaches
        if is_theirs and (self.found.extension or not self.is_short):
            return "yours"
        if self.is_old:
            return "old"
        if self.found.extension:
            return "set up" if self.found.reaches else "lost"
        return "apart"

    @property
    def is_short(self) -> bool:
        """The extension was there, and its owner has only to start the browser again."""

        return self.page_open is None

    @property
    def line(self) -> str:
        """How it stands, in a sentence or two."""

        name = self.program.name
        if self._failed:
            return self.trouble
        return {
            "connected": self._is_connected,
            "doing": "One moment.",
            "looking": "",
            "yours": self._is_yours,
            "set up": f"Set up. Open {name}, or if it is open, {self._again}",
            "lost": f"The extension is there, but {name} can’t find Cortex.",
            "off": f"Switched off in {name}.",
            "old": _OLD,
            "apart": self._takes if self.can_connect else "Not connected.",
        }[self.phase]

    @property
    def _is_connected(self) -> str:
        if self.is_old:
            return f"Connected. {_OLD}"
        if self.handed_over:
            return f"Connected. The new extension begins once you {self._again}"
        return "Connected."

    @property
    def _is_yours(self) -> str:
        """Where it goes on, and why a browser wants so much of somebody."""

        if self.found is not None and self.found.extension:
            return "One step is left. This page goes on by itself."
        name = self.program.name
        return (
            f"The rest is yours, in {name}. No store has the extension yet, so {name} takes it from a"
            " folder, and wants “Developer mode” for that."
        )

    @property
    def _takes(self) -> str:
        if self.program.kind == "browser":
            return "It takes about a minute, and some of it is yours to do."
        return "It takes a few seconds."

    @property
    def _again(self) -> str:
        if self.program.kind == "browser":
            return "quit it with Command-Q and open it again."
        return "press Shift-Command-P there and choose “Reload Window”."

    @property
    def act(self) -> str:
        """What there is to press beside it. Nothing, if nothing would help."""

        if not self.can_connect:
            return ""
        if self._failed:
            return "Try again"
        return {
            "apart": "Connect", "doing": "Updating…" if self.is_old else "Connecting…",
            "lost": "Connect again", "set up": "Connect again", "old": "Update",
            "connected": "Update" if self.is_old else "", "off": f"Open {self.program.page}",
        }.get(self.phase, "")


@dataclass(frozen=True, slots=True)
class Step:
    """Something to be done by hand, or a thing that is done."""

    text: str
    where: str = ""
    done: bool = False


def steps(standing: Standing) -> tuple[Step, ...]:
    """What is left to do by hand until a browser is connected.

    A browser takes in an extension from a folder only by its owner's hand. That it is
    there can be seen from here, and it is the same for the three steps that lead to it.
    """

    program, found = standing.program, standing.found
    if standing.phase != "yours" or found is None:
        return ()
    there, name = found.extension, program.name
    anew = Step(f"Quit {name} with Command-Q, and open it again", "not only its windows")
    if standing.is_short:
        return (anew,)
    opened = () if standing.page_open else (Step(f"Open {program.page} in {name}", done=there),)
    return (
        *opened,
        Step("Switch on “Developer mode”", program.switch_at, there),
        Step("Press “Load unpacked”", done=there),
        Step("Press Shift-Command-G, Command-V, and Return twice", "that finds the folder", there),
        anew,
    )


def if_that_fails(standing: Standing) -> str:
    """What to try next. An extension that was there before and is not heard from may be broken."""

    if standing.phase != "yours" or not standing.is_short:
        return ""
    program = standing.program
    return f"If that does not help, remove Cortex at {program.page}, come back, and connect it anew."


# -- all of them together ---------------------------------------------------

ABOUT: Final = (
    "Cortex sees which page or file is in front of you, and opens one for you once you agree."
)
NOT_YET: Final = (
    "Once connected, Cortex sees which page or file is in front of you, and opens one for you if you"
    " agree. Until then it draws your day, and all it offers is a break."
)
WORKS_WITH: Final = (
    "Cortex works with Chrome, Edge, VS Code, Cursor and VSCodium. Without one of them it draws your"
    " day, and all it offers is a break."
)


@dataclass(frozen=True, slots=True)
class Heard:
    """Who is talking to Cortex now."""

    here: frozenset[str] = frozenset()
    """Those that have a row, by their ids."""
    others: tuple[str, ...] = ()
    """Those that have none, as a sentence calls them: "a browser", "Windsurf"."""


def who_is_heard(standings: Sequence[Standing], company: realtime.Connected) -> Heard:
    """What the extensions say of themselves that are talking to Cortex."""

    here: set[str] = set()
    others: dict[str, None] = {}
    for one in company.programs:
        row = next((standing.program.id for standing in standings if _is(standing.program, one)), None)
        if row is not None:
            here.add(row)
        else:
            others[_called(one)] = None
    return Heard(frozenset(here), tuple(others))


def _is(program: Program, one: realtime.Program) -> bool:
    """A browser may leave out its name: no two of them come as the same."""

    if program.speaks_as != one.kind:
        return False
    return program.full_name == one.name or (program.kind == "browser" and not one.name)


def _called(one: realtime.Program) -> str:
    """As this page calls it, or as it calls itself."""

    known = {program.full_name: program.name for program in KNOWN}
    return known.get(one.name, one.name) or ("an editor" if one.kind == "vscode" else "a browser")


def first_line(standings: Sequence[Standing], others: Sequence[str] = ()) -> str:
    """What somebody wants to know who comes to this page. ``others``: of :class:`Heard`."""

    if trouble := in_the_way(standings):
        return trouble
    names = [*(standing.program.name for standing in standings if standing.heard), *others]
    if names:
        return sentence(f"{listed(names)} {'is' if len(names) == 1 else 'are'} connected")
    if not standings:
        return "Nothing here to connect."
    return "Nothing is connected yet." if _is_alone(standings) else "Nothing is connected right now."


def _is_alone(standings: Sequence[Standing]) -> bool:
    """None of them has Cortex's extension."""

    return not any(one.heard or (one.found is not None and one.found.extension) for one in standings)


def in_the_way(standings: Sequence[Standing]) -> str:
    """What does not work any more without anybody's doing. That goes before what is well. Whoever was
    never connected, or was switched off, is no trouble: that may be just what they want."""

    lost = [standing.program.name for standing in standings if standing.phase == "lost"]
    return sentence(f"{listed(lost)} can’t find Cortex") if lost else to_update(standings)


def to_update(standings: Sequence[Standing]) -> str:
    """Who still has the extension of an earlier Cortex. Nothing, if that is nobody."""

    names = [standing.program.name for standing in standings if standing.is_old]
    if not names:
        return ""
    return sentence(f"{listed(names)} {'needs' if len(names) == 1 else 'need'} the new extension")


def about(standings: Sequence[Standing], others: Sequence[str] = ()) -> str:
    """What it is good for, and what there is without it. On a Mac without any of them, what Cortex
    could work with."""

    if not standings and not others:
        return WORKS_WITH
    return NOT_YET if not others and _is_alone(standings) else ABOUT


__all__ = [
    "ABOUT", "NOT_YET", "WORKS_WITH", "Found", "Heard", "Phase", "Standing", "Step", "about", "first_line",
    "if_that_fails", "in_the_way", "steps", "to_update", "who_is_heard",
]
