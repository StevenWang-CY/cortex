"""Browser and editor: which of them talk to Cortex, and how to have the others do so."""

from __future__ import annotations

from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.model import about, first_line
from cortex.apps.desktop_shell.views.programs.rows import ProgramRows
from cortex.apps.desktop_shell.views.settings.leaf import Leaf


class ProgramsPage(Leaf):
    """``programs`` is the same as on the first day, and hears who is connected."""

    def __init__(self, programs: Programs) -> None:
        super().__init__()
        self._programs = programs
        self.rows = ProgramRows(programs)
        self.add(self.rows)
        self.back.connect(programs.look)
        programs.changed.connect(self._follow)
        self._follow()

    def _follow(self) -> None:
        if self._programs.looked:
            there = self._programs.standings, self._programs.others
            self.first_line.tell(first_line(*there))
            self.about.setText(about(*there))


__all__ = ["ProgramsPage"]
