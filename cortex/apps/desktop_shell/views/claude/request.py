"""One request to Claude: every word of it, what goes along, and then what came back.

This is the only place from which a request is sent. What can be sent is what can be read
here, and never anything else. Settings has it for whoever asks of themselves, and a window of its
own for the suggestion on the card.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from typing import Any, Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent, QKeyEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views.claude.acts import Acts
from cortex.apps.desktop_shell.views.claude.asking import NO_ANSWER, Asking
from cortex.apps.desktop_shell.views.claude.reading import Reading
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import RequestView

logger = logging.getLogger(__name__)

_DONE_WITHIN_MS: Final = 60_000
"""Claude writes for some seconds. Cortex itself gives up after half a minute, and an editor that is
asked what it has in front of it may take some as well. That it has begun Cortex says at once."""


def _now() -> int:
    return time.time_ns() // 1_000_000


class RequestPage(QWidget):
    """Shows the document that ``asking`` has. The signals go to Cortex, which answers with
    ``apply``.

    ``changed`` tells whoever holds this that it has something to show, or no longer, and ``left``
    that somebody wants to go from here. ``keep`` remembers which kinds of things they let go along.
    """

    wanted = Signal(dict)
    sent = Signal(str)
    agreed = Signal(str)
    closed = Signal(str)
    changed = Signal()
    left = Signal()

    def __init__(
        self, keep: Callable[[Mapping[str, bool]], None], *, in_a_window: bool = False
    ) -> None:
        super().__init__()
        self.asking = Asking(_Port(self), clock=_now)
        self._waiting = Waiting(self, lost_ms=_DONE_WITHIN_MS)
        self._waiting.slow.connect(self._follow)
        self._waiting.lost.connect(self._nobody_answers)
        self._silence = QTimer(self, singleShot=True, interval=Waiting.LOST_MS)
        """Runs from each question until Cortex says anything at all."""
        self._silence.timeout.connect(self._waiting.give_up)
        for question in (self.wanted, self.sent, self.agreed):
            question.connect(lambda _: self._silence.start())
        self._heard: tuple[str, str] = "", ""
        """What was read out last: which request, and its first line."""
        self._note = ""
        """The same of what stands beside the buttons."""

        self.reading = Reading(keep)
        self.acts = Acts(self.reading, in_a_window=in_a_window)
        self.reading.along.changed.connect(self._make_it)
        self.acts.again.clicked.connect(self._make_it)
        self.acts.send.clicked.connect(self._send)
        self.acts.leave.clicked.connect(self.left)
        whole = Column(self)
        whole.put(self.reading, takes_the_rest=True)
        whole.put(self.acts)

    # -- what somebody does -------------------------------------------------

    def begin(self, kinds: Mapping[str, bool], *, example: bool = False) -> None:
        """Somebody wants to read a request with these kinds of things in it."""

        self.asking.begin(example=example)
        self.reading.along.begin(kinds, example=example)
        self._make_it()

    def read(self, view: RequestView, kinds: Mapping[str, bool]) -> None:
        """Somebody has asked for this one elsewhere, with these kinds of things in it."""

        self.reading.along.begin(kinds, fixed=True)
        self.asking.take(view, self.reading.along.choice)
        self._follow()

    def _make_it(self) -> None:
        self.asking.show(self.reading.along.choice)
        self._follow()

    def _send(self) -> None:
        self.asking.confirm()
        self._follow()

    def close_request(self) -> None:
        """Nothing of it stays, but for the kinds of things that somebody has chosen."""

        self.asking.close()
        self._follow()

    def withdraw(self) -> None:
        """Nothing may go any more. What has gone already is still told."""

        view = self.asking.view
        done = view is not None and view.phase in ("sending", "answered", "failed")
        if not done and self.asking.waits != "to send":
            self.close_request()

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Escape leads out of it, and only from outside does it put the window away."""

        if event.key() == Qt.Key.Key_Escape and self.acts.leave.isEnabled():
            self.acts.leave.click()
            return
        super().keyPressEvent(event)

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        if not event.spontaneous():
            QTimer.singleShot(0, self, self._withdraw_unseen)

    def _withdraw_unseen(self) -> None:
        """Nobody can send what nobody sees."""

        if not self.isVisible():
            self.withdraw()

    # -- what Cortex says ---------------------------------------------------

    def apply(self, view: RequestView) -> None:
        """How it stands. The same document may come twice."""

        self._silence.stop()
        self.asking.hear(view)
        self._follow()
        QTimer.singleShot(0, self, self._withdraw_unseen)

    def apply_silence(self, why: str = NO_ANSWER, *, begun: bool = True) -> None:
        """Cortex could not be asked, or has not answered. ``begun``: it may have done something of
        it all the same."""

        self.asking.hear_nothing(why, begun=begun)
        self._follow()

    def _nobody_answers(self) -> None:
        logger.warning("Nobody has answered about a request to Claude")
        self.apply_silence()

    # -- showing ------------------------------------------------------------

    @property
    def is_open(self) -> bool:
        """There is something here to look at."""

        return self.asking.view is not None

    def _follow(self) -> None:
        """Bring everything in line with ``asking``."""

        asking = self.asking
        if not asking.waits:
            self._waiting.end()
            self._silence.stop()
        elif not self._waiting.on:
            self._waiting.begin()
        if asking.view is not None:
            another = asking.view.title != self.reading.first_line.text()
            self.reading.show_view(asking.view, asking.known)
            if another:
                self.reading.to_the_top()
        self.acts.tell(asking, long=self._waiting.stage == "long")
        self.changed.emit()
        self._read_out()

    def _read_out(self) -> None:
        """What is new, to those who listen. By now it is on show."""

        view = self.asking.view
        if view is None:
            self._heard = "", ""
            return
        name, title = f"{view.id} {bool(view.words)}", view.title
        if (name, title) != self._heard:
            self._heard = name, title
            page = self.reading
            about = page.words.news if view.words and view.phase == "shown" else page.about
            say(page.first_line, " ".join(part for part in (title, about.text()) if part))
            self._note = view.note
        elif view.note != self._note:
            self._note = view.note
            say(self.acts.note, view.note)

    def take_keyboard(self, *, by_key: bool) -> None:
        """Somebody comes here with it. The same key once more is to do nothing."""

        give_keyboard(self.acts.leave, by_key=by_key)
        deafen(self.acts.leave)


class _Port:
    """What ``Asking`` calls Cortex: the signals of the page."""

    def __init__(self, page: RequestPage) -> None:
        self._page = page

    def prepare(self, letter: dict[str, Any]) -> None:
        self._page.wanted.emit(letter)

    def send(self, name: str) -> None:
        self._page.sent.emit(name)

    def agree(self, name: str) -> None:
        self._page.agreed.emit(name)

    def close(self, name: str) -> None:
        self._page.closed.emit(name)


__all__ = ["RequestPage"]
