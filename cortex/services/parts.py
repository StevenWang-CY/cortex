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
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from countermand.coordinator import State

from cortex import __version__
from cortex.application.clock import Clock, utc_datetime
from cortex.libs.config.settings import CortexConfig, LLMConfig
from cortex.libs.logging import write_more
from cortex.libs.ports.clients import BROWSERS, EDITORS
from cortex.libs.ports.mac import Mac
from cortex.libs.ports.spending import MICROS
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.realtime import BreathingScreen, StoreHealth
from cortex.libs.schemas.session_report import BreakRecord
from cortex.libs.schemas.settings import MOST_AN_HOUR
from cortex.libs.schemas.views import RequestView, SuggestionView, WentView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.link import shared_json
from cortex.link.driver import Shut, Told
from cortex.link.outcome import LeftOff
from cortex.link.service import Ended, LinkService
from cortex.link.vault import Secrets
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.services.asking import Asking
from cortex.services.claude import Claude
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.context_engine import Attempts, Programs
from cortex.services.context_engine import Told as ToldByPrograms
from cortex.services.diagnostics import Diagnostics
from cortex.services.eval.helpfulness import BREAK, Helpfulness, Outcome
from cortex.services.eval.study import RandomisedStudy
from cortex.services.following import (
    AboutFocus,
    FocusPage,
    Following,
    Glances,
    LastOnIt,
    Names,
    Onward,
    Pages,
    Places,
    Silent,
    SpokenPage,
    WhyNot,
)
from cortex.services.handoff import Handoff
from cortex.services.intervention_engine.transaction import InterventionTransactionCoordinator
from cortex.services.keeping.day import Day
from cortex.services.keeping.forgetting import Forgetting
from cortex.services.keeping.goals import Goals
from cortex.services.keeping.local_time import this_mac
from cortex.services.keeping.presence import Presence
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.rows import Rows
from cortex.services.keeping.session_files import SessionFiles
from cortex.services.keeping.sessions import Ending, Sessions
from cortex.services.keeping.settings import Settings, claude_as_chosen
from cortex.services.keeping.spending import FILE as OLD_COSTS
from cortex.services.keeping.spending import spent_before_the_update
from cortex.services.keeping.today import HERE, Today
from cortex.services.llm_engine import LLMClient, create_llm_client
from cortex.services.llm_engine.client import TRANSPORT_READY
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.request import costs_at_most
from cortex.services.llm_engine.standing import OTHERS_CAN_SEE, PAUSED, Ahead
from cortex.services.looking import Looking, MakeEyes
from cortex.services.macs import Macs
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour, day_of
from cortex.services.presentation.request import tell_ahead, tell_went, withheld
from cortex.services.presentation.words import Calendar, count, listed, sentences
from cortex.services.reception import Owners, Reception, Requests
from cortex.services.sharing import OnAllMacs, Sharing
from cortex.services.suggesting.breaks import BREATHING, TEN_MINUTES, Breaks
from cortex.services.suggesting.card import Card, Suggestion
from cortex.services.suggesting.gate import Gate
from cortex.services.suggesting.messenger import Messenger
from cortex.services.suggesting.moment import Moment
from cortex.services.suggesting.reasons import take_over_kinds
from cortex.services.suggesting.suggestions import Suggestions
from cortex.services.suggesting.writer import ClaudeWriter
from cortex.services.surroundings import Surroundings
from cortex.storage.database import SQLiteDatabase, StorageError
from cortex.storage.estimate_store import EstimateStore
from cortex.storage.key_value_store import LASTING, Firmly, SQLiteKeyValueStore
from cortex.storage.maintenance import Erased, StorageMaintenance
from cortex.storage.went_store import WentStore
from cortex.storage.whole_copy import WholeCopy

logger = logging.getLogger(__name__)

