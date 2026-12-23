"""One row for each browser and editor, and under it the steps that only its owner can take."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.stops import Stop, Stops
from cortex.apps.desktop_shell.ui.text import Text, say
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.known import Program
from cortex.apps.desktop_shell.views.programs.model import Standing, Step, if_that_fails, steps
from cortex.apps.desktop_shell.views.programs.this_mac import MISPLACED
from cortex.apps.desktop_shell.views.settings.seen import Seen

_AGAIN_MS: Final = 2_000
"""How often to see whether somebody has got on with their steps, while they are at it."""


class ProgramRows(QWidget):
    """All of them. The page they stand on has ``programs`` look when somebody comes to it."""

    def __init__(self, programs: Programs) -> None:
        super().__init__()
        self._programs = programs
        self.rows: dict[str, ProgramRow] = {}
        self.misplaced = Notice()
        self._above, listed = QWidget(), QWidget()
        Column(self._above, bottom=BLOCK).put(self.misplaced)
        self._listed = Column(listed)
        column = Column(self)
        column.put(self._above)
        column.put(listed)
        self._again = QTimer(self, interval=_AGAIN_MS)
        self._again.timeout.connect(programs.look_for_extensions)
        self._seen = Seen(self)
        self._seen.changed.connect(self._wait)
        programs.changed.connect(self._follow)
        self._follow()

    def _follow(self) -> None:
        standings = {standing.program.id: standing for standing in self._programs.standings}
        for name in self.rows.keys() - standings.keys():
            gone = self.rows.pop(name)
            gone.hide()
            gone.deleteLater()
        for name, standing in standings.items():
            if name not in self.rows:
                self.rows[name] = ProgramRow(standing.program, self._programs)
            self.rows[name].show_standing(standing)
        self._listed.set_parts([self.rows[name] for name in standings])
        present(self._above, self._programs.misplaced)
        if self._programs.misplaced:
            self.misplaced.tell(MISPLACED)
        self._wait()

    def _wait(self) -> None:
        """Look again only as long as there is something to wait for, and somebody to see it."""

        waiting = any(
            standing.phase == "yours" and standing.found is not None and not standing.found.extension
            for standing in self._programs.standings
        )
        if not (waiting and self._seen.now):
            self._again.stop()
        elif not self._again.isActive():
            self._again.start()


class ProgramRow(QWidget):
    """How one of them stands, with one button that does all that Cortex can do."""

    def __init__(self, program: Program, programs: Programs) -> None:
        super().__init__()
        self.act = Button("")
        self.act.clicked.connect(lambda: programs.connect_to(program.id))
        self.row = Row(program.name, "", self.act, role="head")
        self.left = _Left(program.name)
        self.left.page.clicked.connect(lambda: programs.show_page(program.id))
        column = Column(self)
        column.put(self.row)
        column.put(self.left)
        self._shown: Standing | None = None

    def show_standing(self, standing: Standing) -> None:
        if standing == self._shown:
            return
        before, self._shown = self._shown, standing
        left = steps(standing)
        self.left.show_steps(left, if_that_fails(standing))
        busy = standing.phase == "doing"
        if not standing.act:
            # Never to the button of the next program.
            hand_on(self.act, self.left.page if left else self.row.title)
        if not busy:
            self.act.setText(standing.act)
        self.act.set_busy(busy, standing.act)
        self.row.set_help(standing.line)
        if before is not None and before.found is not None and before.line != standing.line and self.isVisible():
            say(self.row.help, f"{standing.program.name}: {standing.line}")


class _Left(QWidget):
    """What is left to do. It belongs to the row above it, so the space is below."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.steps = Stops(f"What is left to do in {name}")
        self.hint = Text("", "body", "ink_3")
        self.page = Button("")
        self.page.set_about(name)
        under = Bar()
        under.put(self.page)
        column = Column(self, bottom=SNUG)
        column.put(self.steps)
        column.put(self.hint, HAIR)
        column.put(under, HAIR)

    def show_steps(self, left: Sequence[Step], hint: str) -> None:
        """``hint``: what to do on the page if the steps do not help. Nobody has been there yet."""

        self.steps.set_stops([
            Stop(
                f"{index} {step.text}", step.text, step.where, "full" if step.done else "open",
                "done" if step.done else "",
            )
            for index, step in enumerate(left)
        ])
        self.hint.setText(hint)
        self.page.setText("Open that page" if hint else "Open the page again")
        present(self, bool(left))


__all__ = ["ProgramRow", "ProgramRows"]
