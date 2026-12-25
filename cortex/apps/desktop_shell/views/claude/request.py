"""One request to Claude: what it is for, every word of it, and what can be pressed under it.

This is the only place from which a request is sent. What can be sent is what can be read here, and
never anything else. The page of Settings has it for the example, and a window of its own for the
suggestion on the card.
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QHideEvent, QKeyEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, HAIR, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.quoted import Quoted
from cortex.apps.desktop_shell.ui.text import LiveText, say
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.model import ABOUT_CODE, CODE
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, hand_on
from cortex.apps.desktop_shell.views.settings.leaf import (
    SIDE,
    WAITS,
    WIDEST,
    Leaf,
    Paragraph,
    on_off,
)
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import RequestAct, RequestView

logger = logging.getLogger(__name__)


def _now() -> int:
    return time.time_ns() // 1_000_000


class RequestPage(QWidget):
    """Shows the document that ``asking`` has. ``pressed`` goes to Cortex, which answers with
    ``apply``. ``changed`` tells whoever holds this that it has something to show, or no longer, and
    ``left`` that somebody wants to go from here."""

    pressed = Signal(object)
    """A ``RequestAct``."""
    changed = Signal()
    left = Signal()

    def __init__(self, store: Store, *, in_a_window: bool = False) -> None:
        """A window of its own can be closed at any time, but there is no way back to another page
        while something is being sent."""

        super().__init__()
        self.asking = Asking(self._press, clock=_now)
        self._store = store
        self._code = store.now.claude_code
        self._in_a_window = in_a_window
        self._waiting = Waiting(self)
        self._waiting.slow.connect(self._follow)
        self._waiting.lost.connect(self._nobody_answers)
        self._heard = ""
        """What was read out last."""

        self.reading = Reading(store)
        self.send, self.again = Button("", "main"), Button("", "main")
        self.leave = Button("Close" if in_a_window else "Back")
        self.note = LiveText("", "body", "ink_3")
        self.send.clicked.connect(self._send)
        self.again.clicked.connect(self.show_one)
        self.leave.clicked.connect(self.left)
        acts, line = QWidget(), Bar()
        acts.setMaximumWidth(WIDEST)
        for part in (self.send, self.again, self.leave):
            line.put(part)
        line.put(self.note, far=True)
        below = Column(acts, side=SIDE, bottom=BLOCK)
        below.put(Edge(self.reading))
        below.put(line, SNUG)
        whole = Column(self)
        whole.put(self.reading, takes_the_rest=True)
        whole.put(acts)
        self.destroyed.connect(store.listen(self._code_may_go_now))

    # -- what somebody does -------------------------------------------------

    def show_one(self) -> None:
        """Somebody wants to read one."""

        self.asking.show()
        self._follow()

    def _press(self, act: RequestAct) -> None:
        if act.act != "close":
            self._waiting.begin()
        self.pressed.emit(act)

    def _send(self) -> None:
        self.asking.confirm()
        self._follow()

    def _code_may_go_now(self) -> None:
        """Or no longer, whether they have pressed here or on the page of Settings."""

        before, self._code = self._code, self._store.now.claude_code
        if before != self._code and self.asking.change():
            self._waiting.begin()
            self._follow()

    def close_request(self) -> None:
        """Nothing of it stays."""

        self.asking.close()
        self._follow()

    def withdraw(self) -> None:
        """Nothing may go any more. What has gone already is still told."""

        view = self.asking.view
        done = view is not None and view.phase == "failed"
        if not done and not self.asking.is_going:
            self.close_request()

    def lose(self) -> None:
        """Cortex is not there any more. Of one that is on its way nobody will say what came of it."""

        if self.asking.is_going:
            self._nobody_answers()
        else:
            self.withdraw()

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Escape leads out of it, and only from outside does it put the window away."""

        if event.key() == Qt.Key.Key_Escape and self.leave.isEnabled():
            self.leave.click()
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

        if self.asking.hear(view):
            if view.phase in ("preparing", "sending") or not self.asking.waits:
                # It is at work, and it says so itself when it cannot go on. Or there is the answer.
                self._waiting.end()
            self._follow()
            QTimer.singleShot(0, self, self._withdraw_unseen)

    def _nobody_answers(self) -> None:
        logger.warning("Nobody has answered about a request to Claude")
        self.asking.hear_nothing()
        self._follow()

    # -- showing ------------------------------------------------------------

    @property
    def is_open(self) -> bool:
        """There is something here to look at."""

        return self.asking.view is not None

    def _follow(self) -> None:
        """Bring everything in line with ``asking``."""

        view = self.asking.view
        if not self.asking.waits:
            self._waiting.end()
        if view is not None:
            another = view.title != self.reading.first_line.text()
            self.reading.show_view(view)
            if another:
                self.reading.to_the_top()
        self._tell_the_buttons(view)
        self.changed.emit()
        self._read_out(view)

    def _tell_the_buttons(self, view: RequestView | None) -> None:
        waits, going = self.asking.waits, self.asking.is_going
        send, again, note = (view.send, view.again, view.note) if view is not None else ("", "", "")
        # First: whoever is at a button that goes comes to this one.
        self.leave.setEnabled(self._in_a_window or not going)
        at_work = "Sending it…" if going and self.asking.about else WAITS
        self.send.setText(send or self.send.text() or at_work)
        self.send.set_busy(going or (waits == "to read" and self._waiting.stage == "long"), at_work)
        self._have(self.send, bool(send) or going)
        if again:
            self.again.setText(again)
        self.again.set_busy(waits == "to read", WAITS)
        self._have(self.again, bool(again))
        self.note.tell(note)

    def _have(self, button: Button, there: bool) -> None:
        """Whoever has pressed one that goes is then at the one that sends nothing."""

        if not there:
            hand_on(button, self.leave)
        present(button, there)

    def _read_out(self, view: RequestView | None) -> None:
        """What is new, to those who listen. By now it is on show."""

        news = "" if view is None else " ".join(
            part for part in (view.title, view.text, view.code, view.secret, view.note) if part
        )  # fmt: skip
        if news and news != self._heard:
            say(self.reading.first_line, news)
        self._heard = news

    def take_keyboard(self, *, by_key: bool) -> None:
        """Somebody comes here with it. The same key once more is to do nothing."""

        give_keyboard(self.leave, by_key=by_key)
        deafen(self.leave)


