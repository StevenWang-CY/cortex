"""A key for Claude. It goes to the Keychain, is gone from the window, and can be taken away."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLineEdit, QWidget

from cortex.apps.desktop_shell.theme.metrics import TIGHT
from cortex.apps.desktop_shell.ui.arrange import Beside, Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.views.claude.keychain import Drawer, Kept
from cortex.apps.desktop_shell.views.claude.model import (
    FIRST,
    LACKS,
    LOCKED,
    NOT_GOOD,
    REGIONS,
    Provider,
    about_the_key,
    needs,
    not_a_key,
    region,
)
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, hand_on, is_by_key
from cortex.apps.desktop_shell.views.settings.leaf import Setting, Told, one_of
from cortex.apps.desktop_shell.views.settings.store import Store

_NOT_KEPT: Final[Mapping[Kept, str]] = {
    "refused": "The Keychain did not take it. Try again, and allow it if macOS asks.",
    "locked": (
        "The Keychain did not take it. Open Keychain Access, unlock “login” there, and try again."
    ),
    "none": (
        "This account of the Mac has no Keychain, so there is nowhere to keep it. Keychain Access can"
        " make one."
    ),
}
_STAYED: Final = "The Keychain did not let go of it. Open Keychain Access and delete it there."


class KeyField(QWidget):
    """A line for the key, and a button to keep it. ``kept`` once it is in the Keychain, with the
    name of the provider it opens.

    Only Return or the button keeps it. Whoever goes elsewhere in the middle of it has not
    agreed to anything. ``changed`` when there is something else to press than before.
    """

    kept = Signal(str)
    changed = Signal()

    def __init__(self, keys: Drawer, errands: Errands, whose: Callable[[str], Provider]) -> None:
        """``whose`` says of whom a key has to be that was pasted here."""

        super().__init__()
        self._keys = keys
        self._errands = errands
        self._whose = whose
        self.line = Field("Key", hint="Paste it here", secret=True)
        self.button = Button("Keep it")
        self.button.set_about("Key")
        words = Column(top=self.button.baseline - self.line.line.baseline)
        words.put(self.line)
        Beside(self, words, self.button, line=self.button.baseline)
        self.button.clicked.connect(self.keep)
        self.line.line.returnPressed.connect(self.keep)
        self.line.line.textChanged.connect(self._change)
        self._change("")

    @property
    def is_empty(self) -> bool:
        return not self.line.text.strip()

    @property
    def busy(self) -> bool:
        """The Keychain has it, and has not answered yet."""

        return self.button.busy

    def _change(self, _: str) -> None:
        self.button.setEnabled(not self.is_empty)
        self.changed.emit()

    def keep(self) -> None:
        key = self.line.text.strip()
        if self.busy or not key:
            return
        provider = self._whose(key)
        if why := not_a_key(provider, key):
            self.line.refuse(why)
            return
        self._wait(True)
        self._errands.run(
            self, partial(self._keys.keep, provider, key), partial(self._answered, provider),
            lambda _: self._answered(provider, "refused"),
        )

    def _wait(self, waiting: bool) -> None:
        self.button.set_busy(waiting, "Keeping it…")
        # Switched off, the line would lose the keyboard.
        self.line.line.setReadOnly(waiting)
        self.changed.emit()

    def _answered(self, provider: Provider, became: Kept) -> None:
        self._wait(False)
        if became == "kept":
            # First: whoever takes the keyboard on from here has to find it where it is.
            self.kept.emit(provider.id)
            self.line.commit()
            self.line.show_text("")
        else:
            self.line.refuse(_NOT_KEPT[became])


class KeyRow(QWidget):
    """Whether there is a key, and what can be done about it: paste one in, or take it away.

    ``kept`` and ``removed`` say what has happened in the Keychain, and to whose key.
    ``again_wanted``: somebody has unlocked it, or wants macOS to ask them for the password.
    """

    kept = Signal(str)
    removed = Signal(str)
    again_wanted = Signal()

    def __init__(self, keys: Drawer, errands: Errands) -> None:
        super().__init__()
        self._keys = keys
        self._errands = errands
        self._provider = FIRST
        self._line = ""
        self.remove = Ask(
            "Remove it", "Remove the key from the Keychain", [("Remove the key", True)], "Keep it",
            kind="stop",
        )
        self.row = Told("Key", about_the_key(FIRST, None, ""), self.remove)
        self.row.acted.connect(self.again_wanted)
        # Under the row, and as wide as it is, also where there is something to remove beside it.
        self.field = KeyField(keys, errands, lambda _: self._provider)
        self.field.setContentsMargins(0, 0, 0, TIGHT)
        below = Column(self)
        below.put(self.row)
        below.put(self.field)
        self.field.kept.connect(self.kept)
        self.remove.opened.connect(lambda _: self._say())
        self.remove.answered.connect(lambda _: self._take_away())

    def show_key(
        self, provider: Provider, there: bool | None, state: str, answer: str = ""
    ) -> None:
        """``there``: one is in the Keychain, or nobody has looked yet. The others: of ``Facts``."""

        self._provider = provider
        self._line = about_the_key(provider, there, state, answer)
        self.row.title.setText(needs(provider).capitalize())
        self._say()
        at = self.window().focusWidget()
        typing = at is not None and self.field.isAncestorOf(at)
        removable = provider.takes_a_key and there is True
        # The next one takes the place of one that nobody takes.
        wanted = provider.takes_a_key and (there is False or answer in NOT_GOOD)
        if not removable:
            hand_on(self.remove, self.row.title)
        present(self.remove, removable)
        if removable and typing and not wanted:
            # Whoever has typed in the line sees no ring there, and needs one from here on.
            give_keyboard(self.remove, by_key=isinstance(at, QLineEdit) or is_by_key(at))
            deafen(self.remove)
        present(self.field, wanted)
        locked = state == LOCKED or (removable and state in LACKS)
        self.row.button.setText("Try again" if provider.takes_a_key and locked else "")

    def _say(self) -> None:
        with_it = (
            f"Claude is switched off with it. {self._provider.name} does not show you the same key a"
            " second time."
        )
        self.row.set_help(with_it if self.remove.is_open else self._line)

    def _take_away(self) -> None:
        provider = self._provider
        self.row.tell("")
        self.remove.button.set_busy(True, "Removing it…")
        self._errands.run(
            self, partial(self._keys.forget, provider), partial(self._gone, provider),
            lambda _: self._gone(provider, False),
        )

    def _gone(self, provider: Provider, gone: bool) -> None:
        self.remove.button.set_busy(False)
        if gone:
            self.removed.emit(provider.id)
        else:
            self.row.tell(_STAYED)


def region_of(store: Store) -> Setting:
    """Which of Amazon's places a key opens. Nobody can see that in the key."""

    return one_of(
        store, "bedrock_region", "Region",
        "Where you have made the key. In the United States a request is worked on there, and from"
        " anywhere else wherever Amazon has room.",
        question="Where Amazon is asked", answers=REGIONS, says=region,
    )


__all__ = ["KeyField", "KeyRow", "region_of"]
