"""A request to Claude, from "show me" to what came of it.

Cortex prepares it on this Mac and names it. The name is good for one sending within a
short time, of exactly the words that were shown. This keeps the two together: nothing can
be sent that is not on the screen, and whatever is not sent is given back.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal, Protocol

from cortex.apps.desktop_shell.views.claude.outcome import (
    NO_ANSWER,
    NOT_READABLE,
    UNREADABLE,
    Answer,
    Trouble,
    answer_in,
    what_happened,
    why_nothing,
)
from cortex.apps.desktop_shell.views.claude.what_goes import Choice, Prepared, read

Phase = Literal["choosing", "preparing", "reading", "over", "sending", "answered", "failed"]


class Cortex(Protocol):
    """Who prepares and sends it. Everything here answers later, if at all."""

    def prepare(self, letter: dict[str, Any]) -> None:
        """Make a request of this, and name it."""

    def give_back(self, name: str) -> None:
        """This one will not be sent any more."""

    def send(self, name: str, phrase: str) -> None:
        """Send the one with this name, once."""


@dataclass
class Asking:
    """Where one request stands. ``now`` tells the time in Unix milliseconds."""

    UNREAD_MS: ClassVar[int] = 1_000
    """So soon after it has come nobody can have read any of it. A press by then was meant for
    whatever stood in the same place before."""

    cortex: Cortex
    now: Callable[[], int]
    phase: Phase = "choosing"
    choice: Choice = field(default_factory=Choice)
    prepared: Prepared | None = None
    """What can be read. As long as it can also be sent, the phase is "reading"."""
    known: str = ""
    """The words that somebody had before them when they asked to see the same anew."""
    answer: Answer | None = None
    trouble: Trouble | None = None
    why_not: str = ""
    """Why there is nothing to read."""
    _asked: Choice | None = None
    """What Cortex is preparing now. It takes one at a time and drops a second one."""
    _overdue: bool = False
    """It has not answered, and nobody waits any more. It still may."""
    _came: int = 0

    # -- what somebody does --------------------------------------------------

    def choose(self, choice: Choice) -> None:
        self.choice = choice
        self.why_not = ""

    def show(self) -> None:
        """Somebody wants to read it."""

        self.known = self.prepared.words if self.prepared is not None else ""
        self._put_away()
        self.phase, self.why_not = "preparing", ""
        self.prepare()

    def prepare(self) -> None:
        """Have Cortex make a request of what is chosen now, unless it is still at another one."""

        if self.phase == "preparing" and self._asked is None:
            self._asked = self.choice
            self.cortex.prepare(self.choice.letter())

    def back(self) -> None:
        """Somebody wants to choose again, or has gone. Nothing stays ready to be sent."""

        self._put_away()
        self.phase, self.answer, self.trouble, self.why_not = "choosing", None, None, ""

    def confirm(self) -> None:
        """Somebody has read it and wants it sent. A second press finds nothing to send."""

        if self.phase != "reading" or self.prepared is None:
            return
        now = self.now()
        if now >= self.prepared.until:
            self.expire()
        elif not 0 <= now - self._came < self.UNREAD_MS:
            self.phase = "sending"
            self.cortex.send(self.prepared.id, self.prepared.phrase)

    def expire(self) -> None:
        """Its time is over. It can still be read."""

        if self.phase == "reading" and self.prepared is not None:
            self.phase = "over"
            self.cortex.give_back(self.prepared.id)

    # -- what Cortex says ----------------------------------------------------

    def hear_prepared(self, payload: Mapping[str, Any]) -> None:
        """It counts only if it is what somebody is waiting for now.

        If they have chosen something else since, the phase is still "preparing", and
        :meth:`prepare` asks once more. One that nobody has asked for here belongs to another
        window, and to give it back would take it away from there.
        """

        asked, self._asked = self._asked, None
        if asked is None and not self._overdue:
            return
        self._overdue = False
        try:
            prepared = read(payload)
        except ValueError:
            self._drop(str(payload.get("preview_id") or ""))
            self.cannot_prepare(UNREADABLE)
            return
        if self.phase != "preparing" or asked != self.choice:
            self._drop(prepared.id)
        elif prepared.selection != self.choice.selection:
            # The late answer to an older question. It may hold what was left out since.
            self._drop(prepared.id)
            self.cannot_prepare(NO_ANSWER)
        else:
            self.prepared, self.phase, self._came = prepared, "reading", self.now()
            if self._came >= prepared.until:
                self.expire()

    def cannot_prepare(self, reason: str) -> None:
        """Cortex has said why, or it has said nothing for too long: :data:`NO_ANSWER`."""

        self._overdue = self._asked is not None and reason == NO_ANSWER
        self._asked = None
        if self.phase == "preparing":
            self.phase, self.why_not = "choosing", why_nothing(reason)

    def hear_answer(self, payload: Mapping[str, Any]) -> None:
        """What Claude wrote. An answer to another request than the one that was sent is none."""

        if self.phase != "sending" or self.prepared is None:
            return
        if payload.get("preview_id") != self.prepared.id:
            return
        try:
            self.answer = answer_in(payload)
        except ValueError:
            self.hear_no_answer(NOT_READABLE)
        else:
            self.phase, self.trouble = "answered", None

    def hear_no_answer(self, reason: str, went: bool | None = None) -> None:
        """``went``: whether a request had left this Mac, if Cortex says so."""

        if self.phase == "sending":
            self.phase, self.answer, self.trouble = "failed", None, what_happened(reason, went)

    # -- between them --------------------------------------------------------

    def _put_away(self) -> None:
        if self.phase == "reading" and self.prepared is not None:
            self.cortex.give_back(self.prepared.id)
        self.prepared = None

    def _drop(self, name: str) -> None:
        if name:
            self.cortex.give_back(name)


__all__ = ["Asking", "Cortex", "Phase"]
