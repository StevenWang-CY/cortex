"""Things that belong together."""

from __future__ import annotations

from PySide6.QtWidgets import QGroupBox


class Group(QGroupBox):
    """Has a name for those who listen, and draws nothing: space does that."""

    def __init__(self, what: str) -> None:
        super().__init__()
        self.setProperty("bare", True)
        self.setAccessibleName(what)
