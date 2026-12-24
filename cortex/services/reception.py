"""What Cortex says to whoever connects, and who here takes what they say.

Everybody who keeps something has a module of their own and knows no socket. Here they are
joined to the clients: a press goes to whoever it concerns, and a change goes to everybody
who draws it. Nothing is decided in here.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel

from cortex.application.clock import Clock
from cortex.libs.auth import verify_token
from cortex.libs.llm.wire import KeyAnswer
from cortex.libs.ports.clients import BROWSERS, EDITORS, Client, Kind, called
from cortex.libs.ports.spending import MICROS, Spending
from cortex.libs.schemas.context import InFront, StepOver
from cortex.libs.schemas.realtime import (
    BreathingDone,
    BreathingScreen,
    CameraAct,
    Connected,
    CostResponse,
    DaysRequest,
    MacNews,
    PageWatch,
    Program,
    SessionsReply,
    SessionsRequest,
    StateWatch,
    TestProviderRequest,
    TestProviderResult,
    WentRequest,
)
from cortex.libs.schemas.settings import SettingsAct, SettingsReport
from cortex.libs.schemas.views import (
    DaysView,
    DayView,
    MacsView,
    PauseAct,
    PickUpAct,
    SuggestionAct,
    WentView,
)
from cortex.libs.schemas.ws_message import GoalSet, SettingsSync
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.link.service import LinkService
from cortex.services.api_gateway.letters import Anything, Letter, Table
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.services.asking import Asking
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.context_engine import Attempts, Programs
from cortex.services.diagnostics import Diagnostics
from cortex.services.following import AboutFocus, Following, Onward
from cortex.services.handoff import Handoff
from cortex.services.keeping.forgetting import Forgetting
from cortex.services.keeping.goals import Goals
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.rows import Rows
from cortex.services.keeping.sessions import Sessions
from cortex.services.keeping.settings import Settings
from cortex.services.keeping.today import Today
from cortex.services.looking import Looking
from cortex.services.macs import Macs
from cortex.services.presentation.request import why_over
from cortex.services.suggesting.card import Card
from cortex.services.suggesting.messenger import Messenger
from cortex.services.suggesting.moment import Moment

logger = logging.getLogger(__name__)

_OVER = 30.0
"""Seconds after its time in which the breathing screen is surely closed."""
_NOT_KEPT = "What you choose now holds only until Cortex is started again: it cannot be written down"
_TOO_LATE = "The example was no longer there. Read another one"


class ShutdownRequest(BaseModel):
    auth_token: str


@dataclass(frozen=True, slots=True)
class Owners:
    """Everybody who keeps something that a client may ask for or change."""

    settings: Settings
    consent: ConsentLadder
    quiet: Quiet
    goals: Goals
    spending: Spending
    today: Today
    rows: Rows
    onward: Onward
    sessions: Sessions
    attempts: Attempts
    programs: Programs
    following: Following
    moment: Moment
    about_focus: AboutFocus
    forgetting: Forgetting
    card: Card
    messenger: Messenger
    looking: Looking
    diagnostics: Diagnostics
    asking: Asking
    link: LinkService
    macs: Macs
    handoff: Handoff


@dataclass(frozen=True, slots=True)
class Requests:
    """What a client may ask the daemon itself for."""

    quit: Callable[[], None]
    use_new_key: Callable[[], Awaitable[KeyAnswer]]
    key_answer: Callable[[], KeyAnswer | None]
    """What was said last to the key that is there."""
    model: Callable[[], str]
    """Which Claude is asked."""
    claude: Callable[[], Awaitable[str]]
    """``ready`` if it could be asked now, or in a word why not."""
    one_more_fits: Callable[[], bool]
    """Whether another request to it can be paid."""
    notes: Callable[[], dict[str, str]]
    """What there is to say about settings that hold, by their names."""
    what_went: Callable[[bool], Awaitable[WentView]]
    """What went to it in the last seven days. ``True`` erases that first."""


class Reception:
    def __init__(
        self,
        server: WebSocketServer,
        clock: Clock,
        owners: Owners,
        requests: Requests,
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
    ) -> None:
        self._server = server
        self._clock = clock
        self._has = owners
        self._ask = requests
        self._spawn = spawn
        self._about_a_key: asyncio.Task[object] | None = None
        self._there: dict[Client, Program] = {}
        """The browsers and editors that are connected, as far as the desktop has been told."""
        server.bind(self._table(), arrived=self.greet, gone=self._gone)

    def _table(self) -> Table:
        """Who may say what, and what a question is answered with."""

        desktop: tuple[Kind, ...] = ("desktop",)
        return {
            MessageType.SHUTDOWN: Letter(ShutdownRequest, self._quit),
            MessageType.SUGGESTION_ACT: Letter(SuggestionAct, self._suggestion),
            MessageType.PAUSE_ACT: Letter(PauseAct, self._pause),
            MessageType.PICK_UP_ACT: Letter(PickUpAct, self._pick_up),
            MessageType.GOAL_SET: Letter(GoalSet, self._goal),
            MessageType.INTERVENTION_RECEIPT: Letter(
                Anything, self._receipt, BROWSERS + EDITORS
            ),
            MessageType.ACTIVITY_SYNC: Letter(Anything, self._pages, BROWSERS),
            MessageType.LEETCODE_CONTEXT_UPDATE: Letter(Anything, self._attempt, BROWSERS),
            MessageType.IN_FRONT: Letter(InFront, self._in_front, BROWSERS + EDITORS),
            MessageType.STEP: Letter(StepOver, self._step, EDITORS),
            MessageType.SETTINGS_SYNC: Letter(SettingsAct, self._settings, desktop),
            MessageType.REQUEST_DAYS: Letter(
                DaysRequest, self._days, desktop, MessageType.DAYS_VIEW
            ),
            MessageType.REQUEST_SESSIONS: Letter(
                SessionsRequest, self._sessions, desktop, MessageType.SESSIONS
            ),
            MessageType.REQUEST_WENT: Letter(
                WentRequest, self._what_went, desktop, MessageType.WENT_VIEW
            ),
            MessageType.COST_REQUEST: Letter(
                Anything, self._cost, desktop, MessageType.COST_RESPONSE
            ),
            MessageType.TEST_PROVIDER: Letter(
                TestProviderRequest, self._provider, desktop, MessageType.TEST_PROVIDER_RESULT
            ),
            MessageType.CAMERA_ACT: Letter(CameraAct, self._camera, desktop),
            MessageType.STATE_WATCH: Letter(StateWatch, self._watch, desktop),
            MessageType.MAC_NEWS: Letter(
                MacNews, self._mac_news, desktop, MessageType.MAC_NEWS
            ),
            MessageType.PAGE_WATCH: Letter(
                PageWatch, self._page, (*desktop, *BROWSERS, *EDITORS)
            ),
            **self._has.about_focus.table(),
        }

    # -- coming and going --------------------------------------------------

    async def greet(self, client: Client) -> None:
        """Somebody has said who they are, for the first time or again.

        Settings come first, because they say what may be done at all. Then everything
        this client draws, and every undo that has waited for just this one. What it still
        has to erase comes last, or it would not know any more how to undo that.
        """

        client.say(MessageType.SETTINGS_SYNC.value, await self._how_settings_are(client))
        self._tell_day_to(client)
        if client.kind != "desktop":
            await self._has.messenger.tell(client, just_connected=True)
        await self._has.card.greet(client)
        if client.kind == "desktop":
            self._tell_company_to(client)
            self._tell_macs(client, self._has.macs.greet())
            for view in self._has.asking.documents():
                client.say(MessageType.REQUEST_VIEW.value, view.model_dump(mode="json"))
        self._changed_company()
        if client.kind != "desktop":
            await self._has.forgetting.came(client)

    def _gone(self, client: Client) -> None:
        """Whatever it has asked for that ends with it ends now."""

        self._has.programs.gone(client)
        self._has.looking.gone(client)
        self._has.diagnostics.gone(client)
        if client.kind == "desktop" and not self.has_window():
            # Nobody can read a request without a window, and nobody can send what they cannot read.
            self._has.asking.forget()
        self._has.about_focus.gone(client)
        self._has.today.gone(client)
        self._changed_company()

    def _changed_company(self) -> None:
        """What can be done depends on which programs are there, and is drawn like that."""

        self._has.today.changed()
        self._has.card.nudge()
        before, self._there = self._there, {
            client: Program.model_validate({"kind": client.kind, "name": client.program})
            for client in self._server.connected(*BROWSERS, *EDITORS)
        }
        if before == self._there:
            return
        self._has.handoff.look_soon()
        for client in before.keys() - self._there.keys():
            self._has.diagnostics.note(f"{called(client.kind, client.program)} has left.")
        for client in self._there.keys() - before.keys():
            self._has.diagnostics.note(f"{called(client.kind, client.program)} has connected.")
        for window in self._server.connected("desktop"):
            self._tell_company_to(window)

    def _tell_company_to(self, window: Client) -> None:
        there = {(program.kind, program.name): program for program in self._there.values()}
        company = Connected(programs=[there[key] for key in sorted(there)])
        window.say(MessageType.CONNECTED.value, company.model_dump(mode="json"))

    def tell_day(self, day: DayView) -> None:
        self._server.say(MessageType.DAY_VIEW.value, day.model_dump(mode="json"))

    def _tell_day_to(self, client: Client) -> None:
        client.say(MessageType.DAY_VIEW.value, self._has.today.view().model_dump(mode="json"))

    def tell_macs(self, macs: MacsView) -> None:
        for window in self._server.connected("desktop"):
            self._tell_macs(window, macs)

    @staticmethod
    def _tell_macs(window: Client, macs: MacsView) -> None:
        window.say(MessageType.MACS_VIEW.value, macs.model_dump(mode="json"))

    # -- presses -----------------------------------------------------------

    async def _suggestion(self, client: Client, act: SuggestionAct) -> None:
        await self._has.card.press(act, client)

    async def _pause(self, client: Client, act: PauseAct) -> None:
        await self._has.quiet.press(act)

    async def _pick_up(self, client: Client, act: PickUpAct) -> None:
        if act.tomorrow:
            # Nothing is opened now. The button that was pressed waits for a day that says so.
            await self._has.onward.tomorrow(act.ids)
            self._has.today.changed()
            self._tell_day_to(client)
        elif steps := await self._has.handoff.take(act.ids):
            await self._has.card.pick_up(steps, act.request_id, client)
            self._has.today.changed()
        else:
            # It is another row by now, and nobody has agreed to that one. The button that
            # was pressed still waits for something.
            self._tell_day_to(client)

    async def _goal(self, client: Client, goal: GoalSet) -> None:
        await self._has.goals.set(goal.title)

    async def _quit(self, client: Client, request: ShutdownRequest) -> None:
        if verify_token(request.auth_token):
            self._ask.quit()
        else:
            logger.warning("%s wanted Cortex to quit without the key", client.kind)

    # -- what programs report ----------------------------------------------

    async def _receipt(self, client: Client, said: Anything) -> None:
        await self._has.messenger.hear(client, said.said)

    async def _pages(self, client: Client, said: Anything) -> None:
        if not self._has.quiet.paused and self._has.rows.hear(said.said.get("activities")):
            self._has.today.changed()

    async def _attempt(self, client: Client, said: Anything) -> None:
        if not self._has.quiet.paused and self._has.attempts.hear(said.said):
            self._has.moment.step()

    async def _in_front(self, client: Client, front: InFront) -> None:
        self._has.today.look_now()
        if not self._has.quiet.paused and client.open:
            self._has.programs.hear(client, front)
            self._has.following.front()

    async def _step(self, client: Client, step: StepOver) -> None:
        if not self._has.quiet.paused:
            self._has.moment.step(failed=step.what == "failed")

    # -- settings ----------------------------------------------------------

    async def _settings(self, client: Client, act: SettingsAct) -> None:
        if act.older is not None:
            await self._has.settings.take_over(act.older)
        refused = await self._has.settings.change(act.change) if act.change else {}
        if act.go_ahead is not None:
            standing = await self._has.asking.agree(act.go_ahead)
            refused |= (
                {"claude_ahead": _TOO_LATE} if standing is None
                else await self._has.settings.go_ahead(standing)
            )  # fmt: skip
        await self.tell_settings(refused)
        if act.new_key:
            if self._about_a_key is not None:
                # What is said to the one before concerns nobody any more.
                self._about_a_key.cancel()
            through = self._has.settings.now.claude_through
            self._about_a_key = self._spawn(self._does_it_work(client, through), "cortex-claude-key")

    async def _does_it_work(self, client: Client, provider: str) -> None:
        """Tell whoever has given a key what the ``provider`` says to it. That takes some seconds,
        and a press on Pause does not wait for it."""

        said = await self._ask.use_new_key()
        answer = await self._could_be_asked(provider, said)
        client.say(MessageType.TEST_PROVIDER_RESULT.value, answer.model_dump(mode="json"))

    async def tell_settings(self, refused: Mapping[str, str] | None = None) -> None:
        """Everybody hears how the settings are now, each as much as concerns them."""

        for client in self._server.connected():
            client.say(
                MessageType.SETTINGS_SYNC.value, await self._how_settings_are(client, refused)
            )

    async def _how_settings_are(
        self, client: Client, refused: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        now, consent = self._has.settings.now, self._has.consent
        concerns_all = SettingsSync(
            execution_mode=now.execution_mode,
            minimum_consent_revision=await consent.minimum_consent_revision(),
            new_tab_page=now.new_tab_page,
        )
        if client.kind != "desktop":
            return concerns_all.model_dump(mode="json")
        troubles = {} if self._has.settings.written else {"settings": _NOT_KEPT}
        if (over := self._has.settings.over) is not None:
            troubles["claude_ahead"] = why_over(over.why, over.was_for, over.instead)
        return SettingsReport(
            **concerns_all.model_dump(),
            settings=now,
            nothing_chosen=self._has.settings.nothing_chosen,
            refused=dict(refused or {}),
            troubles=troubles,
            notes=self._ask.notes(),
        ).model_dump(mode="json")

    # -- questions ---------------------------------------------------------

    async def _days(self, client: Client, request: DaysRequest) -> DaysView:
        return await self._has.today.past(request.before)

    async def _sessions(self, client: Client, request: SessionsRequest) -> SessionsReply:
        if self._has.today.watched():
            # What somebody worked on is not for others. The window asks again when they are gone.
            return SessionsReply(day=request.day, withheld=True)
        try:
            day = date.fromisoformat(request.day)
            found = await self._has.sessions.of(day)
        except Exception as error:
            logger.exception("The sessions of a day could not be read")
            return SessionsReply(day=request.day, error=type(error).__name__)
        return SessionsReply(
            day=request.day, sessions=list(found.reports), unreadable=found.unreadable,
            elsewhere=self._has.macs.goals_of(day),
        )  # fmt: skip

    async def _cost(self, client: Client, said: Anything) -> CostResponse:
        spent = self._has.spending.spent()
        return CostResponse(
            spent_usd=spent.micros / MICROS,
            limit_usd=None if spent.limit is None else spent.limit / MICROS,
            one_more_fits=self._ask.one_more_fits(),
            provider=self._has.settings.now.claude_through,
            model=self._ask.model(),
        )

    async def _what_went(self, client: Client, asked: WentRequest) -> WentView:
        return await self._ask.what_went(asked.forget)

    async def _provider(
        self, client: Client, request: TestProviderRequest
    ) -> TestProviderResult:
        return await self._could_be_asked(request.provider)

    async def _could_be_asked(
        self, provider: str, key: KeyAnswer | None = None
    ) -> TestProviderResult:
        state = await self._ask.claude()
        if provider != self._has.settings.now.claude_through:
            state = "another provider is chosen"
        elif key is None:
            key = self._ask.key_answer()
        ok = state == "ready"
        return TestProviderResult(provider=provider, ok=ok, error=None if ok else state, key=key)

    # -- the camera, and Diagnostics ----------------------------------------

    async def _camera(self, client: Client, act: CameraAct) -> None:
        await self._has.looking.press(client, act)

    async def _page(self, client: Client, watch: PageWatch) -> None:
        if watch.page in ("today", "days", "went"):
            self._has.today.watch(client, watch.page, on=watch.on)
        elif client.kind == "desktop":
            self._has.about_focus.watch(client, watch)

    async def _watch(self, client: Client, watch: StateWatch) -> None:
        self._has.diagnostics.watch(client, on=watch.on)

    async def _mac_news(self, client: Client, news: MacNews) -> MacNews:
        """The answer goes out once what had to be done for it is done."""

        match news.what:
            case "falls asleep":
                await self._has.handoff.tell_before_sleep()
                await self._has.link.falls_asleep()
            case "is awake":
                self._has.link.is_awake()
            case "clock was set":
                self._has.link.look_now()
        return news

    # -- what is asked of the clients --------------------------------------

    def has_window(self) -> bool:
        """The desktop app is there."""

        return bool(self._server.connected("desktop"))

    async def breathe(self, screen: BreathingScreen) -> BreathingDone:
        """Open the breathing screen, and come back when it is closed."""

        for window in self._server.connected("desktop"):
            answer = await window.ask(
                MessageType.BREATHING_SCREEN.value, screen.model_dump(mode="json"),
                within=screen.duration_seconds + _OVER,
            )  # fmt: skip
            if answer:
                return BreathingDone.model_validate(dict(answer))
        return BreathingDone(elapsed_seconds=0, completed=False)


__all__ = ["Owners", "Reception", "Requests"]
