"""What Cortex says, for whoever draws it, and what somebody has pressed, for Cortex.

Every letter that the daemon has for a desktop stands in one table, with whom it goes to. Of a
document that says how something stands the last one is kept, so that a window which is built
later can show it at once. Nothing else is kept here, and nothing is decided.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from itertools import count
from typing import Any, Generic, TypeVar

from pydantic import BaseModel
from PySide6.QtCore import QObject

from cortex.apps.desktop_shell.app.engine import Engine, Standing
from cortex.libs.schemas.realtime import (
    Breath,
    BreathingDone,
    BreathingScreen,
    CameraAct,
    Connected,
    CostResponse,
    DaysRequest,
    LookView,
    MacNews,
    PageName,
    PageWatch,
    SessionsReply,
    SessionsRequest,
    StateUpdatePayload,
    StateWatch,
    TestProviderResult,
)
from cortex.libs.schemas.views import (
    DaysView,
    DayView,
    FindingAct,
    FocusView,
    MacsView,
    PauseAct,
    PickUpAct,
    SaidAct,
    SpeakAct,
    SpokenView,
    SuggestionAct,
    SuggestionView,
)
from cortex.libs.schemas.ws_message import GoalSet
from cortex.libs.schemas.ws_message_types import MessageType

logger = logging.getLogger(__name__)

T = TypeVar("T")
M = TypeVar("M", bound=BaseModel)
Take = Callable[[dict[str, Any]], BaseModel | None]
"""Takes a letter. What it returns answers the question that was in it."""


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
            hear(news)


class Latest(News[T]):
    """The same for what says how something stands: whoever comes later hears the last one."""

    def __init__(self, now: T | None = None) -> None:
        super().__init__()
        self.now = now

    def follow(self, hear: Callable[[T], object]) -> Callable[[], None]:
        end = super().follow(hear)
        if self.now is not None:
            hear(self.now)
        return end

    def tell(self, news: T) -> None:
        self.now = news
        super().tell(news)


class Presenter(QObject):
    """One for the whole app. It does not know which windows there are."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self._engine = engine
        self._numbers = count(1)
        self._asked: dict[str, Callable[[dict[str, Any]], object]] = {}
        """Questions of our own that have no answer yet."""

        self.standing: Latest[Standing] = Latest(engine.now)
        self.settings: News[Mapping[str, Any]] = News()
        """A ``SettingsReport``. The store of the settings remembers it."""
        self.day: Latest[DayView] = Latest()
        self.suggestion: Latest[SuggestionView] = Latest()
        self.macs: Latest[MacsView] = Latest()
        self.company: Latest[Connected] = Latest()
        self.look: Latest[LookView] = Latest()
        self.focus: Latest[FocusView] = Latest()
        """The page "Focus and strain", for as long as :meth:`watch_page` says that it is seen."""
        self.spoken: Latest[SpokenView] = Latest()
        """What the page "Interruptions" has besides the settings, on the same terms."""
        self.breath: News[Breath] = News()
        self.health: News[StateUpdatePayload] = News()
        self.days: News[DaysView] = News()
        self.sessions: News[SessionsReply] = News()
        self.spent: News[CostResponse] = News()
        self.readiness: News[TestProviderResult] = News()
        self.called: News[str] = News()
        """Somebody wants the window. The name of a page of Settings, or nothing."""
        self.breathe: Callable[[BreathingScreen], BreathingDone] = _nobody_breathes

        self.letters: Mapping[MessageType, Take] = {
            MessageType.SETTINGS_SYNC: self.settings.tell,
            MessageType.DAY_VIEW: _read(DayView, self.day.tell),
            MessageType.SUGGESTION_VIEW: _read(SuggestionView, self.suggestion.tell),
            MessageType.MACS_VIEW: _read(MacsView, self.macs.tell),
            MessageType.CONNECTED: _read(Connected, self.company.tell),
            MessageType.LOOK_VIEW: _read(LookView, self.look.tell),
            MessageType.FOCUS_VIEW: _read(FocusView, self.focus.tell),
            MessageType.SPOKEN_VIEW: _read(SpokenView, self.spoken.tell),
            MessageType.BREATH: _read(Breath, self.breath.tell),
            MessageType.STATE_UPDATE: _read(StateUpdatePayload, self.health.tell),
            MessageType.DAYS_VIEW: _read(DaysView, self.days.tell),
            MessageType.SESSIONS: _read(SessionsReply, self.sessions.tell),
            MessageType.COST_RESPONSE: _read(CostResponse, self.spent.tell),
            MessageType.TEST_PROVIDER_RESULT: _read(TestProviderResult, self.readiness.tell),
            MessageType.RAISE_DASHBOARD: lambda said: self.called.tell(str(said.get("target") or "")),
            MessageType.BREATHING_SCREEN: _read(BreathingScreen, lambda asked: self.breathe(asked)),
        }
        engine.stands.connect(self._stand)
        engine.heard.connect(self._hear)

    # -- what Cortex says ---------------------------------------------------

    def _stand(self, now: Standing) -> None:
        if now.running != "running":
            # What it has said is about another time, and it counts its documents anew.
            self.day.now = self.suggestion.now = self.company.now = self.look.now = None
            self.focus.now = self.spoken.now = self.macs.now = None
            for asked in [*self._asked.values()]:
                asked({})
            self._asked.clear()
        self.standing.tell(now)

    def _hear(self, about: str, said: dict[str, Any], question: str | None) -> None:
        asked = self._asked.pop(question, None) if question else None
        if asked is not None:
            asked(said)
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

    def act_on_finding(self, act: FindingAct) -> None:
        self._say(MessageType.FINDING_ACT, act)

    def speak_again(self, reason: str) -> None:
        """About what Cortex has fallen silent: the ``reason`` of a ``Silence``."""

        self._say(MessageType.SPEAK_ACT, SpeakAct(reason=reason))

    def forget_focus(self, then: Callable[[bool], object]) -> None:
        """Everything that is known of focus and strain on this Mac. ``then`` hears whether it is
        gone."""

        self._ask(MessageType.FORGET_FOCUS, {}, lambda said: then(said.get("forgotten") is True))

    # -- what is asked ------------------------------------------------------

    def ask_for_days(self, before: str = "") -> None:
        self._say(MessageType.REQUEST_DAYS, DaysRequest(before=before or None))

    def ask_for_sessions(self, day: str) -> None:
        self._say(MessageType.REQUEST_SESSIONS, SessionsRequest(day=day))

    def ask_what_was_spent(self) -> None:
        self._engine.say(MessageType.COST_REQUEST, {})

    def ask_whether_ready(self, through: str) -> None:
        self._engine.say(MessageType.TEST_PROVIDER, {"provider": through})

    def ask(
        self, about: MessageType, asked: BaseModel, shape: type[M], then: Callable[[M | None], object]
    ) -> None:
        """Ask for somebody who wants the answer alone. It is ``None`` if there was none, and
        always comes: Cortex answers everything, and once it is gone, nothing any more."""

        self._ask(
            about, asked.model_dump(mode="json"),
            lambda said: then(shape.model_validate(said) if said else None),
        )  # fmt: skip

    # -- the line -----------------------------------------------------------

    def _ask(
        self, about: MessageType, asked: Mapping[str, Any], then: Callable[[dict[str, Any]], object]
    ) -> None:
        """``then`` gets the answer, or nothing if there is none."""

        name = self._name()
        self._asked[name] = then
        if not self._engine.say(about, asked, name=name):
            del self._asked[name]
            then({})

    def _name(self) -> str:
        return f"desktop_{next(self._numbers)}"

    def _say(
        self, about: MessageType, what: BaseModel, *, name: str | None = None, answers: str | None = None
    ) -> bool:
        return self._engine.say(about, what.model_dump(mode="json"), name=name, answers=answers)


def _read(shape: type[M], take: Callable[[M], BaseModel | None]) -> Take:
    return lambda said: take(shape.model_validate(said))


def _nobody_breathes(asked: BreathingScreen) -> BreathingDone:
    return BreathingDone(elapsed_seconds=0, completed=False)


__all__ = ["Latest", "News", "Presenter"]
