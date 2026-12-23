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

Phase = Literal["looking", "apart", "doing", "yours", "lost", "off", "set up", "connected"]


@dataclass(frozen=True, slots=True)
class Found:
    """What a look at one of them has shown."""

    extension: bool
    """Cortex's extension is in it."""
    reaches: bool = True
    """It can find Cortex. An editor always can; a browser has to be told where it is."""
    enabled: bool = True
    """Nobody has switched the extension off. Of an editor that cannot be seen."""


@dataclass(frozen=True, slots=True)
class Standing:
    """All that is known about one of them. ``phase`` is what it comes to."""

    program: Program
    found: Found | None = None
    doing: bool = False
    """Cortex is connecting it at this moment."""
    handed_over: bool = False
    """Cortex has done its part, and the rest only a person can do."""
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
    def phase(self) -> Phase:
        if self.heard:
            return "connected"
        if self.doing:
            return "doing"
        if self.found is None:
            return "looking"
        if self.found.extension and not self.found.enabled:
            return "off"
        if self.handed_over and self.found.reaches and (self.found.extension or not self.is_short):
            return "yours"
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
        if self.trouble and not self.heard and not self.doing:
            return self.trouble
        return {
            "connected": "Connected.",
            "doing": "One moment.",
            "looking": "",
            "yours": self._is_yours,
            "set up": f"Set up. It joins in when {name} is open. If it is open already: {self._again}",
            "lost": f"The extension is there, but {name} can’t find Cortex.",
            "off": f"The extension is there, but it is switched off in {name}.",
            "apart": f"Not connected. {self._takes}" if self.can_connect else "Not connected.",
        }[self.phase]

    @property
    def _is_yours(self) -> str:
        there = self.found is not None and self.found.extension
        if there and not self.is_short:
            return "The extension is there. One step is left."
        rest = "One step is left" if there else "The rest is yours"
        return f"Cortex has done its part. {rest}, and this page goes on by itself."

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
        if self.trouble and not self.heard and not self.doing:
            return "Try again"
        return {
            "apart": "Connect", "doing": "Connecting…", "lost": "Connect again",
            "set up": "Connect again", "off": f"Open {self.program.page}",
        }.get(self.phase, "")


@dataclass(frozen=True, slots=True)
class Step:
    """Something to be done by hand, or a thing that is done."""

    text: str
    where: str = ""
    done: bool = False


def steps(standing: Standing) -> tuple[Step, ...]:
    """The way from Cortex's part to a browser that is connected.

    A browser takes in an extension from a folder only by its owner's hand. That it is
    there can be seen from here, and it is the same for the three steps that lead to it.
    """

    program, found = standing.program, standing.found
    if standing.phase != "yours" or found is None:
        return ()
    there, name = found.extension, program.name
    begun = Step(f"{name} knows where Cortex is", done=True)
    anew = Step(f"Quit {name} with Command-Q, and open it again", "not only its windows")
    if standing.is_short:
        return (begun, anew)
    opened = () if standing.page_open else (Step(f"Open {program.page} in {name}", done=there),)
    return (
        begun, *opened,
        Step("Switch on “Developer mode”", program.switch_at, there),
        Step("Press “Load unpacked”", done=there),
        Step("Press Shift-Command-G, Command-V, and Return twice", "the folder is copied", there),
        anew,
    )


def if_that_fails(standing: Standing) -> str:
    """What to try next. An extension that was there before and is not heard from may be broken."""

    if standing.phase != "yours" or not standing.is_short:
        return ""
    program = standing.program
    return (
        f"If that does not help, open {program.page} in {program.name}, remove Cortex there, and come"
        " back. Then you can connect it anew."
    )


# -- all of them together ---------------------------------------------------

ABOUT: Final = (
    "A browser tells Cortex which page is in front of you, and an editor which file. Then Cortex"
    " can open one for you, once you have agreed."
)
WORKS_WITH: Final = (
    "Cortex works with Chrome, Edge, VS Code, Cursor and VSCodium. Without one of them your day"
    " still draws itself, but there is nothing Cortex could suggest."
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

    names = [*(standing.program.name for standing in standings if standing.heard), *others]
    if names:
        return sentence(f"{listed(names)} {'is' if len(names) == 1 else 'are'} connected")
    if not standings:
        return "Nothing here to connect."
    if any(standing.found is not None and standing.found.extension for standing in standings):
        return "Nothing is connected right now."
    return "Nothing is connected yet."


def about(standings: Sequence[Standing], others: Sequence[str] = ()) -> str:
    """What it is good for, or on a Mac without any of them, what Cortex could work with."""

    return ABOUT if standings or others else WORKS_WITH


__all__ = [
    "ABOUT", "WORKS_WITH", "Found", "Heard", "Phase", "Standing", "Step", "about", "first_line",
    "if_that_fails", "steps", "who_is_heard",
]
