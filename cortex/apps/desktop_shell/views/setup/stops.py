"""The five stops: what each says, what it asks, and what an answer does."""

from __future__ import annotations

from functools import partial
from typing import Final

from PySide6.QtCore import Signal

from cortex.apps.desktop_shell.theme.metrics import BLOCK, SNUG
from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.timetable import Timetable
from cortex.apps.desktop_shell.views.claude.key import KeyField
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.claude.model import (
    OFF,
    PROVIDERS,
    TERMS,
    Facts,
    Provider,
    about_the_key,
    provider_of,
    whose,
)
from cortex.apps.desktop_shell.views.claude.model import first_line as first_line_of_claude
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.model import ABOUT, about, first_line
from cortex.apps.desktop_shell.views.programs.rows import ProgramRows
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Paragraph, on_off
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup.example import example_day

ESTIMATE: Final = "keyboard_and_mouse"
"""The setting that switches the estimate on and off: it knows no more than these two tell."""
_CONNECT: Final = "Connect what you work in."


class SetupStop(Leaf):
    """One of them. ``main`` and ``aside`` are the words on the two buttons under it.

    ``answer`` is what the main button does. ``left`` says that this one is done with, and
    ``changed`` that the buttons may have other words now.
    """

    left = Signal()
    changed = Signal()

    meanwhile = "What you choose here waits."
    """What it means for this stop that Cortex is not running."""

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
        """The way past it. Without words there is none, because the main button is one."""

        return ""

    def answer(self) -> None:
        self.left.emit()


class WhatItDoes(SetupStop):
    def __init__(self, first: FirstLook) -> None:
        super().__init__(
            "Cortex keeps your place.",
            "It draws your day as one line, across every Mac you work on. When you go round in"
            " circles it says so once, offers a step, and takes it back if you like.",
        )
        day = Timetable(example_day(), "window", margin=SNUG)
        day.draw_itself(first, "an example")
        self.add(day, BLOCK)
        self.add(Paragraph(
            "An example. One line for each Mac, one stroke for you: heavier where you stayed with"
            " one thing, underlined where it was hard going. A ring is a moment when Cortex spoke."
        ), SNUG)

    @property
    def main(self) -> str:
        return "Begin"


class FocusAndStrain(SetupStop):
    """Nothing on the Mac has to be allowed for it, so there is one switch, and it is on."""

    def __init__(self, store: Store) -> None:
        super().__init__(
            "Cortex can tell how long you stay with one thing.",
            "From which program and page is in front, and whether anything goes on at the keyboard."
            " Never which keys, and never what you write.",
        )
        self.add(Paragraph(
            "It draws the line of your day heavier there, and it speaks when you save, when a run"
            " ends or when your hands rest, not in the middle of a line."
        ), SNUG)
        self.add(on_off(store, ESTIMATE, "Estimate focus and strain", "It stays on this Mac."), BLOCK)


class ClaudeStop(SetupStop):
    """Taking a key in and switching Claude on are one press here, and the button says so."""

    key_changed = Signal()

    def __init__(self, store: Store, keys: Drawer, errands: Errands) -> None:
        super().__init__("Claude is optional.", OFF)
        self._store = store
        self._keys = keys
        self._errands = errands
        self._there: Provider | None = None
        """Whose key is in the Keychain from before. It outlives the Cortex that has kept it."""
        self.key = KeyField(keys, errands, whose)
        self.key.button.hide()
        self.key.kept.connect(partial(self._switch_on, new=True))
        self.key.changed.connect(self.changed)
        self.how = Row("A key", "")
        self.others = Paragraph(
            "If you use Claude through Google, go on without it. It needs no key, and you can choose"
            " it in Settings, under Claude."
        )
        self.add(self.how, BLOCK)
        self.add(self.key, 0)
        self.add(self.others, SNUG)
        self.back.connect(self._look)
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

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

    def _follow(self) -> None:
        on = self._store.now.claude
        line, meaning = first_line_of_claude(Facts(on=True)) if on else ("Claude is optional.", OFF)
        self.first_line.tell(line)
        self.about.setText(meaning)
        self.how.title.setText(f"A key from {self._there.name}" if self._there else "A key")
        self.how.set_help(
            about_the_key(self._there, True, "") if self._there else (
                "From the Claude Console, for a single workspace, or for Amazon Bedrock. It stays in"
                " the Keychain of this Mac."
                " If it is from Anthropic, Cortex asks there once whether it works. Nothing but the"
                " key goes along."
            )
        )
        present(self.how, not on)
        for part in (self.key, self.others):
            present(part, not on and self._there is None)
        self.changed.emit()

    @property
    def main(self) -> str:
        return "Go on" if self._store.now.claude else "Let Claude write"

    @property
    def ready(self) -> bool:
        return self._store.now.claude or self._there is not None or not self.key.is_empty

    @property
    def waiting(self) -> str:
        return "Keeping the key…" if self.key.busy else ""

    @property
    def aside(self) -> str:
        return "" if self._store.now.claude else "Go on without it"

    def answer(self) -> None:
        if self._store.now.claude:
            self.left.emit()
        elif self._there is not None:
            self._switch_on(self._there.id)
        else:
            self.key.keep()

    def _switch_on(self, through: str, *, new: bool = False) -> None:
        """With a ``new`` key whoever it is for is asked whether it works."""

        self._store.change("claude_through", through)
        self._store.change("claude_terms", TERMS)
        self._store.change("claude", True)
        if new:
            self.key_changed.emit()
        self.left.emit()


class ProgramsStop(SetupStop):
    """The main button connects the first one. After that the others are there, and need not be."""

    meanwhile = "Nothing can connect until it runs."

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
            asks = standings and not heard
            self.first_line.tell(_CONNECT if asks else first_line(standings, others))
            self.about.setText(about(standings, others))
        self.changed.emit()

    @property
    def _first(self) -> str:
        """The one to begin with, by its id, as long as nothing was begun and anything can be."""

        standings = self._programs.standings
        untouched = all(
            standing.phase in ("looking", "apart") and standing.can_connect and not standing.trouble
            for standing in standings
        )
        return standings[0].program.id if standings and untouched else ""

    @property
    def main(self) -> str:
        first = self._first
        return f"Connect {self._programs.standings[0].program.name}" if first else "Go on"

    @property
    def aside(self) -> str:
        return "Go on without it" if self._first else ""

    def answer(self) -> None:
        first = self._first
        if first:
            self._programs.connect_to(first)
        else:
            self.left.emit()


class AnotherMac(SetupStop):
    """Linking takes more than a question, so it is done on its own page in Settings."""

    link_wanted = Signal()

    def __init__(self) -> None:
        super().__init__(
            "Do you work on another Mac?",
            "Link the two, and your day is one line across both. A pause holds on both, and what you"
            " left on the one is offered on the other. It takes a small relay that you run yourself"
            " and that can read nothing.",
        )

    @property
    def main(self) -> str:
        return "Link another Mac"

    @property
    def aside(self) -> str:
        return "Only this one"

    def answer(self) -> None:
        self.link_wanted.emit()


__all__ = ["AnotherMac", "ClaudeStop", "FocusAndStrain", "ProgramsStop", "SetupStop", "WhatItDoes"]