class Reading(Leaf):
    """What there is to read of a document, the words between what they are for and who keeps them."""

    def __init__(self, store: Store) -> None:
        super().__init__()
        self.code = on_off(store, "claude_code", CODE, ABOUT_CODE)
        self.words = Quoted()
        self._words = ""
        self._whole = Group("The request, word for word")
        Column(self._whole).put(self.words)
        self.secret, self.keeps, self.holds = Paragraph(), Paragraph(), Paragraph()
        self._at = ""
        self.rules = Button("Read their rules")
        self.rules.clicked.connect(lambda: _open(self._at))
        link = Bar()
        link.put(self.rules)
        self.add(self.code, SNUG)
        self.add(self._whole, SNUG)
        for part in (self.secret, self.keeps):
            self.add(part, SNUG)
        self.column.put(link, HAIR)
        self.add(self.holds, SNUG)

    def show_view(self, view: RequestView) -> None:
        self.first_line.tell(view.title)
        self.about.setText(view.text)
        if view.words and view.words != self._words:
            self._words = view.words
            self.words.quote(view.words)
        self.have(self.code, view.code is not None)
        self.code.set_help(view.code or ABOUT_CODE)
        self.secret.setText(view.secret)
        self.keeps.setText(view.keeps)
        self.holds.setText(view.holds)
        self._at = view.rules if view.rules.startswith("https://") else ""
        self.have(self.rules, bool(self._at))
        self.have(self._whole, bool(view.words))

    def to_the_top(self) -> None:
        self.verticalScrollBar().setValue(0)


def _open(address: str) -> None:
    if address:
        QDesktopServices.openUrl(QUrl(address))


__all__ = ["RequestPage"]
