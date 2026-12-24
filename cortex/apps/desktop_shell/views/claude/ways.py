"""How Claude is asked: each request shown first, or not."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal

from cortex.apps.desktop_shell.theme.metrics import HAIR
from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.keyboard import hand_on
from cortex.apps.desktop_shell.views.settings.leaf import Section, Told

_SHOWN: Final = "Show me each request"
_ABOUT_SHOWN: Final = (
    "A suggestion comes as Cortex writes it, with “Ask Claude” beside it. That shows you every word"
    " first, and nothing goes before you send it."
)
_AHEAD: Final = "Go ahead"
_ABOUT_AHEAD: Final = (
    "Cortex asks Claude while it prepares a suggestion, so that the better one comes at once. You read"
    " an example first, and choose what may go along."
)


class Ways(Section):
    """The one that holds is marked. To the other one leads an example, and back leads one press."""

    example_wanted = Signal()
    taken_back = Signal()

    def __init__(self) -> None:
        super().__init__("How Claude is asked")
        self.example, self.back = Button("Read an example"), Button("Take it back")
        self.example.clicked.connect(self.example_wanted)
        self.back.clicked.connect(self.taken_back)
        self.shown_now = Told(_SHOWN, _ABOUT_SHOWN, marked="now")
        self._shown = Told(_SHOWN, _ABOUT_SHOWN)
        self.ahead = Told(_AHEAD, _ABOUT_AHEAD, self.example)
        self.ahead_now = Told(_AHEAD, "", self.back, marked="now")
        self.add(self.shown_now, self._shown, self.ahead, self.ahead_now, gap=HAIR)
        self.tell(ahead=False)

    def tell(
        self, *, ahead: bool, note: str = "", why_not: str = "", asked_for: bool = False
    ) -> None:
        """``note``: since when somebody has let it go ahead, and for what. ``why_not``: why it does
        not any more, or why that could not be ``asked_for`` just now."""

        for row, there in (
            (self.shown_now, not ahead), (self._shown, ahead), (self.ahead, not ahead),
            (self.ahead_now, ahead),
        ):
            if not there:
                hand_on(row, self.back if ahead else self.example)
            present(row, there)
        self.ahead_now.set_help(note)
        self.ahead.tell("" if ahead else why_not, in_view=asked_for)


__all__ = ["Ways"]
