"""Privacy: whether anything leaves this Mac, and what is kept on it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from functools import partial
from pathlib import Path
from typing import ClassVar, Final

from PySide6.QtCore import QStandardPaths, Signal
from PySide6.QtWidgets import QFileDialog, QWidget

from cortex.apps.desktop_shell.theme.metrics import SNUG
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Section, Told
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store
from cortex.apps.desktop_shell.views.waiting import Waiting

_PATIENCE_MS: Final = 60_000
"""A copy of a year takes a while. After this long there will be no answer."""
_SEALED: Final = "What passes between them is sealed. The relay can’t read it."
_NOT_RUNNING: Final = "Cortex isn’t running on this Mac, so nothing has happened."
_KEPT: Final = "Your days, your goals and every suggestion."
_EVERYTHING: Final = (
    "Your days and what Cortex has estimated of them, your goals, every suggestion and what went to"
    " Claude, here and in the browser and the editor. What you have set stays, and so does a copy you"
    " have put somewhere else. This can’t be taken back."
)
_LINKED: Final = (
    f"{_EVERYTHING} A Mac on which you erase it alone is no longer linked: the others keep what they"
    " had from it."
)
"""They would bring it all back to one that is."""

Where = Callable[[QWidget, str], str]


def ask_where(over: QWidget, name: str) -> str:
    """The Mac's own question for a file. No answer if somebody thought better of it."""

    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    path, _ = QFileDialog.getSaveFileName(over, "Save a copy", f"{documents}/{name}", "JSON (*.json)")
    return path


def first_line(*, claude: bool, linked: bool | None, ahead: bool = False) -> tuple[str, str]:
    """Whether anything leaves this Mac, and how. ``linked`` is ``None`` until somebody knows, and
    ``ahead`` says that Claude is asked without showing each request first."""

    if ahead:
        return "Cortex asks Claude without showing you.", (
            "Only about an error or a hard problem. Claude’s page shows what went, and ends it."
        )
    if claude:
        return "Nothing of yours goes to Claude unread.", (
            "You read each request word for word, and send it yourself."
        )
    if linked:
        return "Only your own Macs hear of it.", ""
    if linked is None:
        return MOMENT, ""
    return "Nothing leaves this Mac.", ""


class PrivacyPage(Leaf):
    """What only Cortex can do leaves as a signal, and comes back through ``apply_...``."""

    copy_wanted = Signal(str)
    """Everything, in this file. The person has chosen it, and macOS lets nobody write beside it."""
    erase_wanted = Signal(bool)
    """Everything, on this Mac or on all of them."""
    new_key_wanted = Signal()

    def __init__(self, store: Store, *, where: Where = ask_where) -> None:
        super().__init__()
        self._store = store
        self._linked: bool | None = None
        self._claude = self._leads_to("Claude", "", "Claude’s page", "claude")
        self._macs = self._leads_to("Your other Macs", _SEALED, "Your Macs", "macs")
        self.kept_here = KeptHere(store, where)
        self.kept_here.copy_wanted.connect(self.copy_wanted)
        self.kept_here.erase_wanted.connect(self.erase_wanted)
        self.kept_here.new_key_wanted.connect(self.new_key_wanted)
        self.add(self._claude)
        self.add(self._macs, 0)
        self.add(self.kept_here)
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def _leads_to(self, whom: str, how: str, label: str, place: str) -> Row:
        """Somebody who may hear of something, and the page where that is decided."""

        button = Button(label)
        button.clicked.connect(lambda: self.place_wanted.emit(place))
        return Row(whom, how, button)

    def apply_linked(self, linked: bool) -> None:
        """Whether there are other Macs, on which things can be erased as well."""

        self._linked = linked
        self.kept_here.show_linked(linked)
        self._follow()

    def apply_copy(self, file: str, trouble: str = "") -> None:
        """The copy is in ``file``, or it is not. ``trouble`` is a sentence for the person."""

        self.kept_here.show_copy(file, trouble)

    def apply_erased(self, stays: Sequence[str] = (), trouble: str = "") -> None:
        """It is gone, except for what ``stays``, in sentences. Or it is not, and why."""

        self.kept_here.show_erased(stays, trouble)

    def apply_new_key(self, trouble: str = "") -> None:
        """Browser and editor have a new key, or still the old one, and why."""

        self.kept_here.show_new_key(trouble)

    def _follow(self) -> None:
        now, linked = self._store.now, self._linked
        if linked is None and self._store.running is False:
            # Without Cortex there is nobody who could send anything.
            linked = False
        ahead = now.claude_ahead is not None
        line, about = first_line(claude=now.claude, linked=linked, ahead=ahead)
        self.first_line.tell(line)
        self.about.setText(about)
        self._claude.set_help("Switched on." if now.claude else "Switched off.")
        self.have(self._macs, bool(linked))


