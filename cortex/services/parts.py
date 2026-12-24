"""Everybody who keeps something, says something or listens, joined together.

Each of them is a module of its own that knows none of the others. Here it is written down
who hears of what: a pause reaches the camera, the card and the drawing of the day, and a
switch in the settings whoever goes by it. The daemon itself only starts all of this, and
ends it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from countermand.coordinator import State

from cortex.application.clock import Clock
from cortex.libs.config.settings import CortexConfig
from cortex.libs.logging import write_more
from cortex.libs.ports.estimate import Estimate, NoEstimate
from cortex.libs.ports.mac import Mac
from cortex.libs.ports.spending import MICROS
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.realtime import StoreHealth
from cortex.libs.schemas.settings import MOST_AN_HOUR
from cortex.libs.schemas.views import PickUp, SuggestionView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.services.claude import Claude
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.context_engine import Attempts, Programs
from cortex.services.diagnostics import Diagnostics
from cortex.services.eval.helpfulness import Helpfulness, Outcome
from cortex.services.eval.study import RandomisedStudy
from cortex.services.intervention_engine.transaction import InterventionTransactionCoordinator
from cortex.services.keeping.day import Day
from cortex.services.keeping.forgetting import Forgetting
from cortex.services.keeping.goals import FILE as GOALS
from cortex.services.keeping.goals import Goals
from cortex.services.keeping.local_time import this_mac
from cortex.services.keeping.presence import Presence
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.rows import Rows
from cortex.services.keeping.session_files import SessionFiles
from cortex.services.keeping.sessions import Ending, Sessions
from cortex.services.keeping.settings import Settings, into_config
from cortex.services.keeping.spending import OneMac
from cortex.services.keeping.today import Today
from cortex.services.llm_engine import LLMClient, create_llm_client
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.request import one_more_fits
from cortex.services.looking import Looking, MakeEyes
from cortex.services.presentation.words import Calendar, count
from cortex.services.reception import Owners, Reception, Requests
from cortex.services.suggesting.breaks import Breaks, take_a_break
from cortex.services.suggesting.card import Card
from cortex.services.suggesting.gate import Gate, MacSurroundings
from cortex.services.suggesting.messenger import Messenger
from cortex.services.suggesting.suggestions import Suggestions
from cortex.services.suggesting.writer import ClaudeWriter
from cortex.storage.database import SQLiteDatabase, StorageError
from cortex.storage.key_value_store import Firmly, SQLiteKeyValueStore
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.whole_copy import WholeCopy

logger = logging.getLogger(__name__)

LASTING = "lasting"
"""The namespace for what outlives a request to erase what Cortex has learned: settings, a
pause, what was used of the limits, and that the programs have to forget as well."""
_LINE = "line"
"""Under this name it is noted that the days from before the line were taken over. An erasing
does not reach it, so what somebody has erased does not come back with the next start."""
_OLD_PAUSE = "quiet_mode_history.json"
_OLD_COSTS = "cost_ledger.json"
_CLAUDE = {"claude", "claude_terms", "claude_through"}
_CAME_OF_IT: dict[Outcome, str] = {
    "undone": "Something that was agreed to was taken back.",
    "failed": "Something that was agreed to could not be done.",
}

Spawn = Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]]
"""Runs something beside everything else. It ends with the daemon at the latest."""
Loop = Callable[[], Coroutine[Any, Any, object]]
Context = Callable[[], Awaitable[TaskContext | None]]
"""What somebody has in front of them now, or nothing while Cortex is paused."""
MakeStudy = Callable[[Context, Callable[[], str]], RandomisedStudy | None]
"""Gets that, and the name of the session that goes on. ``None`` in ordinary use."""


@dataclass(frozen=True, slots=True)
class Desk:
    """Who writes down what was offered, agreed to and taken back, and what may be offered."""

    coordinator: InterventionTransactionCoordinator
    consent: ConsentLadder
    policy: ConsentPolicy
    helpfulness: Helpfulness


@dataclass(frozen=True, slots=True)
class Home:
    """Where everything is written down."""

    database: SQLiteDatabase
    maintenance: StorageMaintenance
    copy: WholeCopy
    storage: Path
    settings: Path


@dataclass(frozen=True, slots=True)
class Senses:
    """All there is to be told by this Mac. Nobody listens to it: it is asked."""

    mac: Mac
    eyes: MakeEyes
    """Makes the camera."""


def _no_study(context: Context, session: Callable[[], str]) -> None:
    return None


class Parts:
    """``quit`` ends Cortex, and ``planner`` makes whoever asks Claude, each time somebody has
    chosen another way."""

    def __init__(
        self,
        config: CortexConfig,
        clock: Clock,
        *,
        home: Home,
        desk: Desk,
        server: WebSocketServer,
        senses: Senses,
        quit: Callable[[], None],
        spawn: Spawn,
        study: MakeStudy = _no_study,
        planner: Callable[..., LLMClient] = create_llm_client,
        estimate: Estimate | None = None,
        calendar: Callable[[], Calendar] = this_mac,
    ) -> None:
        self._config = config
        self._clock = clock
        self._desk = desk
        self._home = home
        self._server = server
        self._spawn = spawn
        self._ending = False
        self.estimate = estimate or NoEstimate()
        self.presence = Presence(clock, senses.mac)
        surroundings = MacSurroundings(senses.mac, self.presence.since_hands)

        self._lasting = lasting = SQLiteKeyValueStore(
            home.database, key_prefix=LASTING, clock=clock
        )
        learned = SQLiteKeyValueStore(home.database, clock=clock)
        self.settings = Settings(lasting, config, self._settings_changed)
        self.quiet = Quiet(
            lasting, clock, calendar, self._quiet_changed, older=home.settings / _OLD_PAUSE
        )
        self.spending = OneMac(lasting, clock, older=home.settings / _OLD_COSTS)
        self.claude = Claude(config.llm, clock, self.spending, spawn, build=planner)
        self.goals = Goals(home.settings / GOALS, clock, calendar, self._goal_changed)
        self.day = Day(
            learned, clock, calendar, idle=self.presence.idle,
            paused=lambda: self.quiet.paused, changed=self._day_changed,
            keep_days=config.storage.session_retention_days,
        )  # fmt: skip
        self._archive = SessionFiles(
            home.storage / "sessions", home.database, most_mb=config.storage.max_total_size_mb
        )
        self.sessions = Sessions(
            self._archive, clock, calendar,
            stay=lambda: self.day.stay, goal=lambda: self.goals.title,
        )  # fmt: skip
        self.rows = Rows(lambda: self.forgetting.since)
        self.attempts = Attempts(clock)
        self.programs = Programs(server, self.presence.in_front, clock)
        self.diagnostics = Diagnostics(clock, server, self._how_the_store_is)
        self.forgetting = Forgetting(
            Firmly(lasting), clock, server, spawn, note=self.diagnostics.note
        )
        self.looking = Looking(
            senses.eyes(clock, lambda: self.quiet.paused, surroundings.on_a_call), clock,
            paused=lambda: self.quiet.paused, note=self.diagnostics.note, spawn=spawn,
        )  # fmt: skip

        self.messenger = Messenger(
            desk.coordinator, server, self.programs.used, lambda name: self.card.heard(name)
        )
        self.card = Card(
            clock=clock, clients=server, desk=desk.coordinator, hands=self.messenger,
            consent=desk.policy, helpfulness=desk.helpfulness, diary=self,
            only_shown=lambda: self.settings.now.execution_mode == "suggest_only",
            not_now=self.quiet.not_now, breathe=self.breathe,
            has_screen=lambda: self.reception.has_window(), watched=surroundings.watched,
            say=self._say_suggestion,
        )  # fmt: skip
        gate = Gate(
            clock, config.intervention, quiet=self.quiet, spending=self.spending,
            estimate=self.estimate, surroundings=surroundings,
        )  # fmt: skip
        self.study = study(
            self.in_front_of_them, lambda: self.sessions.name or f"boot:{clock.boot_id}"
        )
        self.suggestions = Suggestions(
            clock=clock, wanted=self._suggestions_wanted, idle=self.presence.idle,
            goal=lambda: self.goals.title, programs=self.programs, attempt=self.attempts.at,
            gate=gate, card=self.card, consent=desk.policy, breaks=Breaks(config.intervention),
            writer=ClaudeWriter(lambda: self.claude.client), study=self.study,
        )  # fmt: skip
        self.today = Today(
            clock, calendar, day=self.day, goals=self.goals, quiet=self.quiet,
            rows=self._rows, watched=surroundings.watched, onlookers=self.card.nudge,
            say=lambda day: self.reception.tell_day(day),
        )  # fmt: skip
        self.reception = Reception(
            server, clock,
            Owners(
                settings=self.settings, consent=desk.consent, quiet=self.quiet,
                goals=self.goals, spending=self.spending, today=self.today, rows=self.rows,
                sessions=self.sessions, attempts=self.attempts, programs=self.programs,
                forgetting=self.forgetting, card=self.card, messenger=self.messenger,
                looking=self.looking, diagnostics=self.diagnostics,
            ),
            Requests(
                quit=quit, use_new_key=self.claude.use_new_key,
                model=lambda: config.llm.model_default, claude=self.claude.state,
                one_more_fits=lambda: one_more_fits(self.spending.spent(), config.llm),
            ),
            spawn,
        )  # fmt: skip

        # Consent that was withdrawn a moment ago still has something taken back.
        home.maintenance.before_erasing("consent", desk.coordinator.close_what_is_over)
        erased = home.maintenance.when_erased
        erased("interventions", desk.coordinator.forget)
        erased("consent", desk.consent.forget)
        erased("sessions", self.sessions.forget)
        for owner in (self.day, self.goals, self.rows, desk.helpfulness):
            erased("derived", owner.forget)
        erased("derived", self._forget_the_moment)
        home.copy.first(self._write_down_so_far)

    # -- beginning and end -------------------------------------------------

    async def load(self) -> None:
        """Take up what was written down, before anybody is spoken to or measured."""

        await self.settings.load()
        self._settings_changed(frozenset(type(self.settings.now).model_fields))
        await self.quiet.load()
        await self.spending.load()
        await self.forgetting.load()
        await self.day.load()
        await self._take_over_days()
        await self.sessions.load()
        if self.study is not None:
            await self.study.start()
        await self._desk.coordinator.begin_again()
        await self.card.recover()
        self.diagnostics.note("Cortex has begun.")
        if damaged := self._desk.coordinator.set_aside:
            self.diagnostics.note(
                f"{count(damaged, 'suggestion').capitalize()} from earlier could not be read, and"
                f" {'is' if damaged == 1 else 'are'} left aside."
            )

    async def _take_over_days(self) -> None:
        """Once after an update: versions up to 0.6 have kept sessions, and drew no days."""

        if await self._lasting.get_json(_LINE) is not None:
            return
        try:
            await self.day.take_over(await self._archive.before_the_line())
            await self._lasting.set_json(_LINE, {"since": self._clock.unix_ms()})
        except StorageError as error:
            logger.warning("The days from before the update come with the next start: %s", error)

    def loops(self) -> dict[str, Loop]:
        """What goes on for as long as Cortex runs."""

        loops: dict[str, Loop] = {
            "quiet": self.quiet.run,
            "today": self.today.run,
            "sessions": self.sessions.run,
            "card": self.card.run,
            "suggestions": self.suggestions.run,
            "diagnostics": self.diagnostics.run,
        }
        return loops if self.study is None else {**loops, "study": self.study.run}

    def wind_down(self) -> None:
        """From now on nothing new begins, and nobody can agree to anything any more."""

        self._ending = True
        self._desk.coordinator.set_execution_mode("suggest_only")

    async def undo_what_is_open(self, within: float) -> None:
        """Take back what nobody would see through any more.

        A program has so many seconds to answer. Whatever it does not answer is asked of it
        again after the next start.
        """

        self.wind_down()
        await self.card.close()
        undos = await self._desk.coordinator.stop()
        await self.messenger.tell_all()
        await self.card.look_again()
        try:
            async with asyncio.timeout(within):
                while [u for u in undos if await self._goes_on(u.intervention_id)]:
                    await asyncio.sleep(0.05)
        except TimeoutError:
            logger.warning("Not everything was taken back before the end. It is asked for again")
        await self.card.look_again()

    async def _write_down_so_far(self) -> None:
        """What else would be on the disk in a few minutes."""

        self.sessions.look()
        await self.sessions.keep()
        await self.day.keep(now=True)

    async def write_down(self) -> None:
        """What is not on the disk yet."""

        await self.claude.close()
        await self.sessions.close()
        await self.day.close()

    @asynccontextmanager
    async def _forget_the_moment(self) -> AsyncIterator[None]:
        """Once everything else is erased, what was only remembered goes too."""

        yield
        self.programs.pause()
        self.attempts.forget()
        self.claude.forget()
        self.looking.forget()
        self.diagnostics.forget()

    async def _goes_on(self, suggestion: str) -> bool:
        """Somebody who is there has still to take it back."""

        known = await self._desk.coordinator.get_transaction(suggestion)
        if known is None or known.stage is not State.RESTORING or known.active_restore is None:
            return False
        there = {client.id for client in self._server.connected()}
        return any(b.owner_client_instance_id in there for b in known.active_restore.actions)

    # -- who hears of what -------------------------------------------------

    def _settings_changed(self, names: frozenset[str]) -> None:
        now = self.settings.now
        into_config(now, self._config)
        self.spending.set_limits(
            an_hour=min(now.suggestions_an_hour or MOST_AN_HOUR, MOST_AN_HOUR),
            micros=None if now.dollars_a_day is None else round(now.dollars_a_day * MICROS),
        )
        if not self._ending:
            self._desk.coordinator.set_execution_mode(now.execution_mode)
        if "verbose" in names:
            write_more(now.verbose)
        if "quiet_hours" in names:
            self.quiet.set_week(now.quiet_hours)
        if names & _CLAUDE:
            self.claude.choose()
        if "suggestions" in names and not now.suggestions:
            self._spawn(self.card.withdraw("switched off"), "cortex-withdraw")
        self.today.changed()
        self.card.nudge()

    def _quiet_changed(self) -> None:
        self.today.changed()
        if self.quiet.paused:
            self.looking.pause()
            self.programs.pause()
            self.attempts.forget()
            self._spawn(self.card.withdraw("paused"), "cortex-withdraw")

    def _day_changed(self) -> None:
        self.today.changed()
        self.sessions.changed()

    def _goal_changed(self) -> None:
        self.today.changed()
        self.sessions.changed()

    # -- answers to questions of the parts ---------------------------------

    async def in_front_of_them(self) -> TaskContext | None:
        """What editors and browsers have in front of them now, or nothing while Cortex is
        paused."""

        return None if self.quiet.paused else await self.programs.everything(self.goals.title)

    def what_was_noticed(self) -> Facts | None:
        """What is on the card now, for whoever wants to ask Claude about it."""

        current = self.card.current
        if current is None or current.plan is None:
            return None
        plan = current.plan
        return Facts(plan.headline, plan.situation_summary, (plan.causal_explanation,))

    def _suggestions_wanted(self) -> bool:
        return self.settings.now.suggestions and not self.quiet.paused and not self._ending

    def _how_the_store_is(self) -> StoreHealth:
        return StoreHealth(
            degraded=self._home.database.last_error is not None or not self.settings.written,
            set_aside=self._desk.coordinator.set_aside,
        )

    def _rows(self, now: int) -> tuple[PickUp, ...]:
        """The pages to go on with. If a press could not open one, the row says why."""

        why_not = None
        if not self._server.connected("chrome", "edge"):
            why_not = "No browser is connected"
        elif not self._desk.policy.allows("open_url"):
            why_not = "Opening pages is switched off"
        elif self.settings.now.execution_mode == "suggest_only":
            why_not = "Cortex only shows things"
        return self.rows.shown(now, why_not=why_not)

    # -- the diary of the card ---------------------------------------------

    def suggested(self, suggestion: str, title: str) -> None:
        self.day.spoke()
        self.sessions.suggested(suggestion, title)
        self.diagnostics.note("Cortex has suggested something.")

    def became(self, suggestion: str, ending: Ending) -> None:
        self.sessions.became(suggestion, ending)
        if ending.over and ending.outcome and (what := _CAME_OF_IT.get(ending.outcome)):
            self.diagnostics.note(what)

    def break_offered(self) -> None:
        self.day.spoke()
        self.sessions.break_offered()
        self.diagnostics.note("Cortex has offered a break.")

    # -- a break -----------------------------------------------------------

    async def breathe(self) -> None:
        """Open the breathing screen, and note that there was a break."""

        record = await take_a_break(self.reception.breathe, self._clock)
        if record is not None:
            self.sessions.break_taken(record)

    def _say_suggestion(self, view: SuggestionView) -> None:
        self._server.say(MessageType.SUGGESTION_VIEW.value, view.model_dump(mode="json"))


__all__ = ["Desk", "Home", "Parts", "Senses"]
