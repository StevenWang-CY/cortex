"""Privacy: whether anything leaves this Mac, and what is kept on it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import ClassVar, Final

from PySide6.QtCore import QStandardPaths, Signal
from PySide6.QtWidgets import QFileDialog, QWidget

from cortex.apps.desktop_shell.theme.metrics import SNUG
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Section, Told
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store
from cortex.apps.desktop_shell.views.waiting import Waiting

_PATIENCE_MS: Final = 60_000
"""A copy of a year takes a while. After this long there will be no answer."""
_NOT_RUNNING: Final = "Cortex isn’t running on this Mac, so nothing has happened."
_EVERYTHING: Final = (
    "Your days and what Cortex has estimated of them, your goals and every suggestion, here and in"
    " the browser and the editor. What you have set stays, and so does a copy you have put somewhere"
    " else. This can’t be taken back."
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


def first_line(*, claude: bool, linked: bool | None) -> tuple[str, str]:
    """Whether anything leaves this Mac, and how. ``linked`` is ``None`` until somebody knows."""

    macs = (
        "What passes between your Macs is locked on the one and opened on the other. The relay in"
        " the middle can’t read it."
    )
    if claude:
        about = "You choose what may go, read each request word for word, and send it yourself."
        return "Nothing of yours goes to Claude unread.", f"{about} {macs}" if linked else about
    if linked:
        return "Only your own Macs hear of it.", macs
    if linked is None:
        return MOMENT, ""
    return "Nothing leaves this Mac.", (
        "What Cortex sees stays here. You can take a copy of it with you, and you can erase it."
    )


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
        there = Button("Claude’s page")
        there.clicked.connect(lambda: self.place_wanted.emit("claude"))
        self._claude = Row("Claude", "", there)
        self.kept_here = KeptHere(store, where)
        self.kept_here.copy_wanted.connect(self.copy_wanted)
        self.kept_here.erase_wanted.connect(self.erase_wanted)
        self.kept_here.new_key_wanted.connect(self.new_key_wanted)
        self.add(self._claude)
        self.add(self.kept_here)
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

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
        claude, linked = self._store.now.claude, self._linked
        if linked is None and self._store.running is False:
            # Without Cortex there is nobody who could send anything.
            linked = False
        line, about = first_line(claude=claude, linked=linked)
        self.first_line.tell(line)
        self.about.setText(about)
        self._claude.set_help(
            "Switched on. What may go there is chosen on its page."
            if claude else "Switched off. Nothing can go there."
        )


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
            "Erase everything", "Erase everything Cortex has kept", answers, "Keep it", kind="stop"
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
            store, "A copy for yourself",
            "One file with everything Cortex has kept on this Mac, where you want it.",
            self.save, buttons=[self.save], waiting="Saving it…",
            silence="Cortex didn’t answer, so there may be no copy. Try again in a moment.",
        )
        self.erase_here = _Erase([("Erase it all", False)], _EVERYTHING)
        self.erase_all = _Erase(
            [("Erase it on this Mac", False), ("Erase it on all my Macs", True)], _LINKED
        )
        for ask in (self.erase_here, self.erase_all):
            ask.answered.connect(self._erase)
        erase = [self.erase_here.button, self.erase_all.button]
        self.erase = _Asked(
            store, "Everything Cortex has kept", _EVERYTHING, buttons=erase, waiting="Erasing it…",
            silence="Cortex can’t tell if it is gone. Try again in a moment.",
        )
        # Whoever erases in the middle of it would get a copy of nothing.
        self.copy.meanwhile, self.erase.meanwhile = erase, [self.save]
        self.renew = Button("Make a new one")
        self.key = _Asked(
            store, "The key of browser and editor",
            "With it they prove that they may talk to Cortex. If somebody else may have seen it,"
            " make a new one.",
            self.renew, buttons=[self.renew], waiting="Making it…",
            silence="Cortex can’t tell if there is a new one. Try again in a moment.",
        )
        self.renew.clicked.connect(lambda: self.key.ask(self.new_key_wanted.emit))
        questions = QWidget()
        column = Column(questions, bottom=SNUG)
        column.put(self.erase_here)
        column.put(self.erase_all)
        self.add(self.copy, self.erase, questions, self.key, gap=SNUG)
        self.show_linked(False)

    def show_linked(self, linked: bool) -> None:
        self.erase.set_help(_LINKED if linked else _EVERYTHING)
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

    def _erase(self, everywhere: object) -> None:
        self.erase.ask(lambda: self.erase_wanted.emit(bool(everywhere)))

    def show_copy(self, file: str, trouble: str) -> None:
        self.copy.hear(f"Nothing was saved. {trouble}" if trouble else f"Saved as {Path(file).name}.")

    def show_erased(self, stays: Sequence[str], trouble: str) -> None:
        self.erase.hear(trouble or " ".join(["It is gone.", *stays]))

    def show_new_key(self, trouble: str) -> None:
        self.key.hear(trouble or "Done. They come back by themselves in a few seconds.")


__all__ = ["KeptHere", "PrivacyPage", "Where", "ask_where", "first_line"]
