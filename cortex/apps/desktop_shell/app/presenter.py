"""What Cortex says, for whoever draws it, and what somebody has pressed, for Cortex.

Every letter that the daemon says by itself stands in one table, with whom it goes to. An answer
goes to whoever has asked, and nobody else hears it. Of a document that says how something stands
the last one is kept, so that a window which is built later can show it at once. Nothing else is
kept here, and nothing is decided.

A window that cannot draw something keeps no other from it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from enum import Enum
from itertools import count
from typing import Any, Final, Generic, TypeVar

from pydantic import BaseModel, ValidationError
from PySide6.QtCore import QObject

from cortex.apps.desktop_shell.app.engine import Engine, Standing
from cortex.apps.desktop_shell.mistakes import apart, note
from cortex.libs.schemas.realtime import (
    Breath,
    BreathingDone,
    BreathingScreen,
    CameraAct,
    Connected,
    DaysRequest,
    Face,
    LookView,
    MacNews,
    PageName,
    PageWatch,
    SessionsReply,
    SessionsRequest,
    StateUpdatePayload,
    StateWatch,
    WentRequest,
)
from cortex.libs.schemas.views import (
    CameraView,
    ClaudeView,
    DaysView,
    DayView,
    FocusView,
    MacsView,
    PauseAct,
    PickUpAct,
    QuestionView,
    RequestAct,
    RequestView,
    SaidAct,
    SpeakAct,
    SpokenView,
    SuggestionAct,
    SuggestionView,
    WentView,
)
from cortex.libs.schemas.ws_message import GoalSet
from cortex.libs.schemas.ws_message_types import MessageType

logger = logging.getLogger(__name__)

_OURS: Final = "desktop_"
"""How the name of every question begins that is asked here."""

T = TypeVar("T")
M = TypeVar("M", bound=BaseModel)
Take = Callable[[dict[str, Any]], BaseModel | None]
"""Takes a letter. What it returns answers the question that was in it."""


class NoAnswer(Enum):
    """Why somebody who has asked hears nothing."""

    GONE = "gone"
    """Cortex is not there, or was not there any more when it could have answered."""
    FAILED = "failed"
    """It was there and could not do it. Its log says why."""


Then = Callable[[dict[str, Any] | NoAnswer], object]


class News(Generic[T]):
    """One kind of thing that is told. Whoever follows it hears each one from then on."""

    def __init__(self) -> None:
        self._followers: list[Callable[[T], object]] = []

    def follow(self, hear: Callable[[T], object]) -> Callable[[], None]:
        """What this returns ends it. A window that does not live as long as the app needs that."""

        self._followers.append(hear)

        def end() -> None:
            if hear in self._followers:
                self._followers.remove(hear)

        return end

    def tell(self, news: T) -> None:
        for hear in tuple(self._followers):
            apart(hear, news)


class Latest(News[T]):
    """The same for what says how something stands: whoever comes later hears the last one. A
    document that is older than that is no news to anybody."""

    def __init__(self, last: T | None = None) -> None:
        super().__init__()
        self.last = last

    def follow(self, hear: Callable[[T], object]) -> Callable[[], None]:
        end = super().follow(hear)
        if self.last is not None:
            apart(hear, self.last)
        return end

    def tell(self, news: T) -> None:
        if self.last is None or _number(news) >= _number(self.last):
            self.last = news
            super().tell(news)


class Presenter(QObject):
    """One for the whole app. It does not know which windows there are."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self._engine = engine
        self._numbers = count(1)
        self._asked: dict[str, Then] = {}
        """Questions of our own that have no answer yet."""

        self.standing: Latest[Standing] = Latest(engine.standing)
        self.settings: News[Mapping[str, Any]] = News()
        """A ``SettingsReport``. The store of the settings remembers it."""
        self.day: Latest[DayView] = Latest()
        self.days: News[DaysView] = News()
        """Some that are told anew because something else is true of them now. Who asks for days hears
        of them alone: :meth:`ask_for_days`."""
        self.suggestion: Latest[SuggestionView] = Latest()
        self.macs: Latest[MacsView] = Latest()
        self.company: Latest[Connected] = Latest()
        self.look: Latest[LookView] = Latest()
        self.focus: Latest[FocusView] = Latest()
        """The page "Focus and strain", for as long as :meth:`watch_page` says that it is seen."""
        self.camera: Latest[CameraView] = Latest()
        """The page "Camera", on the same terms,"""
        self.question: Latest[QuestionView] = Latest()
        """How the last half hour was, while somebody is asked."""
        self.face: News[Face] = News()
        """and the points of a face for it."""
        self.spoken: Latest[SpokenView] = Latest()
        """What the page "Interruptions" has besides the settings, on the same terms."""
        self.requests: News[RequestView] = News()
        """Those to Claude that somebody reads before they go."""
        self.claude: Latest[ClaudeView] = Latest()
        """How it stands with it, as long as it is switched on."""
        self.breath: News[Breath] = News()
        self.health: News[StateUpdatePayload] = News()
        self.called: News[str] = News()
        """Somebody wants the window. The name of a page of Settings, or nothing."""
        self.breathe: Callable[[BreathingScreen], BreathingDone | None] = _nobody_breathes

        self.letters: Mapping[MessageType, Take] = {
            MessageType.SETTINGS_SYNC: self.settings.tell,
            MessageType.DAY_VIEW: _read(DayView, self.day.tell),
            MessageType.DAYS_VIEW: _read(DaysView, self.days.tell),
            MessageType.SUGGESTION_VIEW: _read(SuggestionView, self.suggestion.tell),
            MessageType.MACS_VIEW: _read(MacsView, self.macs.tell),
            MessageType.CONNECTED: _read(Connected, self.company.tell),
            MessageType.LOOK_VIEW: _read(LookView, self.look.tell),
            MessageType.FOCUS_VIEW: _read(FocusView, self.focus.tell),
            MessageType.CAMERA_VIEW: _read(CameraView, self.camera.tell),
            MessageType.FACE: _read(Face, self.face.tell),
            MessageType.QUESTION_VIEW: _read(QuestionView, self.question.tell),
            MessageType.SPOKEN_VIEW: _read(SpokenView, self.spoken.tell),
            MessageType.REQUEST_VIEW: _read(RequestView, self.requests.tell),
            MessageType.CLAUDE_VIEW: _read(ClaudeView, self.claude.tell),
            MessageType.BREATH: _read(Breath, self.breath.tell),
            MessageType.STATE_UPDATE: _read(StateUpdatePayload, self.health.tell),
            MessageType.RAISE_DASHBOARD: lambda said: self.called.tell(str(said.get("target") or "")),
            MessageType.BREATHING_SCREEN: _read(
                BreathingScreen, lambda asked: apart(self.breathe, asked) or _nobody_breathes(asked)
            ),
            MessageType.ERROR: _regret,
        }
        engine.stands.connect(self._stand)
        engine.heard.connect(self._hear)

    # -- what Cortex says ---------------------------------------------------

    def _stand(self, now: Standing) -> None:
        if now.running != "running":
            # What it has said is about another time, and it counts its documents anew.
            self.day.last = self.suggestion.last = self.company.last = self.look.last = None
            self.focus.last = self.camera.last = self.question.last = self.spoken.last = None
            self.macs.last = self.claude.last = None
            asked, self._asked = self._asked, {}
            for then in asked.values():
                apart(then, NoAnswer.GONE)
        self.standing.tell(now)

    def _hear(self, about: str, said: dict[str, Any], question: str | None) -> None:
        if question is not None and question.startswith(_OURS):
            then = self._asked.pop(question, None)
            # Whoever has asked may have been told already that Cortex is on its way out.
            if then is not None:
                apart(then, NoAnswer.FAILED if about == MessageType.ERROR else said)
            return
        take = self.letters.get(MessageType(about))
        if take is None:
            logger.error("Cortex has said %s, and no window knows what that is", about)
            return
        answer = take(said)
        if answer is not None and question:
            self._say(MessageType(about), answer, answers=question)

    # -- what somebody has pressed ------------------------------------------

    def set_goal(self, title: str) -> None:
        self._say(MessageType.GOAL_SET, GoalSet(title=title))

    def pause(self, act: PauseAct) -> None:
        self._say(MessageType.PAUSE_ACT, act)

    def pick_up(self, rows: tuple[str, ...], *, tomorrow: bool = False) -> None:
        self._say(MessageType.PICK_UP_ACT, PickUpAct(ids=rows, tomorrow=tomorrow, request_id=self._name()))

    def press(self, act: SuggestionAct) -> None:
        self._say(MessageType.SUGGESTION_ACT, act)

    def press_request(self, act: RequestAct) -> None:
        """On a request to Claude, or to read one."""

        self._say(MessageType.REQUEST_ACT, act)

    def change(self, letter: Mapping[str, Any]) -> None:
        """A ``SettingsAct``, as the store of the settings writes it."""

        self._engine.say(MessageType.SETTINGS_SYNC, letter)

    def show_the_camera(self, *, on: bool, breathing: bool = False) -> None:
        """Open it for a look, or for the breath of whoever breathes, or let go of it."""

        self._say(MessageType.CAMERA_ACT, CameraAct(what="breath" if breathing else "look", on=on))

    def watch(self, on: bool) -> None:
        self._say(MessageType.STATE_WATCH, StateWatch(on=on))

    def tell_of_this_mac(self, news: MacNews, done: Callable[[], object] = lambda: None) -> None:
        """``done`` once Cortex has done what is to be done about it, or is not there."""

        self.ask(MessageType.MAC_NEWS, news, MacNews, lambda _: done())

    def watch_page(self, page: PageName, *, on: bool) -> None:
        """Somebody sees this page now, or does not any more. Cortex has forgotten that after it
        was started again, so whoever is seen then says it once more."""

        self._say(MessageType.PAGE_WATCH, PageWatch(page=page, on=on))

    def say_how_it_was(self, act: SaidAct) -> None:
        """A stretch of a day, or this moment. The day, the days and the page come anew."""

        self._say(MessageType.SAID_ACT, act)

    def speak_again(self, reason: str) -> None:
        """About what Cortex has fallen silent: the ``reason`` of a ``Silence``."""

        self._say(MessageType.SPEAK_ACT, SpeakAct(reason=reason))

    def forget_focus(self, then: Callable[[bool], object]) -> None:
        """Everything that is known of focus and strain on this Mac. ``then`` hears whether it is
        gone."""

        self._ask(MessageType.FORGET_FOCUS, {}, lambda said: then(
            not isinstance(said, NoAnswer) and said.get("forgotten") is True
        ))

    # -- what is asked ------------------------------------------------------

    def ask_for_days(self, before: str, then: Callable[[DaysView | NoAnswer], object]) -> None:
        """Those before that date. Without one, the latest."""

        self.ask(MessageType.REQUEST_DAYS, DaysRequest(before=before or None), DaysView, then)

    def ask_for_sessions(self, day: str, then: Callable[[SessionsReply | NoAnswer], object]) -> None:
        self.ask(MessageType.REQUEST_SESSIONS, SessionsRequest(day=day), SessionsReply, then)

    def ask_what_went(
        self, then: Callable[[WentView | NoAnswer], object], *, forget: bool = False
    ) -> None:
        """To Claude, in the last seven days. ``forget`` erases that first."""

        self.ask(MessageType.REQUEST_WENT, WentRequest(forget=forget), WentView, then)

    def ask_about_claude(self) -> None:
        """How it stands with it, after another look for a key that was missing. Everybody who shows
        that hears the answer."""

        self._engine.say(MessageType.REQUEST_CLAUDE, {})

    def ask(
        self, about: MessageType, asked: BaseModel, shape: type[M],
        then: Callable[[M | NoAnswer], object],
    ) -> None:
        """Ask for somebody who wants the answer alone. ``then`` is always called, and once: with
        the answer, or with why there is none."""

        def answered(said: dict[str, Any] | NoAnswer) -> None:
            then(said if isinstance(said, NoAnswer) else _understood(shape, said) or NoAnswer.FAILED)

        self._ask(about, asked.model_dump(mode="json"), answered)

    # -- the line -----------------------------------------------------------

    def _ask(self, about: MessageType, asked: Mapping[str, Any], then: Then) -> None:
        name = self._name()
        self._asked[name] = then
        if not self._engine.say(about, asked, name=name):
            del self._asked[name]
            then(NoAnswer.GONE)

    def _name(self) -> str:
        return f"{_OURS}{next(self._numbers)}"

    def _say(
        self, about: MessageType, what: BaseModel, *, name: str | None = None, answers: str | None = None
    ) -> bool:
        return self._engine.say(about, what.model_dump(mode="json"), name=name, answers=answers)


def _read(shape: type[M], take: Callable[[M], BaseModel | None]) -> Take:
    def read(said: dict[str, Any]) -> BaseModel | None:
        what = _understood(shape, said)
        return None if what is None else take(what)

    return read


def _understood(shape: type[M], said: Mapping[str, Any]) -> M | None:
    """``None`` if it makes no sense, and then that is written down."""

    try:
        return shape.model_validate(said)
    except ValidationError as error:
        note(f"a {shape.__name__}", error)
        return None


def _number(news: object) -> int:
    """Where a document stands in the order of its kind. What is no document has none."""

    number: int = getattr(news, "rev", 0)
    return number


def _regret(said: dict[str, Any]) -> None:
    """Something that nobody waits for could not be done. Whoever has pressed for it finds out
    because nothing has changed."""

    logger.warning("Cortex could not do something: %s", said.get("detail"))


def _nobody_breathes(asked: BreathingScreen) -> BreathingDone:
    return BreathingDone(elapsed_seconds=0, completed=False)


__all__ = ["Latest", "News", "NoAnswer", "Presenter"]
