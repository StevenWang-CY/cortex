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
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from countermand.coordinator import State

from cortex import __version__
from cortex.application.clock import Clock, utc_datetime
from cortex.libs.config.settings import CortexConfig
from cortex.libs.logging import write_more
from cortex.libs.ports.clients import BROWSERS, EDITORS
from cortex.libs.ports.mac import Mac
from cortex.libs.ports.spending import MICROS
from cortex.libs.schemas.context import EditorContext, TaskContext
from cortex.libs.schemas.realtime import BreathingScreen, Face, StoreHealth
from cortex.libs.schemas.session_report import BreakRecord
from cortex.libs.schemas.settings import MOST_AN_HOUR
from cortex.libs.schemas.views import QuestionView, RequestView, SuggestionView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.link import shared_json
from cortex.link.driver import Told
from cortex.link.outcome import LeftOff
from cortex.link.service import Ended, LinkService
from cortex.link.vault import Secrets
from cortex.services.about_claude import AboutClaude
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.services.camera import Outline
from cortex.services.claude import Planner
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.context_engine import Attempts, Programs
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.diagnostics import Diagnostics
from cortex.services.erasing import Erasing
from cortex.services.eval.helpfulness import BREAK, Helpfulness, Outcome
from cortex.services.eval.study import RandomisedStudy
from cortex.services.following import (
    AboutFocus,
    CameraPage,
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
from cortex.services.keeping.goals import Goal, Goals
from cortex.services.keeping.local_time import this_mac
from cortex.services.keeping.presence import Presence
from cortex.services.keeping.quiet import Quiet
from cortex.services.keeping.rows import Rows
from cortex.services.keeping.session_files import SessionFiles
from cortex.services.keeping.sessions import Ending, Sessions
from cortex.services.keeping.settings import Settings
from cortex.services.keeping.today import HERE, Today
from cortex.services.keeping.updating import take_over_costs, take_over_days, take_over_reasons
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.looking import Looking, MakeEyes
from cortex.services.macs import Macs
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour, day_of
from cortex.services.presentation.words import Calendar, count
from cortex.services.reception import Owners, Reception, Requests
from cortex.services.sharing import OnAllMacs, Sharing
from cortex.services.suggesting.breaks import BREATHING, TEN_MINUTES, Breaks
from cortex.services.suggesting.card import Card
from cortex.services.suggesting.gate import Gate
from cortex.services.suggesting.messenger import Messenger
from cortex.services.suggesting.moment import Moment
from cortex.services.suggesting.suggestions import Suggestions
from cortex.services.surroundings import Surroundings
from cortex.services.watching import Halves, Learning, Question, Sight, Watching
from cortex.storage.database import SQLiteDatabase
from cortex.storage.estimate_store import EstimateStore
from cortex.storage.key_value_store import LASTING, Firmly, SQLiteKeyValueStore
from cortex.storage.maintenance import StorageMaintenance
from cortex.storage.seen_store import SeenStore
from cortex.storage.whole_copy import WholeCopy

logger = logging.getLogger(__name__)

_OLD_PAUSE = "quiet_mode_history.json"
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
        planner: Callable[..., Planner] = AnthropicPlanner,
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
        self._loaded = self._ending = False
        self.presence = Presence(clock, senses.mac)
        known = KnownPrograms(senses.mac.about)
        self._surroundings = surroundings = Surroundings(
            senses.mac, clock, known, self.presence.since_hands
        )

        self._lasting = lasting = SQLiteKeyValueStore(
            home.database, key_prefix=LASTING, clock=clock
        )
        learned = SQLiteKeyValueStore(home.database, clock=clock)
        self.settings = Settings(lasting, config, self._settings_changed, self._settings_kept)
        self.link = LinkService(
            home.database, clock, hear=self._hear_from_the_others,
            changed=self._link_changed,
            idle=lambda: self.glances.for_the_others(self.presence.idle()),
            paused=lambda: self.quiet.paused, enabled=config.link.enabled, app=__version__,
            secrets=secrets,
        )  # fmt: skip
        self.spending = self.link.limits
        self.quiet = Quiet(
            Firmly(lasting), clock, calendar, self._quiet_changed, stop=self._stop_at_once,
            was_over=lambda moment: self.today.was_over(moment), idle=self.presence.idle,
            all_macs=OnAllMacs(self.link), older=home.settings / _OLD_PAUSE,
        )  # fmt: skip
        self.goals = Goals(learned, clock, self._day_began, self._goal_changed)
        self.day = Day(
            learned, clock, calendar, idle=lambda: surroundings.is_there(self._idle()),
            paused=lambda: self.quiet.paused, changed=self._day_changed,
            stayed=lambda start, end: self.sharing.stayed(start, end), begins=self.link.begins,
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
        self.programs = Programs(server, self.presence.in_front, clock, known)
        self.moment = Moment(clock)
        places = Places(clock, self.rows.known)
        silent = Silent(
            clock, known, here=HERE.id, stays=lambda: self.today.stays(), began=self._day_began,
            could_say=self.programs.could_say,
        )  # fmt: skip
        estimated = EstimateStore(home.database)
        self.following = Following(
            clock, rows=estimated, names=names, places=places,
            known=known, words=self.programs, silent=silent, in_front=self.presence.in_front,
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
            wanted=self._may_glance, chosen=lambda: self.settings.now.camera,
            worth_it=lambda: self.following.waits and not self.link.is_elsewhere,
            plays=senses.mac.something_plays, watches=self._they_watch_something,
            is_there=self.following.seen, has_left=self.following.has_left, spawn=spawn,
        )  # fmt: skip
        self.sight = Sight(
            clock, SeenStore(home.database), hands=self.presence.idle,
            looks_away=self.following.looks_away,
        )
        self.learning = Learning(
            clock, estimated, Halves(estimated, self.sight, calendar),
            changed=lambda: self.pages.tell(),
        )
        self._something_plays = senses.mac.something_plays
        self.watching = Watching(
            clock, self.looking, wanted=self._may_watch,
            plays=self._they_may_watch_a_film, elsewhere=lambda: self.link.is_elsewhere,
            idle=self.presence.idle, saw=self.glances.saw,
            left=lambda: self.glances.saw_nobody(self.presence.idle()),
            hears=self.sight.hear, closed=self.sight.rest, note=self.diagnostics.note, spawn=spawn,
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
            idle=self._idle, may_ask=lambda: self.about_claude.may_be_asked(),
            ask=lambda suggestion, facts: self.asking.about(suggestion, facts),
            say=self._say_suggestion,
        )  # fmt: skip
        self.about_claude = about_claude = AboutClaude(
            clock, calendar, config.llm, chosen=lambda: self.settings.now, spending=self.spending,
            store=lasting, database=home.database, card=self.card,
            paused=lambda: self.quiet.paused, watched=surroundings.watched,
            editor=self._in_the_editor, fate=desk.helpfulness.fate,
            has_window=lambda: self.reception.has_window(),
            tell=lambda claude: self.reception.tell_claude(claude), say=self._say_request,
            changed=self.card.nudge, spawn=spawn, planner=planner,
        )  # fmt: skip
        self.claude, self.asking = about_claude.claude, about_claude.asking
        self.study = study(
            self.in_front_of_them, lambda: self.sessions.name or f"boot:{clock.boot_id}"
        )
        self.sharing = Sharing(
            self.link, clock, lasting,
            settings=self.settings, quiet=self.quiet, goals=self.goals, day=self.day,
            sessions=self.sessions, consent=desk.consent, app=__version__,
            chosen=lambda: self.reception.tell_settings(),
            step_back=self.card.step_back, withdrawn=self.card.nudge,
            erase_between=lambda first, until: self.erasing.between(first, until),
            changed=self._link_changed,
            note=self.diagnostics.note,
        )  # fmt: skip
        self.macs = Macs(
            self.link, self.sharing, clock, calendar, settings=lambda: self.settings.now,
            say=lambda macs: self.reception.tell_macs(macs), spawn=spawn,
        )  # fmt: skip
        self.handoff = Handoff(
            self.link, self.sharing, server, self.onward, self.rows, clock,
            idle=self.presence.idle, paused=lambda: self.quiet.paused, used=self.programs.used,
            came=lambda: self.day.stay[0] if self.day.stay else None,
            so_far=self.day.tell_so_far, why_not=self._why_not,
            changed=lambda: self.today.changed(), spawn=spawn,
        )  # fmt: skip
        self.erasing = Erasing(
            home.maintenance, self.link, self.sharing, self.forgetting, self.handoff.forget,
            Firmly(lasting), clock, edges=lambda day: self.today.edges(day), goals=self.goals,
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
            looks_hard=self._looks_hard,
            was_taken=self._break_was_taken,
        )  # fmt: skip
        gate = Gate(
            clock, quiet=self.quiet, spending=self.spending, spoke=self.today.since_spoke,
            surroundings=surroundings,
        )  # fmt: skip
        self.question = Question(
            learned, clock, wanted=self._may_ask,
            worked=lambda since: self.today.worked_since(since), began=self._day_began, gate=gate,
            busy=lambda: self.card.taken or self._they_watch_something(),
            watches=self._they_may_watch_a_film, hands=surroundings.hands, say=self._say_question,
        )  # fmt: skip
        self.suggestions = Suggestions(
            clock=clock, calendar=calendar, wanted=self._suggestions_wanted,
            off=lambda: self.settings.now.reasons_off, idle=self._idle, hands=surroundings.hands,
            watches=self._they_may_watch_a_film,
            goal=lambda: self.goals.title, programs=self.programs, attempt=self.attempts.at,
            following=self.following, moment=self.moment, gate=gate, card=self.card,
            consent=desk.policy, spoken=desk.helpfulness, breaks=self.breaks, looked=self._looked,
            writer=about_claude.writer, study=self.study,
        )  # fmt: skip
        focus = FocusPage(
            clock, calendar, following=self.following, silent=silent, began=self._day_began,
            quieted=lambda: self.today.held(), learning=self.learning,
            other_macs=lambda: self.link.belongs, watched=surroundings.watched,
            chosen=lambda: self.settings.now,
        )  # fmt: skip
        self._camera_page = CameraPage(
            clock, calendar, paused=lambda: self.quiet.paused, look=self.glances.told,
            stands=self.watching.stands, sight=self.sight, began=self._day_began,
            watched=surroundings.watched,
        )  # fmt: skip
        spoken = SpokenPage(
            clock, calendar, spoken=desk.helpfulness,
            watched=surroundings.watched, chosen=lambda: self.settings.now,
        )  # fmt: skip
        self.pages = Pages(
            clock,
            {
                "focus": (MessageType.FOCUS_VIEW, focus.view),
                "camera": (MessageType.CAMERA_VIEW, self._camera_page.view),
                "interruptions": (MessageType.SPOKEN_VIEW, spoken.view),
            },
            self.glances.look_up, self._camera_is_shown,
        )
        about_focus = AboutFocus(
            server, following=self.following, sight=self.sight, question=self.question,
            learning=self.learning, spoken=desk.helpfulness, breaks=self.breaks, pages=self.pages,
            today=self.today,
        )  # fmt: skip
        self.reception = Reception(
            server, clock,
            Owners(
                settings=self.settings, consent=desk.consent, quiet=self.quiet,
                goals=self.goals, today=self.today, rows=self.rows,
                onward=self.onward, sessions=self.sessions, attempts=self.attempts,
                programs=self.programs, following=self.following, moment=self.moment,
                about_focus=about_focus,
                forgetting=self.forgetting, card=self.card, messenger=self.messenger,
                looking=self.looking, diagnostics=self.diagnostics, asking=self.asking,
                link=self.link, macs=self.macs, handoff=self.handoff, erasing=self.erasing,
            ),
            Requests(
                quit=quit, use_new_key=self.claude.use_new_key, claude=about_claude.look_again,
                what_went=about_claude.what_went, notes=about_claude.notes,
            ),
            spawn,
        )  # fmt: skip

        # Consent that was withdrawn a moment ago still has something taken back.
        home.maintenance.before_erasing("consent", desk.coordinator.close_what_is_over)
        erased = home.maintenance.when_erased
        erased("consent", desk.consent.forget)
        erased("sessions", self.sessions.forget, between=self.sessions.forget_between)
        erased("derived", self.day.forget, between=self.day.forget_between)
        # Those of sessions that are left by then are still theirs.
        erased("derived", self.goals.forget, between=self._forget_goals_between)
        for owner in (self.rows, desk.helpfulness, self.breaks, self.onward, self.question):
            erased("derived", owner.forget, between=owner.forget_between)
        erased("derived", self.following.erased, between=self.following.forget_between)
        erased("derived", self.sight.erased, between=self.sight.forget_between)
        home.maintenance.while_erased("derived", self._learn_anew)
        # The rows themselves go with the rest. Nobody has another copy of them.
        erased("derived", nullcontext, between=about_claude.went.forget)
        home.maintenance.while_erased("interventions", desk.coordinator.forget)
        home.maintenance.while_erased("derived", self._forget_the_moment)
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
        await self.sight.load()
        await self.settings.load()
        await take_over_reasons(self._desk.consent, self.settings)
        self._settings_changed(frozenset(type(self.settings.now).model_fields))
        self._settings_kept()
        await self.claude.load()
        await self.quiet.load()
        if not await self.link.load():
            await take_over_costs(
                self.link.limits.take_over, self._home.settings, self._clock.unix_ms()
            )
        await self.sharing.load()
        await self.forgetting.load()
        await self.goals.load()
        await self.day.load()
        await take_over_days(self.day, self._archive, self._lasting, self._clock.unix_ms())
        await self.sessions.load()
        await self.breaks.load()
        await self.onward.load()
        await self.question.load()
        await self.erasing.load()
        if self.study is not None:
            await self.study.start()
        await self._desk.coordinator.begin_again()
        await self.card.recover()
        self.diagnostics.note("Cortex started.")
        if damaged := self._desk.coordinator.set_aside:
            self.diagnostics.note(
                f"{count(damaged, 'suggestion').capitalize()} from earlier could not be read, and"
                f" {'is' if damaged == 1 else 'are'} left aside."
            )
        self._loaded = True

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
        self.watching.changed()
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
        await self.sight.close()
        await self.following.close()
        await self.sharing.close()

    async def say_goodbye(self) -> None:
        """To the other Macs: this one gives back what it may do alone."""

        await self.macs.close()
        await self.link.close()

    # -- when everything is erased, or copied --------------------------------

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

    async def _forget_goals_between(self, first: int, until: int) -> None:
        """All but those that they were at on another day, too."""

        others = await self.sessions.goals() if first else ()
        await self.goals.forget_between(first, until, (Goal(title, at) for title, at in others))

    @asynccontextmanager
    async def _forget_the_moment(self, first: int, until: int) -> AsyncIterator[None]:
        """Nothing more goes to Claude of what is erased now. Once everything else is gone, what is
        only remembered goes too, whichever day it was: what is on the screen may have been there
        since then."""

        self.about_claude.nothing_unread()
        yield
        self.about_claude.nothing_unread()
        self.suggestions.forget()
        self.glances.forget()
        self.programs.pause()
        self.attempts.forget()
        self.last_on_it.forget()
        self.asking.forget()
        self.looking.forget()
        self.diagnostics.forget_between(first, until)

    @asynccontextmanager
    async def _learn_anew(self, first: int, until: int) -> AsyncIterator[None]:
        """From what is left of their answers."""

        yield
        self.learning.forget()

    async def _forget_old_times(self) -> None:
        """What the estimate knows of a day goes together with the day."""

        kept, calendar = self._config.storage.session_retention_days, self._calendar()
        first = day_of(self._clock.unix_ms(), calendar) - timedelta(days=kept)
        until = at_hour(first, NIGHT_ENDS, calendar)
        await self.following.estimate.forget(0, until)
        await self.sight.forget_before(until)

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
        self.link.limits.choose(
            an_hour=min(now.suggestions_an_hour or MOST_AN_HOUR, MOST_AN_HOUR),
            micros=None if now.dollars_a_day is None else round(now.dollars_a_day * MICROS),
        )
        if not self._ending:
            self._desk.coordinator.set_execution_mode(now.execution_mode)
        if "verbose" in names:
            write_more(now.verbose)
        self.about_claude.settings_changed(names)
        shown = self.card.current
        if ("suggestions" in names and not now.suggestions) or (
            "reasons_off" in names and shown is not None and shown.rule in now.reasons_off
        ):
            self._spawn(self.card.withdraw("switched off"), "cortex-withdraw")
        if names & {"look_at_work", "look_if_there", "camera"} and (now.look_at_work or now.look_if_there):
            self._spawn(self._it_may_look(), "cortex-glance")
        elif names & {"look_at_work", "keyboard_and_mouse"}:
            self.watching.changed()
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

    async def _hear_from_the_others(self, news: Told | Ended) -> None:
        await self.sharing.hear(news)
        if isinstance(news, LeftOff):
            self.handoff.look_soon()

    def _link_changed(self) -> None:
        self.macs.changed()
        self.today.changed()
        self.handoff.look_now()

    def _stop_at_once(self) -> None:
        """There is a pause. It may not be on the disk yet, and nobody has read of it, but from now
        on nothing is measured, and nothing goes to Claude that nobody has read. One that cannot
        stop keeps no other from it."""

        for stop in (
            self.looking.pause, self.watching.changed, self.question.stop,
            self.about_claude.nothing_unread,
            self.programs.pause, self.attempts.forget, self.following.changed,
        ):  # fmt: skip
            try:
                stop()
            except Exception:
                logger.exception("Something does not stop for a pause")
        self._spawn(self._put_away("paused"), "cortex-withdraw")

    def _quiet_changed(self) -> None:
        self.today.changed()
        if not self.quiet.paused:
            self.handoff.look_soon()
            self.handoff.look_now()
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
        self.question.stop()
        self.pages.tell()
        self.asking.look_again()

    async def _looked(self) -> None:
        """What else goes by the looks at somebody who is there."""

        if self.onward.saw():
            await self.onward.keep()
        self.watching.look()
        await self.question.look()
        await self.learning.look()
        if (idle := self.presence.idle()) is not None:
            self.glances.look(idle)
            if self.following.aside and self.glances.only_watches(idle):
                await self.breaks.watches()

    def _may_ask(self) -> bool:
        now = self.settings.now
        may = now.ask_how_it_was and now.keyboard_and_mouse and not self.quiet.paused
        return may and not self._surroundings.watched() and not self._ending

    def _say_question(self, view: QuestionView) -> None:
        self._server.say(MessageType.QUESTION_VIEW.value, view.model_dump(mode="json"), "desktop")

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

    # -- the camera --------------------------------------------------------

    def _may_watch(self) -> bool:
        """Without an estimate there is nothing to look for."""

        now = self.settings.now
        may = now.look_at_work and now.keyboard_and_mouse and not self.quiet.paused
        return may and self._loaded and not self._ending

    def _may_glance(self) -> bool:
        now = self.settings.now
        return now.look_if_there and not now.look_at_work and not self.quiet.paused

    async def _it_may_look(self) -> None:
        """Somebody has switched on something with the camera, or has chosen another one. macOS asks
        them now, if it has never done so."""

        await self.glances.switched_on()
        self.watching.changed()

    def _camera_is_shown(self, on: bool) -> None:
        self.watching.show = self._show_face if on else None

    def _show_face(self, points: Outline) -> None:
        if self._camera_page.shows_face:
            self.pages.say("camera", MessageType.FACE, Face(points=list(points)))

    # -- answers to questions of the parts ---------------------------------

    def _day_began(self) -> int:
        return self.today.began

    def _idle(self) -> float | None:
        """Seconds since somebody was known to be at this Mac."""

        idle = self.presence.idle()
        self.glances.watch(idle)
        return self.glances.idle(idle)

    def _they_watch_something(self) -> bool:
        """What plays here while they are at another of their Macs, nobody watches."""

        return not self.link.is_elsewhere and self._surroundings.plays_for_them()

    def _they_may_watch_a_film(self) -> bool:
        """Something plays, and what is in front of them is no work. Or it plays that itself, and nobody
        can tell what it is."""

        if self.following.aside:
            return self._something_plays()
        return self.following.nobody_knows and self._surroundings.plays_for_them()

    async def in_front_of_them(self) -> TaskContext | None:
        """What editors and browsers have in front of them now, or nothing while Cortex is paused."""

        if self.quiet.paused:
            return None
        return (await self.programs.everything(self.goals.title)).context

    async def _in_the_editor(self) -> EditorContext | None:
        return None if self.quiet.paused else await self.programs.in_the_editor()

    def _said_that_it_is_hard(self) -> int | None:
        word = self.following.their_word()
        return None if word is None else word.at_ms

    def _looks_hard(self) -> bool:
        """By what Cortex has learned of them. Whatever they have just said themselves goes before it."""

        return self.learning.hard_since is not None and self.following.said_last() is None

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


__all__ = ["Agreements", "Home", "Parts", "Senses"]