_LINE = "line"
"""Under this name it is noted that the days from before the line were taken over. An erasing
does not reach it, so what somebody has erased does not come back with the next start."""
_OLD_PAUSE = "quiet_mode_history.json"
_CLAUDE = {"claude", "claude_terms", "claude_through", "bedrock_region"}
"""Whoever asks Claude is another one after a change of these."""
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
class Agreements:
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
    chosen another way. ``names`` stand for what somebody was with, wherever that is kept."""

    # These are spoken of before they are there.
    sharing: Sharing
    macs: Macs
    handoff: Handoff
    reception: Reception

    def __init__(
        self,
        config: CortexConfig,
        clock: Clock,
        *,
        home: Home,
        names: Names,
        desk: Agreements,
        server: WebSocketServer,
        senses: Senses,
        quit: Callable[[], None],
        spawn: Spawn,
        study: MakeStudy = _no_study,
        planner: Callable[..., LLMClient] = create_llm_client,
        calendar: Callable[[], Calendar] = this_mac,
        secrets: Secrets | None = None,
    ) -> None:
        self._config = config
        self._clock = clock
        self._calendar = calendar
        self.names = names
        self._desk = desk
        self._home = home
        self._server = server
        self._spawn = spawn
        self._ending = False
        self.presence = Presence(clock, senses.mac)
        self._surroundings = surroundings = Surroundings(
            senses.mac, clock, self.presence.since_hands
        )

        self._lasting = lasting = SQLiteKeyValueStore(
            home.database, key_prefix=LASTING, clock=clock
        )
        learned = SQLiteKeyValueStore(home.database, clock=clock)
        self.settings = Settings(lasting, config, self._settings_changed, self._settings_kept)
        self.link = LinkService(
            home.database, clock, hear=self._hear_from_the_others,
            changed=self._link_changed, idle=self._idle,
            paused=lambda: self.quiet.paused, enabled=config.link.enabled, app=__version__,
            secrets=secrets,
        )  # fmt: skip
        self.spending = self.link
        self.quiet = Quiet(
            lasting, clock, calendar, self._quiet_changed, stop=self._stop_at_once,
            was_over=lambda moment: self.today.was_over(moment), idle=self.presence.idle,
            all_macs=OnAllMacs(self.link), older=home.settings / _OLD_PAUSE,
        )  # fmt: skip
        self.went = WentStore(home.database, clock)
        self.claude = Claude(
            self._claude_as_chosen, clock, self.spending, spawn, build=planner, book=self.went,
            ahead=Ahead(lambda: self.settings.now.claude_ahead, self._in_the_way_of_claude),
        )  # fmt: skip
        self.writer = ClaudeWriter(lambda: self.claude.client, clock)
        self.goals = Goals(learned, clock, self._day_began, self._goal_changed)
        self.day = Day(
            learned, clock, calendar, idle=lambda: surroundings.is_there(self._idle()),
            paused=lambda: self.quiet.paused, changed=self._day_changed,
            stayed=lambda start, end: self.sharing.stayed(start, end),
        )  # fmt: skip
        self._archive = SessionFiles(
            home.storage / "sessions", home.database, most_mb=config.storage.max_total_size_mb
        )
        self.sessions = Sessions(
            self._archive, clock, calendar,
            stay=lambda: self.day.stay, goal=lambda: self.goals.title,
            over=lambda report: self.sharing.session_over(report),
        )  # fmt: skip
        self.rows = Rows(lambda: self.forgetting.since, lambda: self.goals.title)
        self.attempts = Attempts(clock)
        self.programs = Programs(server, self.presence.in_front, clock)
        self.moment = Moment(clock)
        places = Places(clock, self.rows.known)
        silent = Silent(clock, began=self._day_began, could_say=self.programs.could_say)
        self.following = Following(
            clock, rows=EstimateStore(home.database), names=names, places=places,
            words=self.programs, silent=silent, in_front=self.presence.in_front,
            goal=lambda: self.goals.title, calling=surroundings.on_a_call,
            paused=lambda: self.quiet.paused,
            wanted=lambda: self.settings.now.keyboard_and_mouse and not self._ending,
        )  # fmt: skip
        self.onward = Onward(
            learned, clock, calendar, places=places,
            goal=lambda: self.goals.title, pieces=self.following.pieces,
            piece=lambda: self.following.piece, began=self._day_began,
            worked=lambda: self.today.worked(),
            why_not=self._why_not,
        )  # fmt: skip
        self.last_on_it = LastOnIt(
            self.sessions.between, self.following.asides, calendar, spawn=spawn,
            changed=lambda: self.today.changed(),
        )
        self.diagnostics = Diagnostics(clock, server, self._how_the_store_is)
        self.forgetting = Forgetting(
            Firmly(lasting), clock, server, spawn, note=self.diagnostics.note
        )
        eyes = senses.eyes(
            clock, lambda: self.quiet.paused, surroundings.listens,
            lambda: self.settings.now.camera,
        )  # fmt: skip
        self.looking = Looking(
            eyes, clock,
            paused=lambda: self.quiet.paused, note=self.diagnostics.note, spawn=spawn,
        )  # fmt: skip
        self.glances = Glances(
            clock, self.looking, began=self._day_began,
            wanted=lambda: self.settings.now.look_if_there and not self.quiet.paused,
            chosen=lambda: self.settings.now.camera,
            worth_it=lambda: self.following.waits,
            plays=senses.mac.something_plays, is_there=self.following.seen,
            has_left=self.following.has_left, spawn=spawn,
        )  # fmt: skip

        self.messenger = Messenger(
            desk.coordinator, server, self.programs.used, lambda name: self.card.heard(name)
        )
        self.card = Card(
            clock=clock, calendar=calendar, clients=server, desk=desk.coordinator,
            hands=self.messenger,
            consent=desk.policy, helpfulness=desk.helpfulness, diary=self,
            only_shown=lambda: self.settings.now.execution_mode == "suggest_only",
            not_now=self.quiet.not_now, rest=self.rest,
            no_break=lambda: self.breaks.turned_down(), breathe=self.breathe,
            has_screen=lambda: self.reception.has_window(), watched=surroundings.watched,
            idle=self._idle, may_ask=self._may_ask_claude, ask=self._ask_claude,
            say=self._say_suggestion,
        )  # fmt: skip
        self.asking = Asking(
            clock, self.claude, self.spending, self.card, context=self._told,
            watched=surroundings.watched, spawn=spawn, say=self._say_request,
        )  # fmt: skip
        self.study = study(
            self.in_front_of_them, lambda: self.sessions.name or f"boot:{clock.boot_id}"
        )
        self.sharing = Sharing(
            self.link, clock, lasting,
            settings=self.settings, quiet=self.quiet, goals=self.goals, day=self.day,
            sessions=self.sessions, consent=desk.consent, app=__version__,
            chosen=lambda: self.reception.tell_settings(),
            step_back=self.card.step_back, withdrawn=self.card.nudge,
            erase_before=self._erase_before, changed=self._link_changed,
            note=self.diagnostics.note,
        )  # fmt: skip
        self.macs = Macs(
            self.link, self.sharing, clock, calendar, settings=lambda: self.settings.now,
            say=lambda macs: self.reception.tell_macs(macs), spawn=spawn,
        )  # fmt: skip
        self.handoff = Handoff(
            self.link, self.sharing, server, self.onward, self.rows, clock,
            idle=self.presence.idle, used=self.programs.used,
            came=lambda: self.day.stay[0] if self.day.stay else None,
            so_far=self.day.tell_so_far, why_not=self._why_not,
            changed=lambda: self.today.changed(), spawn=spawn,
        )  # fmt: skip
        self.today = Today(
            clock, calendar, day=self.day, goals=self.goals, quiet=self.quiet,
            measured=self.following.of, before=self.last_on_it.of, onward=self.handoff,
            watched=surroundings.watched, onlookers=self._onlookers,
            beside=lambda: self.asking.stands_there,
            say=lambda day: self.reception.tell_day(day),
            elsewhere=self.macs.elsewhere,
        )  # fmt: skip
        self.breaks = Breaks(
            learned, clock, line=self.today, here=HERE.id,
            chosen=lambda: self.settings.now, hard=self._said_that_it_is_hard,
            was_taken=self._break_was_taken,
        )  # fmt: skip
        gate = Gate(
            clock, quiet=self.quiet, spending=self.spending, spoke=self.today.since_spoke,
            surroundings=surroundings,
        )  # fmt: skip
        self.suggestions = Suggestions(
            clock=clock, calendar=calendar, wanted=self._suggestions_wanted,
            off=lambda: self.settings.now.reasons_off, idle=self._idle, hands=surroundings.hands,
            watches=lambda: self.following.aside and senses.mac.something_plays(),
            goal=lambda: self.goals.title, programs=self.programs, attempt=self.attempts.at,
            following=self.following, moment=self.moment, gate=gate, card=self.card,
            consent=desk.policy, spoken=desk.helpfulness, breaks=self.breaks, looked=self._looked,
            writer=self.writer, study=self.study,
        )  # fmt: skip
        focus = FocusPage(
            clock, calendar, following=self.following, silent=silent, began=self._day_began,
            worked=self.today.worked, look=self.glances.told, other_macs=lambda: self.link.belongs,
            watched=surroundings.watched, chosen=lambda: self.settings.now,
        )  # fmt: skip
        spoken = SpokenPage(
            clock, calendar, spoken=desk.helpfulness,
            watched=surroundings.watched, chosen=lambda: self.settings.now,
        )  # fmt: skip
        self.pages = Pages(
            clock,
            {
                "focus": (MessageType.FOCUS_VIEW, focus.view),
                "interruptions": (MessageType.SPOKEN_VIEW, spoken.view),
            },
            self.glances.look_up,
        )
        about_focus = AboutFocus(
            server, following=self.following, spoken=desk.helpfulness, breaks=self.breaks,
            pages=self.pages, today=self.today,
        )  # fmt: skip
        self.reception = Reception(
            server, clock,
            Owners(
                settings=self.settings, consent=desk.consent, quiet=self.quiet,
                goals=self.goals, spending=self.spending, today=self.today, rows=self.rows,
                onward=self.onward, sessions=self.sessions, attempts=self.attempts,
                programs=self.programs, following=self.following, moment=self.moment,
                about_focus=about_focus,
                forgetting=self.forgetting, card=self.card, messenger=self.messenger,
                looking=self.looking, diagnostics=self.diagnostics, asking=self.asking,
                link=self.link, macs=self.macs, handoff=self.handoff,
            ),
            Requests(
                quit=quit, use_new_key=self.claude.use_new_key,
                key_answer=lambda: self.claude.key_answer,
                model=lambda: self.claude.config.model_default, claude=self.claude.state,
                one_more_fits=self._one_more_fits, what_went=self._what_went, notes=self._notes,
            ),
            spawn,
        )  # fmt: skip

        # Consent that was withdrawn a moment ago still has something taken back.
        home.maintenance.before_erasing("consent", desk.coordinator.close_what_is_over)
        erased = home.maintenance.when_erased
        erased("interventions", desk.coordinator.forget)
        erased("consent", desk.consent.forget)
        erased("sessions", self.sessions.forget, before=self.sessions.forget_before)
        erased("derived", self.day.forget, before=self.day.forget_before)
        erased("derived", self.goals.forget, before=self.goals.forget_before)
        for owner in (
            self.rows, desk.helpfulness, self.breaks, self.onward,
        ):  # fmt: skip
            erased("derived", owner.forget)
        erased("derived", self.following.erased, before=self.following.forget_before)
        # The rows themselves go with the rest. Nobody has another copy of them.
        erased("derived", nullcontext, before=self.went.forget)
        erased("derived", self._forget_the_moment)
        for let_go in (
            self.forgetting.tidy, desk.helpfulness.tidy, self.onward.tidy, self.link.tidy,
            self._forget_old_times,
        ):  # fmt: skip
            home.maintenance.when_old(let_go)
        home.database.unwritten.changed = self._room_changed
        home.copy.first(self._write_down_so_far)
        home.copy.also("linked_macs", self._what_the_macs_know)

    # -- beginning and end -------------------------------------------------

    async def load(self) -> None:
        """Take up what was written down, before anybody is spoken to or measured."""

        await self.following.load()
        await self.settings.load()
        await take_over_kinds(self._desk.consent, self.settings)
        self._settings_changed(frozenset(type(self.settings.now).model_fields))
        self._settings_kept()
        await self.quiet.load()
        if not await self.link.load():
            await self._take_over_costs()
        await self.sharing.load()
        await self.forgetting.load()
        await self.goals.load()
        await self.day.load()
        await self._take_over_days()
        await self.sessions.load()
        await self.breaks.load()
        await self.onward.load()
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

    async def _take_over_costs(self) -> None:
        """Once after an update: versions up to 0.6 added up the cost of a day in a file."""

        ledger = self._home.settings / OLD_COSTS
        if micros := spent_before_the_update(ledger, self._clock.unix_ms()):
            await self.link.take_over(micros)
        # Nobody reads it any more. If somebody has locked it, it stays.
        with suppress(OSError):
            ledger.unlink()

    def loops(self) -> dict[str, Loop]:
        """What goes on for as long as Cortex runs."""

        loops: dict[str, Loop] = {
            "quiet": self.quiet.run,
            "today": self.today.run,
            "sessions": self.sessions.run,
            "card": self.card.run,
            "suggestions": self.suggestions.run,
            "sharing": self.sharing.run,
            "handoff": self.handoff.run,
            "pages": self.pages.run,
            "diagnostics": self.diagnostics.run,
            "unwritten": self._home.database.unwritten.run,
        }
        return loops if self.study is None else {**loops, "study": self.study.run}

    def wind_down(self) -> None:
        """From now on nothing new begins, and nobody can agree to anything any more."""

        self._ending = True
        self._desk.coordinator.set_execution_mode("suggest_only")

    async def undo_what_is_open(self, within: float) -> None:
        """Take back what nobody would see through any more, once nothing new can begin.

        A program has so many seconds to answer. Whatever it does not answer is asked of it
        again after the next start.
        """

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
        await self.onward.keep()

    async def write_down(self) -> None:
        """What is not on the disk yet."""

        await self._home.database.unwritten.try_again()
        await self.claude.close()
        await self.sessions.close()
        await self.day.close()
        await self.onward.keep()
        await self.following.close()
        await self.sharing.close()

    async def say_goodbye(self) -> None:
        """To the other Macs: this one gives back what it may do alone."""

        await self.macs.close()
        await self.link.close()

    # -- erasing on several Macs -------------------------------------------

    async def erase_everything(self, everywhere: bool) -> Erased:
        """Here and in the programs, and on the other Macs too if that is wanted. Raises as
        :meth:`StorageMaintenance.erase` does, and then nobody else has been told anything."""

        async with self.sharing.holds_still():
            erased = await self._home.maintenance.erase({"all"})
            await self.handoff.forget()
            said = await self._forget_with_the_others(everywhere)
        whole = erased.vacuumed and await self._home.maintenance.write_anew()
        stays = (*erased.may_stay, *said, *await self.forgetting.everything())
        return Erased(erased.counts, whole, stays)

    async def _forget_with_the_others(self, everywhere: bool) -> tuple[str, ...]:
        if not self.link.belongs:
            await self.link.forget_the_past()
            return ()
        away = [mac.name for mac in self.link.status().macs[1:] if not mac.connected]
        try:
            if everywhere:
                await self.sharing.erase_everywhere()
                late = f"{listed(away)} {'erases' if len(away) == 1 else 'erase'} it as soon as"
                return (f"{late} {'it is' if len(away) == 1 else 'they are'} back.",) if away else ()
            # What they have told this Mac goes with the link, and what it has told them stays there.
            await self.link.leave()
            await self.link.forget_the_past()
        except (Shut, StorageError) as error:
            logger.warning("The other Macs were not told: %s", type(error).__name__)
            return ("Your other Macs could not be told. Erase it there, too.",)
        return ("This Mac is not linked any more. The others keep what they had from it.",)

    async def _erase_before(self, moment: int) -> None:
        """Somebody had everything erased on all their Macs at that moment."""

        await self._home.maintenance.erase_before(moment)
        await self.handoff.forget()
        await self.forgetting.everything(before=moment)

    def _what_the_macs_know(self) -> object | None:
        """For the copy of everything."""

        known = self.link.known()
        if not known:
            return None
        return {
            "what": "What your linked Macs have told each other, by the name that each has there",
            "this_mac": self.link.mac, "relay": self.link.relay,
            "known": shared_json.to_json(known),
        }  # fmt: skip

    @asynccontextmanager
    async def _forget_the_moment(self) -> AsyncIterator[None]:
        """Nothing more goes to Claude of what is erased now. Once everything else is gone, what was
        only remembered goes too."""

        self._nothing_unread()
        yield
        self._nothing_unread()
        self.suggestions.forget()
        self.glances.forget()
        self.programs.pause()
        self.attempts.forget()
        self.last_on_it.forget()
        self.asking.forget()
        self.claude.forget()
        self.looking.forget()
        self.diagnostics.forget()

    async def _forget_old_times(self) -> None:
        """What the estimate knows of a day goes together with the day."""

        kept, calendar = self._config.storage.session_retention_days, self._calendar()
        first = day_of(self._clock.unix_ms(), calendar) - timedelta(days=kept)
        await self.following.estimate.forget(0, at_hour(first, NIGHT_ENDS, calendar))

    async def _goes_on(self, suggestion: str) -> bool:
        """Somebody who is there has still to take it back."""

        known = await self._desk.coordinator.get_transaction(suggestion)
        if known is None or known.stage is not State.RESTORING or known.active_restore is None:
            return False
        there = {client.id for client in self._server.connected()}
        return any(b.owner_client_instance_id in there for b in known.active_restore.actions)

    # -- who hears of what -------------------------------------------------

    def _settings_changed(self, names: frozenset[str]) -> None:
        """Whoever goes by them does so from now on, before they are on the disk."""

        now = self.settings.now
        self.link.set_limits(
            an_hour=min(now.suggestions_an_hour or MOST_AN_HOUR, MOST_AN_HOUR),
            micros=None if now.dollars_a_day is None else round(now.dollars_a_day * MICROS),
        )
        if not self._ending:
            self._desk.coordinator.set_execution_mode(now.execution_mode)
        if "verbose" in names:
            write_more(now.verbose)
        if names & _CLAUDE:
            self.asking.forget()
            self.claude.choose()
        if names & {*_CLAUDE, "claude_ahead"}:
            self._nothing_unread()
        shown = self.card.current
        if ("suggestions" in names and not now.suggestions) or (
            "reasons_off" in names and shown is not None and shown.rule in now.reasons_off
        ):
            self._spawn(self.card.withdraw("switched off"), "cortex-withdraw")
        if names & {"look_if_there", "camera"} and now.look_if_there:
            self._spawn(self.glances.switched_on(), "cortex-glance")
        self.following.changed()

    def _settings_kept(self) -> None:
        """Now nobody can read, here or at another Mac, what a crash could still undo. The quiet
        hours stand on the day as soon as they hold, so they wait for this too."""

        self.quiet.set_week(self.settings.now.quiet_hours)
        self.sharing.look()
        self.today.changed()
        self.macs.changed()
        self.card.nudge()
        self.pages.tell()

    def _nothing_unread(self) -> None:
        """What goes to Claude without having been read has to stay now, and what came back of it is
        thrown away."""

        self.claude.break_off()
        self.writer.forget()

    async def _hear_from_the_others(self, news: Told | Ended) -> None:
        await self.sharing.hear(news)
        if isinstance(news, LeftOff):
            self.handoff.look_soon()

    def _link_changed(self) -> None:
        self.macs.changed()
        self.today.changed()

    def _stop_at_once(self) -> None:
        """There is a pause. It may not be on the disk yet, and nobody has read of it, but from now
        on nothing is measured, and nothing goes to Claude that nobody has read. One that cannot
        stop keeps no other from it."""

        for stop in (
            self.looking.pause, self._nothing_unread, self.programs.pause, self.attempts.forget,
            self.following.changed,
        ):  # fmt: skip
            try:
                stop()
            except Exception:
                logger.exception("Something does not stop for a pause")
        self._spawn(self._put_away("paused"), "cortex-withdraw")

    def _quiet_changed(self) -> None:
        self.today.changed()
        self.following.changed()
        self.pages.tell()

    async def _put_away(self, why: str) -> None:
        """The card first, and then what Claude would get about it. A card whose request is gone
        comes back to whoever has read that."""

        try:
            await self.card.withdraw(why)
        finally:
            self.asking.forget()

    def _onlookers(self) -> None:
        """Others have begun to look at this screen, or do not any more."""

        self.card.nudge()
        self.pages.tell()
        self.asking.look_again()

    async def _looked(self) -> None:
        """What else goes by the looks at somebody who is there."""

        if self.onward.saw():
            await self.onward.keep()
        if (idle := self.presence.idle()) is not None:
            self.glances.look(idle)

    def _day_changed(self) -> None:
        self.today.changed()
        self.sessions.changed()

    def _room_changed(self) -> None:
        """Something could not be written down, or everything is by now. Whoever shows a choice
        says for how long it holds."""

        self.today.changed()
        self._spawn(self.reception.tell_settings(), "cortex-settings")

    def _goal_changed(self) -> None:
        self.today.changed()
        self.sessions.changed()
        self.sharing.look()

    # -- answers to questions of the parts ---------------------------------

    def _day_began(self) -> int:
        return self.today.began

    def _claude_as_chosen(self) -> LLMConfig:
        return claude_as_chosen(self.settings.now, self._config.llm)

    def _in_the_way_of_claude(self) -> str:
        """Why nothing may go to Claude at this moment that nobody has read."""

        if self.quiet.paused:
            return PAUSED
        return OTHERS_CAN_SEE if self._surroundings.watched() else ""

    def _one_more_fits(self) -> bool:
        return self.spending.fits(costs_at_most(self.claude.config)).may

    def _idle(self) -> float | None:
        """Seconds since somebody was known to be at this Mac."""

        return self.glances.idle(self.presence.idle())

    async def _told(self) -> ToldByPrograms | None:
        """What editors and browsers have in front of them now, or nothing while Cortex is
        paused."""

        return None if self.quiet.paused else await self.programs.everything(self.goals.title)

    async def in_front_of_them(self) -> TaskContext | None:
        told = await self._told()
        return None if told is None else told.context

    def what_was_noticed(self) -> Facts | None:
        """What is on the card now, for whoever wants to ask Claude about it."""

        return None if self.card.current is None else _facts_of(self.card.current)

    def _may_ask_claude(self, suggestion: Suggestion) -> bool:
        """Somebody can be shown what Claude would get about it, and can send that. If Claude was
        asked about it already, nothing else would come of it."""

        return (
            self.claude.client.transport_state == TRANSPORT_READY
            and not self.writer.has_asked(suggestion.rule, suggestion.about)
            and self.reception.has_window()
            and self._one_more_fits()
        )

    def _ask_claude(self, suggestion: Suggestion) -> None:
        facts = _facts_of(suggestion)
        if facts is not None:
            self.asking.about(suggestion.id, facts, self.settings.now.claude_kinds)

    def _notes(self) -> dict[str, str]:
        given = self.settings.now.claude_ahead
        if given is None:
            return {}
        return {"claude_ahead": tell_ahead(given, self._clock.unix_ms(), self._calendar())}

    async def _what_went(self, forget: bool) -> WentView:
        if forget:
            # What waits for its second attempt would go without standing there.
            self._nothing_unread()
            await self.went.forget()
        if self._surroundings.watched():
            return withheld()
        return tell_went(await self.went.of_the_week(), self._clock.unix_ms(), self._calendar())

    def _said_that_it_is_hard(self) -> int | None:
        word = self.following.their_word()
        return None if word is None else word.at_ms

    def _suggestions_wanted(self) -> bool:
        return self.settings.now.suggestions and not self.quiet.paused and not self._ending

    def _how_the_store_is(self) -> StoreHealth:
        return StoreHealth(
            degraded=self._home.database.last_error is not None or not self.settings.written,
            set_aside=self._desk.coordinator.set_aside,
        )

    def _why_not(self) -> WhyNot:
        """If a press could not open something, its row says why."""

        shows = "Cortex only shows things" if self.settings.now.execution_mode == "suggest_only" else None
        return WhyNot(
            page=shows if self._server.connected(*BROWSERS) else "No browser is connected",
            file=shows if self._server.connected(*EDITORS) else "No editor is connected",
        )

    # -- the diary of the card ---------------------------------------------

    async def suggested(self, suggestion: str, title: str) -> None:
        self.day.spoke()
        await self.day.keep(now=True)
        self.sessions.suggested(suggestion, title)
        self.diagnostics.note("Cortex has suggested something.")

    def became(self, suggestion: str, ending: Ending) -> None:
        self.sessions.became(suggestion, ending)
        if ending.over and ending.outcome and (what := _CAME_OF_IT.get(ending.outcome)):
            self.diagnostics.note(what)

    async def break_offered(self, *, asked_for: bool) -> None:
        self.day.spoke()
        await self.day.keep(now=True)
        if asked_for:
            # It has taken nothing from the limit, so the other Macs have not heard of it.
            self.sharing.spoke()
        self.sessions.break_offered()
        self.diagnostics.note("Cortex has offered a break.")

    # -- a break -----------------------------------------------------------

    async def rest(self) -> None:
        """They take ten minutes. It is quiet meanwhile, on every Mac of theirs."""

        await self.quiet.hold("quiet", TEN_MINUTES)
        await self.breaks.agreed()

    async def _break_was_taken(self) -> None:
        """Whoever has had one need not read any more that it is time for one."""

        await self.card.rested()
        await self._desk.helpfulness.taken_up(BREAK)

    async def breathe(self) -> None:
        """Open the breathing screen, and note for how long it was open."""

        began = utc_datetime(self._clock)
        done = await self.reception.breathe(BreathingScreen(duration_seconds=BREATHING))
        if done.elapsed_seconds > 0:
            self.sessions.break_taken(
                BreakRecord(
                    started_at=began, duration_seconds=done.elapsed_seconds, completed=done.completed
                )
            )
            await self.breaks.breathed(done.elapsed_seconds)

    def _say_suggestion(self, view: SuggestionView) -> None:
        self._server.say(MessageType.SUGGESTION_VIEW.value, view.model_dump(mode="json"))

    def _say_request(self, view: RequestView) -> None:
        """From now on it is looked after more often who sees it, or not any more."""

        self._server.say(MessageType.REQUEST_VIEW.value, view.model_dump(mode="json"), "desktop")
        self.today.look_now()


def _facts_of(suggestion: Suggestion) -> Facts | None:
    """What a rule has noticed, in the words that are on the card. They are not known any more if
    Cortex was started again since."""

    plan = suggestion.plan
    if plan is None:
        return None
    reasons = sentences(plan.causal_explanation)
    return Facts(plan.headline, plan.situation_summary, reasons, suggestion.rule)


__all__ = ["Agreements", "Home", "Parts", "Senses"]
