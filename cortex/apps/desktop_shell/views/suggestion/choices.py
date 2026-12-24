"""The last line of the card: what can be pressed, and the note beside it."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BUTTON_HEIGHT
from cortex.apps.desktop_shell.ui.arrange import Bar, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.keyboard import give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.suggestion.model import Act, Line
from cortex.libs.schemas.views import Choice

_ASIDES: Final = 3
"""No document has more."""


class Choices(QWidget):
    """The buttons are always the same few, and every document gives them other words.

    Whoever is here with the keyboard stays here, and nobody else is brought here. From one
    main button it goes to the next, however long that takes. If there is none, it waits at the
    card itself and not at a way out: the next Return would say the opposite of what was meant.
    """

    chosen = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.main = Button("", "main")
        self.marked = Button("", "marked")
        self.note = Text("", "body", "ink_2")
        self.asides = [Button("") for _ in range(_ASIDES)]
        self.why = Button("")
        self.buttons = (self.main, self.marked, *self.asides, self.why)
        self._acts: dict[Button, Act] = {}
        self._over = False
        self._waits: bool | None = None
        """The keyboard waits at the card, and whether it had come by a key."""

        self._line = _Line(self)
        for part in (self.main, self.marked, self.note, *self.asides):
            self._line.put(part)
        self._line.put(self.why, far=True)
        for button in self.buttons:
            button.clicked.connect(lambda _=False, at=button: self.chosen.emit(self._acts[at]))
            # Tab reaches it. If a click gave it the keyboard as well, that would be taken from
            # the window of Cortex that somebody is in.
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def tell(self, line: Line, *, facts: bool, about: str = "") -> None:
        """Offer what can be pressed now. ``facts``: those behind "Why this?" are there. ``about``
        is what the main button does, for those who do not see it beside it."""

        offers = self._offers(line)
        ready = [button for button in offers if not (line.waits and button in (self.main, self.marked))]
        self._waits = None if self._stays(offers) else self._keyboard()
        if self._waits is not None:
            # Left alone, Qt would take it to the next one, from a button that goes.
            self.window().setFocus()
        self._keep_places(line)
        self._acts = {button: choice.act for button, choice in offers.items()}
        for button in (self.main, self.marked):
            button.set_about(about)
        for button in self.buttons:
            button.setText(offers[button].label if button in offers else "")
            button.set_busy(button in offers and button not in ready)
        # The others see them.
        self.why.setAccessibleName(f"{self.why.words}, expanded" if facts else "")
        self.note.setText(line.note)
        present(self, bool(offers or line.note))
        # Qt would put them in their places one turn later. macOS draws the card before that, at
        # the very moment it gets another height, and they would lie in a heap.
        self._line.activate()
        main = next((button for button in (self.main, self.marked) if button in ready), None)
        if main is not None and self._waits is not None:
            by_key, self._waits = self._waits, None
            give_keyboard(main, by_key=by_key)

    def _offers(self, line: Line) -> dict[Button, Choice]:
        """Which button says what."""

        offers: dict[Button, Choice] = {}
        if line.main is not None:
            offers[self.marked if line.main.marked else self.main] = line.main
        plain = iter(self.asides)
        for choice in line.asides:
            offers[self.why if choice.act == "why" else next(plain)] = choice
        return offers

    def _keep_places(self, line: Line) -> None:
        """When the time is over, somebody's pointer is here, and nothing may move under it. The
        note takes the room of the button that goes, too."""

        if line.over and not self._over:
            there = [part.geometry() for part in (self.main, self.marked, self.note) if not part.isHidden()]
            self.note.setMinimumWidth(max((box.right() + 1 for box in there), default=0))
        elif not line.over:
            self.note.setMinimumWidth(0)
        self._over = line.over

    # -- the keyboard ------------------------------------------------------

    @property
    def has_keyboard(self) -> bool:
        """Somebody is at one of the buttons with it, or waits here for one."""

        return self._keyboard() is not None

    def expect_keyboard(self) -> None:
        """Somebody asks for the card, and there may be nothing to press yet."""

        if self.window().focusWidget() not in self.buttons:
            self._waits = True

    def dismiss_keyboard(self) -> None:
        """The card goes. Whoever asks for the next one begins at its first button."""

        self._waits = None
        self.window().setFocus()

    def _keyboard(self) -> bool | None:
        """``None`` if it is not here, else whether it came by a key."""

        at = self.window().focusWidget()
        return is_by_key(at) if at in self.buttons else self._waits

    def _stays(self, offers: dict[Button, Choice]) -> bool:
        """The button that has the keyboard goes on doing the same, or waits for what it did."""

        at = self.window().focusWidget()
        return isinstance(at, Button) and at in offers and self._acts.get(at) == offers[at].act


class _Line(Bar):
    """Never lower than a button. Else the card would twitch when a press takes the buttons
    away and leaves only a note, for the moment until there is an answer."""

    def _height(self, width: int) -> int:
        return max(BUTTON_HEIGHT, super()._height(width))

    @called_by_qt
    def setGeometry(self, box: QRect) -> None:  # noqa: N802
        spare = max(0, BUTTON_HEIGHT - super()._height(box.width()))
        super().setGeometry(box.adjusted(0, spare // 2, 0, 0))
