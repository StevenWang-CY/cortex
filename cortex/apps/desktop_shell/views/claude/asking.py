"""One request to Claude as a window knows it: what somebody has before them, and what they wait for.
No Qt.

Cortex makes the requests, names them, and says how each stands. This keeps the two sides together:
nothing can be sent that is not on the screen.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar, Final, Literal

from cortex.libs.schemas.views import RequestAct, RequestView

ANEW: Final = "Show it anew"
SILENT: Final = "Cortex didn’t answer. Try again in a moment."
_NOBODY_KNOWS: Final = "Cortex didn’t answer. Whatever went stands in Settings, under Claude."


@dataclass
class Asking:
    """``press`` tells Cortex what somebody has pressed. It answers later, with a document, if at all.
    ``clock`` tells the time in Unix milliseconds. ``about`` names the suggestion that all of this is
    about. If it is about none, it is an example."""

    UNREAD_MS: ClassVar[int] = 1_000
    """So soon after its words have come nobody can have read any of them. A press by then was
    meant for whatever stood in the same place before."""

    press: Callable[[RequestAct], None]
    clock: Callable[[], int]
    about: str = ""
    view: RequestView | None = None
    """What somebody has before them."""
    waits: Literal["", "to read", "to send"] = ""
    _rev: int = -1
    """The latest document that was heard of here."""
    _read: str = ""
    """The name of the request whose words came last."""
    _came: int = 0

    @property
    def is_going(self) -> bool:
        """They have sent it, and nobody knows yet what comes of it."""

        return self.waits == "to send" or (self.view is not None and self.view.phase == "sending")

    # -- what somebody does --------------------------------------------------

    def show(self) -> None:
        """They want to read one, or another one in the place of this."""

        self.waits = "to read"
        self.press(RequestAct(act="show", about=self.about))

    def change(self) -> bool:
        """They have chosen that something else goes along. Cortex makes another one by itself, and
        until that is there nothing can be sent. Says whether there is one to wait for."""

        if self.view is None or self.view.phase not in ("shown", "over") or self.waits:
            return False
        self.waits = "to read"
        return True

    def confirm(self) -> None:
        """They have read it and want it sent, or say "Go ahead" to it. A second press finds nothing to
        send, and neither does one that nobody can have meant."""

        view = self.view
        if view is None or not (view.words and view.send) or self.waits:
            return
        if 0 <= self.clock() - self._came < self.UNREAD_MS:
            return
        self.waits = "to send"
        act: Final = "send" if view.about else "go ahead"
        self.press(RequestAct(act=act, about=view.about, id=view.id))

    def close(self) -> None:
        """They have seen enough. Whatever stands there can no longer be sent."""

        if self.view is not None or self.waits:
            self.press(RequestAct(act="close", about=self.about))
        self.view, self.waits = None, ""

    # -- what Cortex says ----------------------------------------------------

    def hear(self, view: RequestView) -> bool:
        """How it stands now. Says whether that is news here. The same may come twice, and an older
        document is old."""

        if view.about != self.about or view.rev <= self._rev:
            return False
        self._rev = view.rev
        the_same = self.view is not None and view.id != "" and view.id == self.view.id
        if self.waits == "to read" and self.view and (view.phase == "preparing" or the_same):
            # What they have before them stays until there is something to take its place. It may be told
            # once more meanwhile.
            return True
        if view.phase not in ("preparing", "sending"):
            self.waits = ""
        if view.words and view.id != self._read:
            self._read, self._came = view.id, self.clock()
        self.view = None if view.phase == "gone" else view
        return True

    def hear_nothing(self) -> None:
        """Cortex has not answered, and nobody waits any more. It still may, and that counts."""

        waited, going, self.waits = self.waits, self.is_going, ""
        if going and self.view is not None and self.about:
            self.view = self.view.model_copy(update={
                "phase": "failed", "title": "Cortex can’t tell if it went.", "text": _NOBODY_KNOWS,
                "send": "", "keeps": "", "rules": "", "note": "",
            })  # fmt: skip
        elif waited:
            self.view = RequestView(
                rev=max(0, self._rev), about=self.about, phase="nothing",
                title="There is nothing to read.", text=SILENT, again=ANEW,
            )


__all__ = ["ANEW", "SILENT", "Asking"]
