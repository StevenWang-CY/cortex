"""One request to Claude as a window knows it: what somebody has before them, and what they wait for.

Cortex makes the requests, names them, and says how each stands. This keeps the two sides together:
nothing can be sent that is not on the screen, and nothing that says something else than what was
chosen.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, Final, Literal, Protocol

from cortex.apps.desktop_shell.views.claude.what_goes import Choice
from cortex.libs.schemas.views import RequestView

NO_ANSWER: Final = "Cortex didn’t answer. Try again in a moment."
_STAYED: Final = "It did not go."
_WHO_KNOWS: Final = "Cortex can’t tell if it went."
_NOTHING: Final = "There is nothing to read."


class Cortex(Protocol):
    """Everything here answers later, with a document, if at all."""

    def prepare(self, letter: dict[str, Any]) -> None:
        """Make a request of this, in the place of the one before."""

    def send(self, name: str) -> None:
        """Let the one of this name go, once."""

    def agree(self, name: str) -> None:
        """Somebody says "Go ahead" to the example of this name."""

    def close(self, name: str) -> None:
        """Nobody wants this one any more."""


@dataclass(frozen=True, slots=True)
class _Asked:
    letter: dict[str, Any]
    instead_of: str
    """The name of the request that was there last by then. There may still be something to hear of
    it."""


@dataclass
class Asking:
    """``about`` names the suggestion that all of this is about, if there is one. ``clock`` tells the
    time in Unix milliseconds."""

    UNREAD_MS: ClassVar[int] = 1_000
    """So soon after its words have come nobody can have read any of them. A press by then was
    meant for whatever stood in the same place before."""

    cortex: Cortex
    clock: Callable[[], int]
    about: str = ""
    example: bool = False
    """It is made to say "Go ahead" to, and never goes."""
    choice: Choice = field(default_factory=Choice)
    view: RequestView | None = None
    """What somebody has before them."""
    known: str = ""
    """The words that they had before them before these."""
    waits: Literal["", "to read", "to send"] = ""
    rev: int = -1
    """The latest document that was heard of here."""
    _asked: _Asked | None = None
    """What Cortex makes a request of now. It is asked for one at a time, and still makes this one
    after nobody wants it any more."""
    _read: tuple[str, str] = "", ""
    """The last request that came with its words: its name, and these."""
    _came: int = 0
    _last: str = ""
    """The name of the last one that was here."""

    # -- what somebody does --------------------------------------------------

    def begin(self, about: str = "", *, example: bool = False) -> None:
        """Another one from here on. Nothing of the one before stays."""

        self.close()
        self.about, self.example = about, example

    def take(self, view: RequestView, choice: Choice) -> None:
        """Somebody has asked for this one elsewhere, with this in it."""

        self.begin(view.about)
        self.choice, self.waits = choice, "to read"
        self._asked = _Asked(self._letter, "")
        self.hear(view)

    def show(self, choice: Choice) -> None:
        """Somebody wants to read a request with this in it."""

        self.choice = choice
        if self.waits == "to send":
            return
        self.waits = "to read"
        if self._asked is None:
            self._asked = _Asked(self._letter, self._last)
            self.cortex.prepare(self._letter)

    @property
    def _letter(self) -> dict[str, Any]:
        return {**self.choice.letter(), "about": self.about, "example": self.example}

    def confirm(self) -> None:
        """Somebody has read it and wants it sent, or says "Go ahead" to it. A second press finds
        nothing to send, and neither does one that nobody can have meant."""

        view = self.view
        if view is None or not (view.words and view.send) or self.waits:
            return
        if 0 <= self.clock() - self._came < self.UNREAD_MS:
            return
        self.waits = "to send"
        if view.example:
            self.cortex.agree(view.id)
        else:
            self.cortex.send(view.id)

    def close(self) -> None:
        """Somebody has seen enough. Whatever stands there can no longer be sent."""

        if self.view is not None and self.view.id:
            self.cortex.close(self.view.id)
        self.view, self.known, self.waits, self._read = None, "", "", ("", "")

    # -- what Cortex says ----------------------------------------------------

    @property
    def expects(self) -> bool:
        """Something that was asked for here is still to come."""

        return bool(self.waits) or self._asked is not None

    def hear(self, view: RequestView) -> None:
        """How it stands now. The same may come twice, and an older document is old. What nobody has
        asked for here, and nobody looks at, is none of ours."""

        if view.rev <= self.rev:
            return
        self.rev = view.rev
        ours = view.about == self.about or self._is_here(view)
        if not ours or (self.view is None and not self.expects):
            return
        if self._asked is not None and (not view.id or view.id != self._asked.instead_of):
            if not self._hear_answer(self._asked, view):
                return
        elif self.waits == "to send" and view.phase not in ("shown", "sending"):
            self.waits = ""
        if view.words and view.id != self._read[0]:
            self.known, self._read, self._came = self._read[1], (view.id, view.words), self.clock()
        self.view, self._last = None if view.phase == "gone" else view, view.id

    def _is_here(self, view: RequestView) -> bool:
        return self.view is not None and view.id == self.view.id

    def _hear_answer(self, asked: _Asked, view: RequestView) -> bool:
        """This is what was asked for. Says whether somebody is to have it before them."""

        if not self.waits:
            # They have closed it meanwhile.
            self._asked = None
            if view.phase != "gone":
                self.cortex.close(view.id)
            return False
        if view.phase == "preparing":
            # What they have before them stays until there is something to take its place.
            return self.view is None
        self._asked = None
        if asked.letter != self._letter:
            # They have chosen something else since. Nobody needs to read this one.
            self._last = view.id
            self.show(self.choice)
            return False
        self.waits = ""
        return True

    def hear_nothing(self, why: str = NO_ANSWER, *, begun: bool = True) -> None:
        """Cortex has not answered, and nobody waits any more. It still may, and that counts.

        ``begun``: it may have begun with what it was asked for.
        """

        waited, self.waits, self._asked = self.waits, "", None
        if not waited:
            return
        stays = RequestView(
            rev=max(0, self.rev), id=self.view.id if self.view is not None else "",
            about=self.about, example=self.example, phase="nothing", title=_NOTHING, text=why,
            again="Show it anew",
        )  # fmt: skip
        if waited == "to send" and not self.example and self.view is not None:
            stays = self.view.model_copy(update={
                "phase": "failed", "title": _WHO_KNOWS if begun else _STAYED, "text": why,
                "send": "", "again": stays.again, "note": "",
            })  # fmt: skip
        self.view = stays


__all__ = ["NO_ANSWER", "Asking", "Cortex"]