class _Asked(Told):
    """Something that only Cortex can do. Its buttons wait for the answer, but not for ever."""

    def __init__(
        self, store: Store, title: str, help: str, control: QWidget | None = None, *,
        buttons: Sequence[Button], waiting: str, silence: str,
    ) -> None:
        """``silence`` is what there is to say if no answer comes."""

        super().__init__(title, help, control)
        self._store = store
        self._buttons = buttons
        self._waiting = waiting
        self.meanwhile: Sequence[Button] = ()
        """What must not begin before this has ended."""
        self._answer = Waiting(self, lost_ms=_PATIENCE_MS)
        self._answer.lost.connect(lambda: self.hear(silence))

    @property
    def can_ask(self) -> bool:
        """Says so if nobody would hear it."""

        running = self._store.running is not False
        self.tell("" if running else _NOT_RUNNING)
        return running

    def ask(self, wanted: Callable[[], object]) -> None:
        if self.can_ask:
            self._wait(True)
            self._answer.begin()
            wanted()

    def hear(self, what: str) -> None:
        """How it went."""

        self._answer.end()
        self._wait(False)
        self.tell(what)

    def _wait(self, waiting: bool) -> None:
        for button in self._buttons:
            button.set_busy(waiting, self._waiting)
        for button in self.meanwhile:
            button.set_busy(waiting)


class _Erase(Ask):
    """The first answer stands where this button stood, and nobody can take it back."""

    JUST_NOW: ClassVar[float] = 1.0

    def __init__(self, answers: Sequence[tuple[str, object]], help: str) -> None:
        super().__init__(
            "Erase everything", "Erase everything Cortex has kept", answers, kind="stop"
        )
        # Help is read out after the name. A description macOS may read in its place.
        self.button.setWhatsThis(help)


class KeptHere(Section):
    """What Cortex keeps on this Mac: to take along, or to be rid of."""

    copy_wanted = Signal(str)
    erase_wanted = Signal(bool)
    new_key_wanted = Signal()

    def __init__(self, store: Store, where: Where) -> None:
        super().__init__("What is kept here")
        self._where = where
        self.save = Button("Save a copy")
        self.save.clicked.connect(self._save)
        self.copy = _Asked(
            store, "A copy for yourself", "Everything Cortex has kept on this Mac, in one file.",
            self.save, buttons=[self.save], waiting="Saving it…",
            silence="Cortex didn’t answer, so there may be no copy. Try again in a moment.",
        )
        self.erase_here = _Erase([("Erase it all", False)], _EVERYTHING)
        self.erase_all = _Erase(
            [("Erase it on this Mac", False), ("Erase it on all my Macs", True)], _LINKED
        )
        questions, erase = Group("Everything Cortex has kept"), [self.erase_here.button, self.erase_all.button]
        both = Column(questions)
        self.erase = _Asked(
            store, "Everything Cortex has kept", _KEPT, questions, buttons=erase,
            waiting="Erasing it…", silence="Cortex can’t tell if it is gone. Try again in a moment.",
        )
        for ask, meaning in ((self.erase_here, _EVERYTHING), (self.erase_all, _LINKED)):
            both.put(ask)
            ask.answered.connect(self._erase)
            ask.opened.connect(partial(self._say_what_it_means, meaning))
        # Whoever erases in the middle of it would get a copy of nothing.
        self.copy.meanwhile, self.erase.meanwhile = erase, [self.save]
        self.renew = Button("Make a new one")
        self.key = _Asked(
            store, "The key of browser and editor",
            "They use it to talk to Cortex. Make a new one if somebody else may have seen it.",
            self.renew, buttons=[self.renew], waiting="Making it…",
            silence="Cortex can’t tell if there is a new one. Try again in a moment.",
        )
        self.renew.clicked.connect(lambda: self.key.ask(self.new_key_wanted.emit))
        self.add(self.copy, self.erase, self.key, gap=SNUG)
        self.show_linked(False)

    def show_linked(self, linked: bool) -> None:
        present(self.erase_all, linked)
        present(self.erase_here, not linked)

    def _save(self) -> None:
        if not self.copy.can_ask:
            return
        for ask in (self.erase_here, self.erase_all):
            ask.close_question()
        file = self._where(self, f"Cortex {date.today().isoformat()}.json")
        if file:
            self.copy.ask(lambda: self.copy_wanted.emit(file))

    def _say_what_it_means(self, meaning: str, asking: bool) -> None:
        """In full to whoever is about to do it."""

        self.erase.set_help(meaning if asking else _KEPT)

    def _erase(self, everywhere: object) -> None:
        self.erase.ask(lambda: self.erase_wanted.emit(bool(everywhere)))

    def show_copy(self, file: str, trouble: str) -> None:
        self.copy.hear(f"Nothing was saved. {trouble}" if trouble else f"Saved as {Path(file).name}.")

    def show_erased(self, stays: Sequence[str], trouble: str) -> None:
        self.erase.hear(trouble or " ".join(["It is gone.", *stays]))

    def show_new_key(self, trouble: str) -> None:
        self.key.hear(trouble or "Done. They come back by themselves in a few seconds.")


__all__ = ["KeptHere", "PrivacyPage", "Where", "ask_where", "first_line"]
