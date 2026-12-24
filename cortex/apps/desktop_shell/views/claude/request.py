"""One request to Claude: what may go along, every word of it, and then what came back.

This is the only place from which a request is sent. What can be sent is what can be read
here, and never anything else.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any, Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent, QKeyEvent
from PySide6.QtWidgets import QStackedLayout, QVBoxLayout, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.text import Text, say
from cortex.apps.desktop_shell.views.claude.acts import Acts
from cortex.apps.desktop_shell.views.claude.asking import Asking, Phase
from cortex.apps.desktop_shell.views.claude.choosing import Choosing
from cortex.apps.desktop_shell.views.claude.outcome import NO_ANSWER
from cortex.apps.desktop_shell.views.claude.reading import Reading
from cortex.apps.desktop_shell.views.claude.what_goes import Prepared, time_left
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.waiting import Waiting

logger = logging.getLogger(__name__)

_PREPARED_WITHIN_MS: Final = 12_000
"""It is done on this Mac, in a moment."""
_ANSWERED_WITHIN_MS: Final = 60_000
"""Claude writes for some seconds. Cortex itself gives up after half a minute."""
_APART_MS: Final = 30
"""Whoever carries a question to Cortex takes one at a time. When its answer is here, it may
need a moment more before it takes the next."""


def _now() -> int:
    return time.time_ns() // 1_000_000


class RequestView(QWidget):
    """Shows what ``asking`` says. The signals go to Cortex, which answers with ``apply_...``.

    ``changed`` tells whoever holds this view that it has something to show, or no longer.
    ``kept`` outlives the app. It remembers which kinds of things somebody lets go along.
    """

    preview_requested = Signal(dict)
    confirmation_requested = Signal(str, str)
    cancellation_requested = Signal(str)
    changed = Signal()

    def __init__(self, kept: MutableMapping[str, Any]) -> None:
        super().__init__()
        self.asking = Asking(_Port(self), now=_now)
        self.is_open = False
        """There is something here to look at."""
        self._preparing = Waiting(self, lost_ms=_PREPARED_WITHIN_MS)
        self._sending = Waiting(self, lost_ms=_ANSWERED_WITHIN_MS)
        for waiting in (self._preparing, self._sending):
            waiting.lost.connect(self._nobody_answers)
        self._clock = QTimer(self, singleShot=True)
        self._clock.timeout.connect(self._tell_time)
        self._shown = _Shown()

        self.choosing = Choosing(kept)
        self.choosing.changed.connect(self._choose)
        self.asking.choose(self.choosing.choice)
        self.reading = Reading()
        self.acts = Acts([self.choosing, self.reading])
        self.acts.show_it.clicked.connect(self._show_it)
        self.acts.send.clicked.connect(self._send)
        self.acts.back.clicked.connect(self._go_back)
        # Qt puts the page that is shown behind its neighbours, and macOS reads in that order. So
        # the pages have a place of their own, before the buttons.
        pages = QWidget()
        self._pages = QStackedLayout(pages)
        self._pages.addWidget(self.choosing)
        self._pages.addWidget(self.reading)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.addWidget(pages, 1)
        whole.addWidget(self.acts)
        # A covered window counts nothing. Its time goes on all the same, and so it does while
        # the Mac sleeps.
        self._seen = Seen(self)
        self._seen.changed.connect(self._tell_time)
        self._follow()

    # -- what somebody does -------------------------------------------------

    def begin(self) -> None:
        """Somebody wants to see a request: of what they chose last, or first they choose."""

        if self.choosing.choice.is_empty:
            self.is_open = True
            self._follow()
        else:
            self._show_it()

    def _choose(self) -> None:
        self.asking.choose(self.choosing.choice)
        self._follow()

    def _show_it(self) -> None:
        self._preparing.begin()
        self.asking.show()
        self._follow()

    def _send(self) -> None:
        self.asking.confirm()
        if self.asking.phase == "sending":
            self._sending.begin()
        self._follow()

    def _go_back(self) -> None:
        """One step. What was ready to be sent no longer is."""

        if self._pages.currentWidget() is self.choosing or self.asking.phase == "answered":
            self.close_request()
        else:
            self.asking.back()
            self._follow()

    def close_request(self) -> None:
        """Nothing of it stays, but for the kinds of things that somebody has chosen."""

        if self.asking.phase == "answered":
            self.choosing.forget_note()
        self.is_open = False
        self.asking.back()
        self._follow()

    def withdraw(self) -> None:
        """Nothing may go any more. What has gone already is still told."""

        if self.asking.phase in ("choosing", "preparing", "reading", "over"):
            self.close_request()

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Escape goes one step back, and only from there does it put the window away."""

        if event.key() == Qt.Key.Key_Escape and self.acts.back.isEnabled():
            self._go_back()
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

    def apply_preview(self, payload: Mapping[str, Any]) -> None:
        self.asking.hear_prepared(payload)
        if self.asking.phase == "preparing":
            self._preparing.begin()
            QTimer.singleShot(_APART_MS, self, self.asking.prepare)
        self._follow()
        QTimer.singleShot(0, self, self._withdraw_unseen)

    def apply_confirmation(self, payload: Mapping[str, Any]) -> None:
        self.asking.hear_answer(payload)
        self._follow()

    def apply_error(self, payload: Mapping[str, Any]) -> None:
        """Something did not work: ``operation`` is "preview" or "confirm", and of the others
        nobody needs to hear. ``message`` says why, and ``went`` whether anything had gone."""

        operation, reason = str(payload.get("operation") or ""), str(payload.get("message") or "")
        logger.info("The request to Claude: %s, %s", operation, reason)
        if operation == "preview":
            self.asking.cannot_prepare(reason)
        elif operation == "confirm":
            self.asking.hear_no_answer(reason, payload.get("went"))
        self._follow()

    def _nobody_answers(self) -> None:
        """Whatever somebody is waiting for now, it does not come."""

        self.asking.cannot_prepare(NO_ANSWER)
        self.asking.hear_no_answer(NO_ANSWER)
        self._follow()

    # -- showing ------------------------------------------------------------

    def _follow(self) -> None:
        """Bring everything in line with ``asking``."""

        asking, before = self.asking, self._shown
        phase, prepared = asking.phase, asking.prepared
        for waiting, meanwhile in ((self._preparing, "preparing"), (self._sending, "sending")):
            if phase != meanwhile:
                waiting.end()
        if phase != "preparing":
            # Until the next request is there, whatever somebody has before them stays.
            self.is_open = self.is_open or phase != "choosing" or bool(asking.why_not)
            self._pages.setCurrentWidget(self.choosing if phase == "choosing" else self.reading)
        page = self._pages.currentWidget() if self.is_open else None
        now = self._shown = _Shown(phase, prepared, page)
        if prepared is not None and phase in ("reading", "over", "sending"):
            if prepared != before.prepared:
                self.reading.show_request(prepared, asking.known)
            self.reading.tell_where_it_goes(prepared, going=phase == "sending")
        elif phase != before.phase and asking.answer is not None:
            self.reading.show_answer(asking.answer)
        elif phase != before.phase and asking.trouble is not None:
            self.reading.show_trouble(asking.trouble)
        self.acts.tell(asking, self.choosing if phase == "choosing" else self.reading)
        self.changed.emit()
        self._read_out(before, now)
        self._tell_time()

    def _read_out(self, before: _Shown, now: _Shown) -> None:
        """What is new, to those who listen. By now it is on show."""

        page = self.reading
        parts: tuple[Text, ...] = ()
        if now.prepared is not None and now.prepared != before.prepared:
            parts = page.first_line, page.words.news
        elif now.phase == "sending" != before.phase:
            parts = (page.first_line,)
        elif now.phase in ("answered", "failed") and now.phase != before.phase:
            parts = page.first_line, page.about
        elif now.page is self.choosing is not before.page:
            parts = self.choosing.first_line, self.choosing.about, self.acts.why_not
        if parts:
            say(parts[0], " ".join(part.text() for part in parts if part.text()))

    def _tell_time(self) -> None:
        """How long it can still be sent. It is said again only when that is no longer true."""

        asking = self.asking
        self._clock.stop()
        if asking.phase == "reading" and asking.prepared is not None:
            left = asking.prepared.until - asking.now()
            if left <= 0:
                asking.expire()
                self._follow()
                return
            line, lasts = time_left(left)
            self.acts.note.tell(line)
            if self._seen.now:
                self._clock.start(lasts)
        else:
            self.acts.note.tell("Its time is over. Nothing was sent." if asking.phase == "over" else "")

    def take_keyboard(self, *, by_key: bool) -> None:
        """Somebody comes here with it. The same key once more is to do nothing."""

        chooses = self._pages.currentWidget() is self.choosing
        to = next(iter(self.choosing.switches.values())) if chooses else self.acts.back
        give_keyboard(to, by_key=by_key)
        deafen(to)


@dataclass(frozen=True, slots=True)
class _Shown:
    """What somebody has before them."""

    phase: Phase = "choosing"
    prepared: Prepared | None = None
    page: QWidget | None = None


class _Port:
    """What ``Asking`` calls Cortex: the signals of the view."""

    def __init__(self, view: RequestView) -> None:
        self._view = view

    def prepare(self, letter: dict[str, Any]) -> None:
        self._view.preview_requested.emit(letter)

    def give_back(self, name: str) -> None:
        self._view.cancellation_requested.emit(name)

    def send(self, name: str, phrase: str) -> None:
        self._view.confirmation_requested.emit(name, phrase)


__all__ = ["RequestView"]
