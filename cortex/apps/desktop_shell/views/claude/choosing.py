"""What may go along with one request."""

from __future__ import annotations

import json
from collections.abc import Mapping, MutableMapping
from typing import Any, Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.claude.what_goes import KINDS, LONGEST_NOTE, Choice
from cortex.apps.desktop_shell.views.settings.leaf import Leaf

_CHOSEN: Final = "may_go_to_claude"
"""Under which the preferences keep the kinds. No word of any request is kept, and no note."""


class Choosing(Leaf):
    """Everything is off until somebody switches it on. What they chose last is remembered."""

    changed = Signal()

    def __init__(self, kept: MutableMapping[str, Any]) -> None:
        super().__init__(
            "Nothing goes yet.",
            "Choose what may go to Claude. Then you see the request, word for word, and it goes if"
            " you send it.",
        )
        self._kept = kept
        last = _recall(kept)
        self.switches = {kind.id: Switch(kind.id in last) for kind in KINDS}
        rows: list[QWidget] = []
        for kind in KINDS:
            self.switches[kind.id].clicked.connect(self._keep)
            rows.append(Row(kind.name, kind.help, self.switches[kind.id]))
        listed = Group("What may go to Claude")
        Column(listed).set_parts(rows)
        self.note = Field("Your note", hint="Add a note for this one request")
        self.note.line.setMaxLength(LONGEST_NOTE)
        self.note.line.textChanged.connect(self.changed)
        self.add(listed)
        self.add(self.note, gap=BLOCK)

    @property
    def choice(self) -> Choice:
        chosen = frozenset(name for name, switch in self.switches.items() if switch.isChecked())
        return Choice(chosen, self.note.text)

    def forget_note(self) -> None:
        """It was for one request, and that has gone."""

        self.note.line.clear()
        self.note.commit()

    def _keep(self) -> None:
        self._kept[_CHOSEN] = json.dumps(sorted(self.choice.kinds))
        self.changed.emit()


def _recall(kept: Mapping[str, Any]) -> frozenset[str]:
    """Whatever cannot be read was not chosen."""

    try:
        names = json.loads(kept.get(_CHOSEN, "[]"))
        return frozenset(kind.id for kind in KINDS if kind.id in names)
    except (TypeError, ValueError):
        return frozenset()


__all__ = ["Choosing"]
