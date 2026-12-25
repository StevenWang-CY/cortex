"""The stops but for Claude's: what each says, what it asks, and what an answer does."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal

from cortex.apps.desktop_shell.theme.metrics import BLOCK
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.model import (
    ABOUT,
    about,
    first_line,
    in_the_way,
    to_update,
)
from cortex.apps.desktop_shell.views.programs.rows import ProgramRows
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, on_off
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup.gone import what_has_gone

ESTIMATE: Final = "keyboard_and_mouse"
"""The setting that switches the estimate on and off: it knows no more than these two tell."""
_CONNECT: Final = "Connect what you work in."
WAITS: Final = "What you choose here waits."


class SetupStop(Leaf):
    """One of them. ``main`` and ``aside`` are the words on the two buttons under it. One without
    words is not there.

    ``answer`` is what the main button does, and ``pass_by`` what the other one does. ``left`` says
    that this one is done with, and ``changed`` that the buttons may have other words now.
    """

    left = Signal()
    changed = Signal()

    is_told = True
    """Whether all of it was on the screen. Before that it is behind nobody."""
    waits = ""
    """What it means for this stop that Cortex is not there. Without words it needs nothing of it."""

    @property
    def main(self) -> str:
        return "Go on"

    @property
    def ready(self) -> bool:
        """Whether the main button can do what it says."""

        return True

    @property
    def waiting(self) -> str:
        """What the main button says while it does that. Nothing, if it is done or not begun."""

        return ""

    @property
    def aside(self) -> str:
        """The way past it, if the main button is none."""

        return ""

    def answer(self) -> None:
        self.left.emit()

    def pass_by(self) -> None:
        self.left.emit()


class WhatItDoes(SetupStop):
    def __init__(self) -> None:
        super().__init__(
            "Cortex keeps your place.",
            "It draws your day as one line, across every Mac you work on. When you go round in"
            " circles it says so once, offers a step, and undoes it if you ask.",
        )

    @property
    def main(self) -> str:
        return "Begin"


class FocusAndStrain(SetupStop):
    """Nothing on the Mac has to be allowed for it, so there is one switch, and it is on."""

    waits = WAITS

    def __init__(self, store: Store, *, is_new: bool = False) -> None:
        """``is_new``: for somebody who knows Cortex without it, that is why the window is there. And
        what they know and this one does not do any more, they read here as well."""

        super().__init__(
            "New in Cortex: it estimates how long you stay with one thing." if is_new
            else "Cortex can tell how long you stay with one thing.",
            "The line of your day is heavier there. If that is wrong, press it and say so.",
        )
        self.add(on_off(
            store, ESTIMATE, "Estimate focus and strain",
            "From which program and page is in front, and for how long. Never which keys, and never"
            " what you write. It stays on this Mac.",
        ), BLOCK)
        self._sites, self._others = store.own_sites, True
        self.is_told = not self._sites
        self.gone = Row("What has gone", what_has_gone(self._sites))
        if is_new or self._sites:
            self.add(self.gone, 0)

    def apply_others(self, there: bool) -> None:
        """Whether others may see the screen."""

        self._others = there
        self.gone.set_help(what_has_gone(self._sites, others=there))

    def was_seen(self) -> None:
        """It was on the screen as it is now."""

        self.is_told = self.is_told or not self._others


class ProgramsStop(SetupStop):
    """What there is to connect stands in the rows, each with its button. So the way on is no main
    button until something is connected."""

    waits = "Nothing can connect until it runs."

    def __init__(self, programs: Programs) -> None:
        super().__init__(_CONNECT, ABOUT)
        self._programs = programs
        self.add(ProgramRows(programs), BLOCK)
        self.back.connect(programs.look)
        programs.changed.connect(self._follow)
        self._follow()

    def _follow(self) -> None:
        standings, others = self._programs.standings, self._programs.others
        heard = bool(others) or any(standing.heard for standing in standings)
        if self._programs.looked:
            asks = _CONNECT if standings and not heard else ""
            self.first_line.tell(in_the_way(standings) or asks or first_line(standings, others))
            self.about.setText(about(standings, others))
        self.changed.emit()

    @property
    def ready(self) -> bool:
        """Something is connected and nothing is to be updated, or there is nothing here that could be."""

        standings = self._programs.standings
        heard = bool(self._programs.others) or any(one.heard for one in standings)
        return not standings or (heard and not to_update(standings))

    @property
    def main(self) -> str:
        return "Go on" if self.ready else ""

    @property
    def aside(self) -> str:
        return "" if self.ready else "Go on"


class AnotherMac(SetupStop):
    """Most people have one. For them this is the end, and their own day begins. Linking takes more
    than a question, so it is done on its own page in Settings."""

    link_wanted = Signal()

    def __init__(self) -> None:
        super().__init__(
            "Do you work on another Mac?",
            "Link the two, and your day is one line across both. If you allow it, what you left on the"
            " one is offered on the other. It takes a small relay that you run yourself.",
        )

    @property
    def main(self) -> str:
        return "Show my day"

    @property
    def aside(self) -> str:
        return "Link another Mac"

    def pass_by(self) -> None:
        self.link_wanted.emit()


__all__ = ["WAITS", "AnotherMac", "FocusAndStrain", "ProgramsStop", "SetupStop", "WhatItDoes"]
