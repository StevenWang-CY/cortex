"""The stop that is about Claude: whether it may write, and a key for it."""

from __future__ import annotations

from functools import partial
from typing import Final

from PySide6.QtCore import Signal

from cortex.apps.desktop_shell.theme.metrics import BLOCK, SNUG
from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views.claude.key import KeyField, region_of
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.claude.model import (
    NOT_GOOD,
    PROVIDERS,
    TERMS,
    Provider,
    about_the_key,
    provider_of,
    whose,
)
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.keyboard import give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.settings.leaf import Paragraph
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup.stops import WAITS, SetupStop
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import ClaudeView
from cortex.services.presentation.claude import ASKED_WHEN_WANTED

_OPTIONAL: Final = "Claude is optional."
_ABOUT: Final = (
    "Cortex writes each suggestion on this Mac. With a key of yours it can ask Claude about an error or a"
    " hard problem, and you read each request before it goes."
)


class ClaudeStop(SetupStop):
    """Taking a key in and switching Claude on are one press here, and the button says so.

    Whoever the key is for is asked whether it works, and that takes a moment. If it does not,
    Claude is off again and the line is there for another one. If nobody says anything, somebody
    goes on: it shows with the first request. A key for Amazon opens one region, and nobody can
    ask which, so whoever has given one has that question before them.
    """

    waits = WAITS

    key_changed = Signal()

    def __init__(self, store: Store, keys: Drawer, errands: Errands) -> None:
        super().__init__(_OPTIONAL, _ABOUT)
        self._store = store
        self._keys = keys
        self._errands = errands
        self._there: Provider | None = None
        """Whose key is in the Keychain from before. It outlives the Cortex that has kept it."""
        self._refused: ClaudeView | None = None
        """Why nobody takes the key that was given here."""
        self._asked = Waiting(self)
        self._asked.lost.connect(self._go_on)
        self.key = KeyField(keys, errands, whose)
        self.key.button.hide()
        self.key.kept.connect(partial(self._switch_on, new=True))
        self.key.changed.connect(self.changed)
        self.how = Row("A key", "")
        self.others = Paragraph(
            "Claude at Google needs no key. You can choose that later, in Settings."
        )
        self.region = region_of(store)
        self.add(self.how, BLOCK)
        self.add(self.key, 0)
        self.add(self.others, SNUG)
        self.add(self.region, BLOCK)
        self.back.connect(self._look)
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    # -- what is there -------------------------------------------------------

    def _look(self) -> None:
        if not self._store.now.claude:
            chosen = provider_of(self._store.now.claude_through)
            self._errands.run(
                self, partial(self._whose_is_there, chosen), self._found, lambda _: self._found(None)
            )

    def _whose_is_there(self, chosen: Provider) -> Provider | None:
        """If there are several, that of whom somebody has chosen before."""

        takes = [provider for provider in PROVIDERS.values() if provider.takes_a_key]
        takes.sort(key=lambda provider: provider is not chosen)
        return next((provider for provider in takes if self._keys.there(provider)), None)

    def _found(self, there: Provider | None) -> None:
        self._there = there
        self._follow()

    @property
    def _is_settled(self) -> bool:
        """Claude is on, and nothing is still to be said about its key."""

        return self._store.now.claude and not self._asked.on

    @property
    def _usable(self) -> Provider | None:
        """Whose key is there, if nobody has turned it away."""

        return None if self._refused else self._there

    def _follow(self) -> None:
        settled, there = self._is_settled, self._usable
        provider = provider_of(self._store.now.claude_through)
        line, meaning = ASKED_WHEN_WANTED if settled else (_OPTIONAL, _ABOUT)
        if self._refused and not settled:
            line, meaning = self._refused.title, self._refused.text
        self.first_line.tell(line)
        self.about.setText(meaning)
        self.how.title.setText(f"A key from {there.name}" if there else "A key")
        self.how.set_help(self._about_the_key(there, provider))
        present(self.how, not settled)
        for part in (self.key, self.others):
            present(part, not settled and there is None)
        present(self.region, settled and provider.id == "bedrock")
        self.changed.emit()

    def _about_the_key(self, there: Provider | None, provider: Provider) -> str:
        if self._refused:
            return about_the_key(provider, True, came=self._refused.came)
        if there is not None:
            return about_the_key(there, True)
        return (
            "From the Claude Console, made for one workspace, or for Amazon Bedrock. It stays in the"
            " Keychain of this Mac. One from Anthropic is checked there once."
        )

    # -- the two buttons -----------------------------------------------------

    @property
    def main(self) -> str:
        return "Go on" if self._is_settled else "Let Claude write"

    @property
    def ready(self) -> bool:
        there_is_one = self._usable is not None or not self.key.is_empty
        return self._is_settled or self._asked.on or there_is_one

    @property
    def waiting(self) -> str:
        if self.key.busy:
            return "Keeping the key…"
        name = provider_of(self._store.now.claude_through).name
        return f"Asking {name}…" if self._asked.on else ""

    @property
    def aside(self) -> str:
        return "" if self._is_settled else "Go on without it"

    def answer(self) -> None:
        if self._is_settled:
            self.left.emit()
        elif self._usable is not None:
            self._switch_on(self._usable.id)
        else:
            self.key.keep()

    # -- a key ---------------------------------------------------------------

    def _switch_on(self, through: str, *, new: bool = False) -> None:
        """With a ``new`` key whoever it is for is asked whether it works, if there is a Cortex to
        ask them."""

        provider, self._refused = provider_of(through), None
        waits = new and provider.tells_whether_a_key_works and self._store.running is True
        if waits:
            self._asked.begin()
        self._store.change("claude_through", through)
        self._store.change("claude_terms", TERMS)
        self._store.change("claude", True)
        if new:
            self.key_changed.emit()
        if not waits and provider.id != "bedrock":
            self.left.emit()

    def apply(self, view: ClaudeView) -> None:
        """How it stands with Claude. As long as nobody has said anything to the key, that is no
        answer."""

        if not view.came or not self._asked.on or view.through != self._store.now.claude_through:
            return
        self._asked.end()
        if view.came not in NOT_GOOD:
            self._go_on()
            return
        self._refused = view
        self._give_the_line()
        self._store.change("claude", False)
        if self.isVisible():
            say(self.first_line, f"{self.first_line.text()} {self.about.text()}")

    def _give_the_line(self) -> None:
        """To whoever is here with the keyboard, before the button goes that they have pressed."""

        at = self.window().focusWidget()
        if self.isVisible() and at is not None and at is not self.key.line.line:
            give_keyboard(self.key.line.line, by_key=is_by_key(at))

    def _go_on(self) -> None:
        self._follow()
        self.left.emit()


__all__ = ["ClaudeStop"]
