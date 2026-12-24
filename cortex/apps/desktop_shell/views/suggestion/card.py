"""The card with the one suggestion there is, in every phase of its life."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QCursor, QHideEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme import focus
from cortex.apps.desktop_shell.theme.metrics import TIGHT
from cortex.apps.desktop_shell.theme.motion import SLOW_MS
from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.page import bring_into_view
from cortex.apps.desktop_shell.ui.stops import Filling, Stop, Stops
from cortex.apps.desktop_shell.ui.text import Text, say
from cortex.apps.desktop_shell.ui.window import FloatingSheet
from cortex.apps.desktop_shell.views import over_others
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.suggestion.choices import Choices
from cortex.apps.desktop_shell.views.suggestion.facts import Facts
from cortex.apps.desktop_shell.views.suggestion.model import (
    ASKS,
    AT_WORK,
    SPOKEN,
    Act,
    Seen,
    Standing,
    news,
    told,
    way_out,
)
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import StepView, SuggestionView
from cortex.services.keeping.quiet import NOT_NOW
from cortex.services.presentation.words import number

RINGS: Final[Mapping[str, Filling]] = MappingProxyType({
    "proposed": "open", "working": "half", "done": "full", "undone": "open", "yours": "full",
    "failed": "failed", "unsure": "unsure",
})
"""How a step stands, for those who see it. The ring is full if the change is there, whoever it
belongs to by now."""
_KEPT: Final = "\u00a0"
"""In the place of words that were there a moment ago."""


class SuggestionCard(FloatingSheet):
    """Draws the documents, and says what was pressed.

    It comes by itself, and takes the keyboard only for somebody who asks for it. After a
    press it waits for the next document. It goes when its time is over, unless somebody is
    on it. Its owner calls ``apply`` for every document, ``forget`` when Cortex is gone, and
    ``hide_words`` while others can see the screen.

    That something is being done is shown only once somebody would notice a wait. Mostly it is done
    before. And within one suggestion nothing moves up: each part keeps the room it has needed.
    """

    pressed = Signal(object)
    """A ``SuggestionAct``."""

    def __init__(self, now: Callable[[], int] = this_moment) -> None:
        """``now`` tells the time in Unix milliseconds."""

        super().__init__("Suggestion")
        self._now = now
        self._standing = Standing()
        self._heard: Seen | None = None
        """What those who listen have been told. Nothing, if the card has gone since."""
        self._words_hidden = False
        self._asked_why = False
        self._apart = False
        self._held: SuggestionView | None = None
        """It says that something is being done, and nobody waits for that yet."""
        self._slow = QTimer(self, singleShot=True, interval=SLOW_MS)
        self._slow.timeout.connect(self._show_the_wait)
        self._before: object = None
        """The program that was in front, if this had to take its place."""
        self.title = Text("", "title")
        self.text = Text("", "body", "ink_2")
        self.stops = Stops("What it changes")
        self._rooms = [_Room(part) for part in (self.title, self.text, self.stops)]
        self._air = QWidget()
        self._air.setFixedHeight(TIGHT)
        self.choices = Choices()
        self.trouble = Text("", "body", "ink_2")
        self.facts = Facts("Reasons")
        for room, gap in zip(self._rooms, (0, 7, 14), strict=True):
            self.column.put(room.part, gap)
            self.column.put(room)
        self.column.put(self._air)
        self.column.put(self.choices, 12)
        self.column.put(self.trouble, 8)
        self.column.put(self.facts, 12)

        self._clock = QTimer(self, singleShot=True)
        self._clock.timeout.connect(self._come_or_go)
        self._answer = Waiting(self)
        self._answer.lost.connect(self._nobody_answers)
        self.choices.chosen.connect(self._choose)
        self.escaped.connect(self._escape)

    # -- what the owner says -----------------------------------------------

    def apply(self, view: SuggestionView) -> None:
        """Show the next document. One that is no newer than the last changes nothing."""

        before = self._standing.view
        if self._is_at_work_only_now(view):
            self._held = view
            return
        self._let_go()
        if not self._standing.hear(view, self._now()):
            return
        self._answer.end()
        if view.phase != "gone":
            self._draw(view, another=before is None or before.id != view.id)
        self._come_or_go()

    def _is_at_work_only_now(self, view: SuggestionView) -> bool:
        """What was on the card is being done, or taken back, since a moment ago."""

        now = self._standing.view
        if view.phase not in AT_WORK or now is None or now.id != view.id or now.phase in AT_WORK:
            return False
        if self._held is None and self._is_seen:
            self._slow.start()
        return self._slow.isActive()

    def _show_the_wait(self) -> None:
        held = self._held
        if held is not None:
            self.apply(held)

    def _let_go(self) -> None:
        self._held = None
        self._slow.stop()

    def forget(self) -> None:
        """Cortex is gone: nobody would hear what is pressed. The next one counts anew."""

        self._let_go()
        self._standing = Standing()
        self._answer.end()
        self._come_or_go()

    def hide_words(self, hidden: bool) -> None:
        """Whether others can see the screen. There is nothing but words on this card."""

        if hidden != self._words_hidden:
            self._words_hidden = hidden
            self._come_or_go()

    def step_aside(self, name: str) -> None:
        """Somebody reads what Claude would get about the suggestion of this name, in a window of
        its own. The card comes back as soon as there is none any more."""

        self._standing.step_aside(name)
        self._come_or_go()

    @property
    def can_be_asked_for(self) -> bool:
        """Whether there is anything to show, also if somebody has put it away."""

        return not self._words_hidden and self._standing.can_be_asked_for(self._now())

    def focus_for_review(self) -> bool:
        """The person asks for the card: bring it back if they have put it away, and give it
        the keyboard. Says whether there is anything to show."""

        self._standing.ask_for()
        # If there is no button, what it is about is said again.
        self._heard = None
        if not self._come_or_go(asked_for=True):
            return False
        self.take_keyboard()
        self.choices.expect_keyboard()
        at = self.focusWidget()
        if isinstance(at, Button):
            # The system hands the keyboard over a moment later, and says only that the
            # window has it. By then the ring has to know that it is wanted.
            focus.ring_of(at).leave()
            focus.ring_of(at).show_around(at)
        return True

    # -- drawing -----------------------------------------------------------

    def _draw(self, view: SuggestionView, *, another: bool) -> None:
        had_text = not self.text.isHidden() and not another
        self.title.setText(view.title)
        self.text.setText(view.text or (_KEPT if had_text else ""))
        self.stops.set_stops([_stop(step) for step in view.steps])
        present(self.stops, bool(view.steps))
        # A step keeps some room under itself. Without any, the buttons would come too close.
        present(self._air, not view.steps)
        for room in self._rooms:
            room.keep(self.WIDTH - 2 * self.SIDE, anew=another)
        offered = any(choice.act == "why" for choice in view.asides)
        self._show_facts(self._asked_why and offered and not another)
        if another:
            self.page.verticalScrollBar().setValue(0)

    def _show_facts(self, wanted: bool) -> None:
        view, self._asked_why = self._standing.view, wanted
        self.facts.tell(view.why if view and wanted else ())

    # -- coming and going --------------------------------------------------

    @property
    def _is_seen(self) -> bool:
        """It is there, and not on its way out."""

        return self.isVisible() and not self._leaving

    @property
    def _is_held(self) -> bool:
        """Somebody is on it, with the pointer or with the keyboard."""

        if self.isActiveWindow() and self.choices.has_keyboard:
            return True
        return self.geometry().contains(QCursor.pos())

    def _come_or_go(self, *, asked_for: bool = False) -> bool:
        """Be there or not, as things stand now, and look again when that may be another
        answer. Says which it is."""

        now, seen, view = self._now(), self._is_seen, self._standing.view
        there = not self._words_hidden and self._standing.there(now, held=seen and self._is_held)
        if there and view is not None:
            if not (seen or asked_for):
                self._standing.arrive(now)
            line = self._standing.line(now)
            # What is back already is not taken back again.
            left = [step for step in view.steps if step.state != "undone"]
            self.choices.tell(line, facts=self._asked_why, about=told(left))
            self.trouble.setText(line.trouble)
            self.appear()
            before, self._heard = self._heard, (view, line)
            # Whoever comes with the keyboard hears from the button what it does.
            say(self.title, "" if asked_for and line.main else news(before, self._heard))
        elif seen:
            self._heard = None
            self.choices.dismiss_keyboard()
            self.leave()
        wait = self._standing.look_again(now) if there else None
        self._clock.stop() if wait is None else self._clock.start(wait)
        return there

    def hide(self) -> None:
        before, self._before = self._before, None
        with over_others.gone_quietly(before):
            super().hide()

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Nothing rings for a card that is not there. One that somebody has closed from
        outside, as the app does when it ends, is as good as put away."""

        super().hideEvent(event)
        if event.spontaneous():
            return
        self._clock.stop()
        if not self._leaving:
            self._heard = None
            self._standing.put_away()

    # -- over other programs' windows --------------------------------------

    def _dress_native(self) -> None:
        super()._dress_native()
        self._apart = over_others.stand_apart(self)

    def raise_(self) -> None:
        """It lies above everything as it is. With this, Qt brings all of Cortex to the front."""

        if not self._apart:
            self._before = over_others.in_front() or self._before
            super().raise_()

    # -- pressing ----------------------------------------------------------

    def _choose(self, act: Act) -> None:
        if not (self._is_seen and self._standing.may_press(act, self._now())):
            return
        if act != "why":
            self._press(act)
            return
        self._show_facts(not self._asked_why)
        self._come_or_go()
        if self._asked_why:
            # Once they have found their place, which may be below the edge of the card.
            QTimer.singleShot(0, self, lambda: bring_into_view(self.facts))
            say(self.facts, self.facts.words)

    def _escape(self) -> None:
        """The way out that the document offers. If it has none, the card is only put away:
        what it is about goes on, and it can be asked for."""

        if not self._is_seen:
            return
        act = way_out(self._standing.view)
        if act is not None:
            self._press(act)
        else:
            self._standing.put_away()
            self._come_or_go()

    def _press(self, act: Act) -> None:
        said = self._standing.press(act)
        if act in ASKS:
            self._answer.begin()
        elif act == "not_now" and said is not None:
            say(self.title, f"Quiet for {number(NOT_NOW)} minutes.")
        self._come_or_go()
        if said is not None:
            self.pressed.emit(said)

    def _nobody_answers(self) -> None:
        self._standing.nobody_answers()
        self._come_or_go()


class _Room(QWidget):
    """What a part leaves free below it once it is lower than it has been. So whoever has just
    pressed "Undo" does not see everything go up and down again."""

    def __init__(self, part: QWidget) -> None:
        super().__init__()
        self.part = part
        self._most = 0

    def keep(self, width: int, *, anew: bool) -> None:
        now = 0 if self.part.isHidden() else self.part.heightForWidth(width)
        if isinstance(self.part, Text):
            now -= self.part.tail(width)
        self._most = now if anew else max(self._most, now)
        self.setFixedHeight(self._most - now)
        present(self, self._most > now)


def _stop(step: StepView) -> Stop:
    return Stop(step.id, step.text, step.where, RINGS[step.state], SPOKEN.get(step.state, ""))
