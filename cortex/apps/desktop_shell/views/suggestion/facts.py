"""What a suggestion rests on, for whoever asks why."""

from __future__ import annotations

from collections.abc import Sequence

from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rule import Rule
from cortex.apps.desktop_shell.ui.text import Text


class Facts(Group):
    """One below the other, under a line. Without any it is not there."""

    def __init__(self, what: str) -> None:
        super().__init__(what)
        self._column = Column(self)
        self._lines: list[Text] = []
        self._rule = Rule("edge")
        present(self, False)

    @property
    def words(self) -> str:
        return " ".join(line.text() for line in self._lines)

    def tell(self, facts: Sequence[str]) -> None:
        if [line.text() for line in self._lines] == list(facts):
            return
        for line in self._lines:
            line.hide()
            line.deleteLater()
        self._lines = [Text(fact, "body", "ink_2") for fact in facts]
        for index, line in enumerate(self._lines):
            line.setContentsMargins(0, 2 if index else 12, 0, 2)
        self._column.set_parts([self._rule, *self._lines])
        present(self, bool(facts))
