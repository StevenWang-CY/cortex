"""The one place where Cortex says something.

A suggestion, pages somebody wants to go on with, or a break: only one of them has the
place at a time. How it stands is read out of the journal and told to every surface as one
document. What somebody presses there comes back here, and nowhere else.

Every document is newer than the one before. After a press there is always a new one, also
if nothing is another now, because the buttons wait for it. If the disk is full, nothing is done that
nobody would know of after a crash, and the card says so.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import NoReturn, Protocol
from uuid import uuid4

from countermand.coordinator import CLOSED, State
from pydantic import ValidationError

from cortex.application import pace
from cortex.application.clock import Clock
from cortex.libs.ports.clients import Client, Clients
from cortex.libs.schemas.intervention import (
    InterventionPlan,
    MicroStep,
    SuggestedAction,
    UIPlan,
)
from cortex.libs.schemas.intervention_transaction import (
    ActionManifest,
    AuthorizationDenied,
    InterventionApplyCommand,
    InterventionAuthorizationRequest,
    InterventionTransaction,
)
from cortex.libs.schemas.views import SuggestionAct, SuggestionView
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.eval.helpfulness import BREAK, Became, Helpfulness, How, what_became_of
from cortex.services.intervention_engine.manifest import MANIFEST_MS, build_action_manifest, renewed
from cortex.services.keeping.sessions import Ending
from cortex.services.llm_engine.facts import Facts
from cortex.services.presentation.breaks import gone, tell_break
from cortex.services.presentation.story import Program, read_story
from cortex.services.presentation.suggestion import WAITS_MS, in_the_end, nothing_opened, tell
from cortex.services.presentation.words import Calendar
from cortex.services.suggesting.writer import signed
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)

PLACE_MS = 5 * 60_000
"""So long an undo keeps the place. It waits for a program that is closed, perhaps for
days, and goes on without the card."""
BREAK_MS = 10 * 60_000
"""So long a break is offered."""
READING_MS = 12 * 60_000
"""So long an offer stays once somebody reads what Claude would get. They have ten minutes for
that, and then the answer takes a moment and is new to them."""
SOON = 5.0
"""Seconds between two looks at what has to go on by itself, while something goes on."""
REST = 60.0
"""The same while there is nothing on the card, and no program was told anything lately."""
LATELY = 2 * 60.0
"""Seconds in which it may turn out that a program has not heard what it was told."""
READS_FOR = 60.0
"""Seconds that somebody looks at a card after they have asked it something."""
_SAME_END_MS = 1_000
_SURFACES = {"desktop": "desktop", "chrome": "browser", "edge": "browser", "vscode": "vscode"}
_ONLY_SHOWN = "Cortex only shows this. Doing it is switched off in the settings"
_NOT_AGREED = (State.PROPOSED, State.DELIVERED)


@dataclass(frozen=True, slots=True)
class Suggestion:
    """What is offered, or was done and can still be undone."""

    rule: str
    """What noticed it. Empty if somebody asked for it."""
    manifest: ActionManifest
    plan: InterventionPlan | None = None
    """The words. They are not kept across a restart."""
    hands: Mapping[str, str] = field(default_factory=dict)
    """The programs that named the tabs and files in it, by what they carry out."""
    about: str = ""
    """What exactly the rule has noticed."""
    over_it: bool = False
    """It is about what is in front of them, and stands over that. Whoever watches a film touches
    nothing, and sees the card all the same."""
    why_now: tuple[str, ...] = ()
    """What has moved the moment. The card says it after the reasons, and nobody else hears it."""
    how: How = How()
    facts: Facts | None = None
    """What Claude could be asked about it. ``None`` if nobody can know better, or if nobody remembers
    it since a restart."""
    asked: str = ""
    """The request to Claude about it, if there was one."""

    @property
    def id(self) -> str:
        return self.manifest.intervention_id


@dataclass(frozen=True, slots=True)
class _Break:
    id: str
    worked: int
    """Milliseconds."""
    ends: int
    over: int
    """The same moment on the clock that nobody sets."""


class Desk(Protocol):
    """Writes everything down before anybody hears of it, and knows what came of it."""

    async def register_proposal(self, manifest: ActionManifest) -> InterventionTransaction: ...
    async def mark_delivered(self, intervention_id: str) -> InterventionTransaction: ...
    async def offer_instead(self, manifest: ActionManifest) -> bool: ...
    async def abandon(self, intervention_id: str, reason: str) -> bool: ...
    async def authorize_and_consume(
        self, request: InterventionAuthorizationRequest, *, source_client_id: str | None
    ) -> InterventionApplyCommand | AuthorizationDenied: ...
    async def undo(self, intervention_id: str) -> object: ...
    async def put_away(self, intervention_id: str) -> None: ...
    async def get_transaction(self, intervention_id: str) -> InterventionTransaction | None: ...
    async def close_what_is_over(self) -> Sequence[InterventionTransaction]: ...


class Hands(Protocol):
    """Takes commands to the programs."""

    def places(self, hands: Mapping[str, str]) -> list[Program]: ...
    async def hand_out(
        self, command: InterventionApplyCommand, hands: Mapping[str, str], pressed_on: Client
    ) -> None: ...
    async def tell_all(self) -> bool: ...


class Diary(Protocol):
    """Whoever wants to know that something was said, and what became of it."""

    async def suggested(self, suggestion: str, title: str) -> None:
        """It is about to be shown. Once this comes back, that is written down."""

    async def break_offered(self, *, asked_for: bool) -> None: ...
    def became(self, suggestion: str, ending: Ending) -> None:
        """It has left the card. Said once more when it ends without the card."""


Question = Callable[[], Awaitable[str | None]]
"""The last question before something is shown: why not, or ``None``."""


class Card:
    """``only_shown`` says whether a press may do nothing. ``not_now`` hears that somebody
    does not want to be spoken to for a while, ``rest`` that they take ten minutes, and
    ``no_break`` that they do not. ``breathe`` opens the breathing screen and comes back when
    it is closed, and ``has_screen`` says whether there is one. While others can see this
    screen, as ``watched`` says, there is no card on it. Whatever is still open by then is
    there again. ``idle`` says for how many seconds nobody has touched this Mac: nobody has
    passed over a card that they never saw. ``may_ask`` says whether Claude could be asked now, and
    ``ask`` shows somebody what it would get about a suggestion."""

    def __init__(
        self,
        *,
        clock: Clock,
        calendar: Callable[[], Calendar],
        clients: Clients,
        desk: Desk,
        hands: Hands,
        consent: ConsentPolicy,
        helpfulness: Helpfulness,
        diary: Diary,
        only_shown: Callable[[], bool],
        not_now: Callable[[], Awaitable[None]],
        rest: Callable[[], Awaitable[None]],
        no_break: Callable[[], Awaitable[None]],
        breathe: Callable[[], Awaitable[object]],
        has_screen: Callable[[], bool],
        watched: Callable[[], bool],
        idle: Callable[[], float | None],
        may_ask: Callable[[], bool],
        ask: Callable[[str, Facts], object],
        say: Callable[[SuggestionView], None],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._clients = clients
        self._desk = desk
        self._hands = hands
        self._consent = consent
        self._helpfulness = helpfulness
        self._diary = diary
        self._only_shown = only_shown
        self._not_now = not_now
        self._rest = rest
        self._no_break = no_break
        self._breathe = breathe
        self._has_screen = has_screen
        self._watched = watched
        self._idle = idle
        self._may_ask = may_ask
        self._ask = ask
        self._say = say
        self._current: Suggestion | None = None
        self._break: _Break | None = None
        self._breathing: asyncio.Task[object] | None = None
        self._refused = ""
        """Why the last press on this suggestion did nothing."""
        self._unwritten = ""
        """The suggestion on which the last press came to nothing, for it could not be written down."""
        self._is_full = False
        """What is over cannot be closed. One line in the log is enough about that."""
        self._aside = ""
        """A suggestion that nobody wants to look at while it is being done. It keeps the place,
        and is on the card again as soon as there is something to say."""
        self._new_at: int | None = None
        """When the card will say something else although nothing has happened."""
        self._picked = ""
        """The last press on a page to go on with."""
        self._last: SuggestionView | None = None
        self._word: SuggestionView | None = None
        """What was said about something that is over. The surfaces show it until it ends."""
        self._rev = 0
        self._turn = asyncio.Lock()
        self._news = asyncio.Event()
        self._told_at: int | None = None
        """When a program was told last that something is to be undone, or stays for good."""
        self._asked_at: int | None = None
        """When somebody asked last why there is a suggestion."""
        self._shown_at = 0
        """When what is on the card came there, on the clock that nobody sets."""
        self._undoing: tuple[str, int, int] | None = None
        """An undo that waits: whose, since when, and when that was on the clock nobody sets."""

    # -- questions ---------------------------------------------------------

    @property
    def current(self) -> Suggestion | None:
        """The suggestion that has the place now."""

        return self._current

    @property
    def taken(self) -> bool:
        """Nothing else can be said now."""

        return self._current is not None or self._break is not None or self.on_a_break

    @property
    def on_a_break(self) -> bool:
        """The breathing screen is open."""

        return self._breathing is not None and not self._breathing.done()

    # -- saying something --------------------------------------------------

    async def offer(self, suggestion: Suggestion, ask: Question) -> str | None:
        """Show it, if the last question has no objection. Returns why not, otherwise.

        It is written down first, so that nobody can agree to something nobody knows of.
        """

        async with self._turn:
            if self.taken:
                return "something else has the place"
            if not self._clients.connected():
                return "nobody could see it"
            await self._write_down(suggestion)
            why: str | None = "it could not be shown"
            try:
                why = await ask()
            finally:
                if why is not None:
                    await self._desk.abandon(suggestion.id, why)
            if why is not None:
                return why
            await self._helpfulness.shown(
                suggestion.id, suggestion.rule, about=suggestion.about, how=suggestion.how,
                asked=suggestion.asked, by_claude=_is_by_claude(suggestion.plan),
            )  # fmt: skip
            title = suggestion.plan.headline if suggestion.plan else suggestion.rule
            await self._diary.suggested(suggestion.id, title)
            self._take(suggestion)
            await self._tell()
        return None

    async def offer_break(
        self, worked: int, ask: Question, *, asked_for: bool = False, how: How = How()
    ) -> str | None:
        """Offer a break, after so many milliseconds of work. This is written down first as well, or
        whoever starts Cortex again would be offered the same one twice."""

        async with self._turn:
            if self.taken:
                return "something else has the place"
            if not self._clients.connected():
                return "nobody could see it"
            if (why := await ask()) is not None:
                return why
            name = f"break_{uuid4().hex}"
            await self._helpfulness.shown(name, BREAK, how=how, asked_for=asked_for)
            await self._diary.break_offered(asked_for=asked_for)
            self._shown_at, self._asked_at = self._steady(), None
            self._break = _Break(
                name, worked, self._clock.unix_ms() + BREAK_MS, self._shown_at + BREAK_MS
            )
            await self._tell()
        return None

    async def pick_up(
        self, steps: Sequence[SuggestedAction], request: str, client: Client
    ) -> None:
        """Somebody wants to go on with these pages and files. The press was the permission for
        exactly these, so nothing is asked again. The same press twice is one."""

        if request == self._picked:
            return
        self._picked = request
        plan = _going_on(steps)
        manifest = build_action_manifest(plan, consent_policy=self._consent, clock=self._clock)
        if not manifest.action_count:
            logger.info("Nothing of what was picked up can be opened here")
            return
        async with self._turn:
            suggestion = Suggestion("", manifest, plan)
            try:
                await self._make_room()
                await self._write_down(suggestion)
            except StorageError as error:
                logger.warning("What was picked up could not be written down: %s", error)
                word = nothing_opened(suggestion.id, self._clock.unix_ms(), rev=0)
                self._publish(word, anew=True)
                self._last, self._word = None, word
                return
            self._take(suggestion)
            await self._helpfulness.shown(suggestion.id, suggestion.rule)
            named = tuple(step.action_id for step in manifest.body.actions)
            await self._agree(suggestion, manifest.manifest_sha256, named, request, client)
            await self._tell(anew=True)

    async def withdraw(self, why: str) -> None:
        """Take an offer away that nobody has agreed to. What was agreed to stays.

        A last word goes too. Whoever has just pressed Pause wants to see that it is quiet
        now, and no longer what came of the press before.
        """

        async with self._turn:
            if self._word is not None and (self._word.ends or 0) > self._clock.unix_ms():
                self._over(self._word.id)
            if self._break is not None:
                await self._end_break(self._break, None)
            if self._current is not None and await self._desk.abandon(self._current.id, why):
                await self._tell()

    async def rested(self) -> None:
        """They have had a break since it was offered, without a press."""

        async with self._turn:
            if self._break is not None:
                await self._end_break(self._break, "taken_up")

    async def step_back(self) -> None:
        """Another Mac speaks now, or nobody can tell which one does. What nobody has touched goes.
        Whoever has agreed to it or is just reading it is at this Mac, so it stays."""

        async with self._turn:
            if self._asked_at is not None and self._steady() - self._asked_at < READS_FOR * 1000:
                return
            if self._break is not None:
                await self._end_break(self._break, None)
            if self._current is not None and await self._desk.abandon(
                self._current.id, "they are at another Mac"
            ):
                await self._tell()

    async def _make_room(self) -> None:
        """Somebody asked for something, and that goes before anything Cortex has to say."""

        if self._break is not None:
            await self._end_break(self._break, None)
        if self._current is not None:
            await self._desk.abandon(self._current.id, "something else was asked for")
            await self._settle(self._current)
            self._over(self._current.id)
            self._current = None

    # -- presses -----------------------------------------------------------

    async def press(self, act: SuggestionAct, client: Client) -> None:
        """Somebody pressed a button on the card."""

        put_away = False
        async with self._turn:
            if act.act == "why":
                self._asked_at = self._steady()
            if self._break is not None and self._break.id == act.id:
                await self._press_break(self._break, act)
                return
            self._unwritten = ""
            try:
                put_away = await self._carry_out(act, client)
            except StorageError as error:
                logger.warning("A press on the card could not be written down: %s", error)
                self._unwritten = act.id
            if self._is_current(act.id):
                await self._tell(anew=True, put_away=put_away)
            elif self.taken:
                await self._tell(anew=True)
            else:
                # It was a last word that was still to be read somewhere.
                self._over(act.id)

    async def _carry_out(self, act: SuggestionAct, client: Client) -> bool:
        """Do what was pressed. Says whether the card is done with it."""

        match act.act:
            case "do":
                await self._do(act, client)
            case "undo":
                await self._desk.undo(act.id)
                await self._tell_programs()
            case "not_now" if not await self._is_agreed_to(act.id):
                put_away = await self._leave(act.id)
                await self._not_now()
                return put_away
            case "close":
                return await self._leave(act.id)
            case "ask":
                await self._ask_about(act.id)
            case "not_now" | "why" | "breathe":
                pass
        return False

    # -- asking Claude -----------------------------------------------------

    async def _ask_about(self, name: str) -> None:
        """Somebody wants to read what Claude would get. Until they have, the offer stays."""

        current = self._current
        if current is None or current.id != name or current.facts is None:
            return
        if self._could_be_better(current) and await self._offer(
            replace(current, manifest=self._for_longer(current, READING_MS))
        ):
            self._ask(name, current.facts)

    async def read(self, name: str) -> None:
        """They have read it, and nothing came of it. The offer has its usual time again."""

        async with self._turn:
            current = self._current
            if current is not None and current.id == name:
                await self._offer(replace(current, manifest=self._for_longer(current, MANIFEST_MS)))
                await self._tell()

    async def answer(self, name: str, plan: InterventionPlan, request: str) -> bool:
        """Claude has written something better for this suggestion, asked with this request. Says
        whether it is on the card now. It is not if somebody has pressed meanwhile, or if nothing in it
        can be done."""

        async with self._turn:
            current = self._current
            if current is None or current.id != name or current.facts is None:
                return False
            plan = signed(plan, current.facts).model_copy(update={"intervention_id": name})
            manifest = build_action_manifest(plan, consent_policy=self._consent, clock=self._clock)
            better = replace(current, manifest=manifest, plan=plan, asked=request)
            if not manifest.action_count or not await self._offer(better):
                return False
            await self._helpfulness.written_by_claude(name, request)
            self._refused = ""
            await self._tell(anew=True)
            return True

    async def _offer(self, suggestion: Suggestion) -> bool:
        """Put it in the place of the one that is on the card, if nobody has agreed to that yet.
        What somebody still sees of the old one can no longer be agreed to."""

        if not await self._desk.offer_instead(suggestion.manifest):
            return False
        self._current = suggestion
        return True

    def _could_be_better(self, current: Suggestion) -> bool:
        """Claude could know better, and was not asked about it yet."""

        return current.facts is not None and not current.asked and self._may_ask()

    def _for_longer(self, current: Suggestion, milliseconds: int) -> ActionManifest:
        return renewed(current.manifest, self._clock, lasts_ms=milliseconds)

    # -- inside a press ----------------------------------------------------

    async def _is_agreed_to(self, name: str) -> bool:
        """Then it cannot be turned down any more. Somebody has pressed that in the moment before
        the card said so."""

        known = await self._desk.get_transaction(name)
        return known is not None and known.stage not in (*_NOT_AGREED, *CLOSED)

    async def _leave(self, name: str) -> bool:
        """Somebody wants to see no more of it. Says whether the card is done with it.

        An offer is turned down. What was done stays, and can be taken back for as long as that
        was promised. What is just being done has the card again when that is over.
        """

        known = await self._desk.get_transaction(name)
        if known is not None and known.stage is State.APPLYING:
            self._aside = name
            return False
        if known is not None and known.stage is not State.APPLIED:
            try:
                await self._desk.put_away(name)
            except StorageError as error:
                # It goes from the screen all the same, and is closed when its time is over.
                logger.warning("What was put away could not be written down: %s", error)
        return True

    async def _do(self, act: SuggestionAct, client: Client) -> None:
        current = self._current
        if current is None or current.id != act.id or act.manifest_sha256 is None:
            logger.info("Somebody agreed to something that is not on the card any more")
            return
        await self._agree(current, act.manifest_sha256, act.step_ids, act.request_id, client)

    async def _agree(
        self, suggestion: Suggestion, digest: str, steps: Sequence[str], press: str, client: Client
    ) -> None:
        """Turn the press into one permission for exactly what was on the card, and use it."""

        try:
            request = InterventionAuthorizationRequest.model_validate(
                {
                    "authorization_request_id": f"press_{press}",
                    "intervention_id": suggestion.id,
                    "manifest_sha256": digest,
                    "approved_action_ids": tuple(sorted(set(steps))),
                    "source_surface": _SURFACES[client.kind],
                    "requested_at_unix_ms": self._clock.unix_ms(),
                    "requested_at_mono_ns": self._clock.monotonic_ns(),
                    "boot_id": self._clock.boot_id,
                }
            )
        except ValidationError as error:
            logger.warning("A press was no agreement to anything: %s", error)
            return
        granted = await self._desk.authorize_and_consume(request, source_client_id=client.id)
        if isinstance(granted, AuthorizationDenied):
            logger.info("A press did nothing: %s", granted.detail)
            if granted.reason_code == "consent_denied":
                self._refused = "This is switched off in the settings"
            return
        await self._helpfulness.agreed(suggestion.id)
        await self._tell(anew=True)
        self.nudge()
        await self._hands.hand_out(granted, suggestion.hands, client)

    async def _press_break(self, offered: _Break, act: SuggestionAct) -> None:
        match act.act:
            case "do":
                await self._end_break(offered, "taken_up")
                await self._rest()
            case "breathe":
                await self._end_break(offered, "taken_up")
                self._breathing = asyncio.create_task(self._breathes(), name="cortex-break")
            case "not_now" | "close":
                await self._end_break(offered, "turned_down")
                await self._no_break()
                await self._not_now()
            case "undo" | "why" | "ask":
                pass

    async def _end_break(self, offered: _Break, became: Became | None) -> None:
        self._over(offered.id)
        self._break = None
        await self._helpfulness.ended(offered.id, became, seen=self._was_seen(became, None))

    async def _breathes(self) -> object:
        try:
            return await self._breathe()
        except Exception:
            logger.exception("The breathing screen failed")
            return None

    # -- what happens by itself --------------------------------------------

    async def heard(self, suggestion: str) -> None:
        """A program has reported something about this one."""

        async with self._turn:
            if self._is_current(suggestion):
                await self._tell()
            else:
                await self._end_without_the_card(suggestion)

    async def look_again(self) -> None:
        """Something the card says may be another now: a program has come or gone, consent
        was withdrawn, a minute is over."""

        async with self._turn:
            await self._tell()

    async def greet(self, client: Client) -> None:
        """Somebody has just connected. They are told what everybody else sees."""

        self.nudge()
        async with self._turn:
            await self._tell()
            if self._last is not None:
                client.say("SUGGESTION_VIEW", self._last.model_dump(mode="json"))

    async def recover(self) -> None:
        """Go on with what was open when the last process ended."""

        await self._helpfulness.load()
        async with self._turn:
            for name, rule in tuple(self._helpfulness.open.items()):
                known = await self._desk.get_transaction(name)
                if known is None or self._is_over(known):
                    await self._settle(Suggestion(rule, known.manifest) if known else None, name)
                elif self._current is None:
                    self._take(Suggestion(rule, known.manifest))
            await self._tell()

    def nudge(self) -> None:
        """Something has happened. What follows from it is not to wait for the next look."""

        self._news.set()

    async def tend(self) -> None:
        """Let everything go on that has to go on by itself."""

        for closed in await self._close_what_is_over():
            async with self._turn:
                if not self._is_current(closed.intervention_id):
                    await self._end_without_the_card(closed.intervention_id)
        await self._tell_programs()
        await self.look_again()

    async def _close_what_is_over(self) -> Sequence[InterventionTransaction]:
        """On a disk that is full this has to wait, and nothing else does."""

        try:
            closed = await self._desk.close_what_is_over()
        except StorageError as error:
            if not self._is_full:
                logger.warning("What is over cannot be closed yet: %s", error)
            self._is_full = True
            return ()
        self._is_full = False
        return closed

    async def run(self) -> NoReturn:
        while True:
            self._news.clear()
            try:
                await self.tend()
            except Exception:
                logger.exception("What is over could not be closed")
            await pace.wait_until(self._next_look(asyncio.get_running_loop().time()), self._news)

    async def close(self) -> None:
        """Cortex ends. Nobody waits for a break that is not over."""

        if self._breathing is not None:
            self._breathing.cancel()
            await asyncio.gather(self._breathing, return_exceptions=True)

    async def _tell_programs(self) -> None:
        if await self._hands.tell_all():
            self._told_at = self._clock.continuous_ns()

    def _next_look(self, now: float) -> float:
        """On the clock of the event loop, as ``now``."""

        since = None if self._told_at is None else self._clock.continuous_ns() - self._told_at
        lately = since is not None and since < LATELY * 1e9
        at = pace.next_look(SOON if self.taken or lately else REST, now)
        left = 0 if self._new_at is None else self._new_at - self._clock.unix_ms()
        return min(at, now + left / 1000 + 0.01) if left > 0 else at

    # -- the document ------------------------------------------------------

    async def _tell(self, *, anew: bool = False, put_away: bool = False) -> None:
        """Say how it stands, and make room if it is over.

        ``anew`` says it also if everybody has heard just that, and ``put_away`` that the
        person wants to see no more of it.
        """

        if self._break is not None:
            await self._tell_break(self._break)
            return
        current = self._current
        if current is None:
            if self._word is not None and self._watched():
                self._over(self._word.id)
            elif anew and self._last is not None:
                self._publish(self._last, anew=True)
            return
        known = await self._desk.get_transaction(current.id)
        now = self._clock.unix_ms()
        over = known is None or put_away or self._is_over(known)
        if known is None:
            view = gone(current.id, 0)
        else:
            story = read_story(current.plan, known, self._hands.places(current.hands), now)
            if current.why_now:
                story = replace(story, reasons=(*story.reasons, *current.why_now))
            if self._unwritten == current.id:
                story = replace(story, unwritten=True)
            if not story.agreed and story.steps:
                refused = self._refused or (_ONLY_SHOWN if self._only_shown() else "")
                story = replace(
                    story, obstacle=refused or story.obstacle, may_ask=self._could_be_better(current)
                )
            if over and known.stage not in CLOSED:
                # It goes on, or stays, without the card.
                story = replace(story, closed=True)
            view = tell(story, now, self._calendar(), rev=0)
            at_work = view.phase == "working"
            self._new_at = story.changed_at + WAITS_MS if at_work and not view.asides else None
            if self._aside == current.id and at_work:
                view = gone(current.id, 0)
            if view.phase == "nothing" and known.stage is State.APPLIED:
                # All of it was so before. There is nothing that anybody could want back.
                await self._desk.put_away(current.id)
                over = True
        if over:
            self._current = self._new_at = None
            await self._settle(current)
        self._publish(view, anew=anew)
        if over:
            # Whoever connects later has nothing to see of it.
            self._last, self._word = None, view

    async def _tell_break(self, offered: _Break) -> None:
        # Whichever clock says so first: one of them can be set back.
        if self._clock.unix_ms() >= offered.ends or self._steady() >= offered.over:
            await self._end_break(offered, "run_out")
            return
        self._publish(
            tell_break(
                offered.id, worked=offered.worked, ends=offered.ends, screen=self._has_screen(), rev=0
            )
        )

    def _over(self, name: str) -> None:
        """Whatever the surfaces show under this name is to go."""

        self._publish(gone(name, 0), anew=True)
        self._last = None

    def _publish(self, view: SuggestionView, *, anew: bool = False) -> None:
        if self._watched():
            view = gone(view.id, 0)
        if not anew and self._last is not None and _same(self._last, view):
            return
        # A surface ignores what is older than what it has, also after a restart of Cortex.
        self._rev = max(self._rev + 1, self._clock.unix_ms())
        self._last, self._word = view.model_copy(update={"rev": self._rev}), None
        self._say(self._last)

    # -- inside ------------------------------------------------------------

    async def _write_down(self, suggestion: Suggestion) -> None:
        await self._desk.register_proposal(suggestion.manifest)
        await self._desk.mark_delivered(suggestion.id)

    def _take(self, suggestion: Suggestion) -> None:
        self._current, self._refused, self._last = suggestion, "", None
        self._shown_at, self._asked_at = self._steady(), None
        self.nudge()

    def _is_current(self, name: str) -> bool:
        return self._current is not None and self._current.id == name

    def _was_seen(self, became: Became | None, suggestion: Suggestion | None) -> bool:
        """Somebody has pressed something on it. Or it stood over what they were looking at, or they
        have touched this Mac since it came, and nobody else was looking on. In a pause nobody is to
        ask for that, and then no card runs out."""

        if became != "run_out":
            return True
        idle = self._idle()
        if idle is None or self._watched():
            return False
        over_it = suggestion is not None and suggestion.over_it
        return over_it or idle < (self._steady() - self._shown_at) / 1000

    def _is_over(self, known: InterventionTransaction) -> bool:
        """Whether there is nothing left to decide about it here."""

        if known.stage not in (State.RESTORING, State.RESTORE_FAILED):
            return known.stage in CLOSED
        name, since = known.intervention_id, known.transitions[-1].at_unix_ms
        if self._undoing is None or self._undoing[:2] != (name, since):
            self._undoing = name, since, self._steady()
        # The clock on the wall also knows of the time before this process. It can be set back.
        waited = max(self._clock.unix_ms() - since, self._steady() - self._undoing[2])
        return waited >= PLACE_MS

    def _steady(self) -> int:
        return self._clock.continuous_ns() // 1_000_000

    async def _settle(self, suggestion: Suggestion | None, name: str = "") -> None:
        """Count what became of it, once."""

        name = suggestion.id if suggestion else name
        known = await self._desk.get_transaction(name)
        outcome = what_became_of(known) if known else None
        if known is not None and known.stage is State.APPLIED:
            # Somebody has seen what was done, and has put the card away with that in place.
            outcome = "kept"
        await self._helpfulness.ended(name, outcome, seen=self._was_seen(outcome, suggestion))
        self._diary.became(name, self._ending(known) if known else Ending(None))

    async def _end_without_the_card(self, name: str) -> None:
        """Something that had left the card has come to its end, or is one step nearer."""

        known = await self._desk.get_transaction(name)
        if known is not None and known.authorizations:
            self._diary.became(name, self._ending(known))

    def _ending(self, known: InterventionTransaction) -> Ending:
        """What became of it, as a card would say it now."""

        said = ""
        if known.authorizations:
            now = self._clock.unix_ms()
            story = read_story(None, known, self._hands.places({}), now)
            said = in_the_end(tell(replace(story, closed=False), now, self._calendar(), rev=0))
        over = known.stage in CLOSED or known.stage is State.RESTORE_FAILED
        return Ending(what_became_of(known), said, known.created_at_unix_ms, over)


def _is_by_claude(plan: InterventionPlan | None) -> bool:
    return plan is not None and plan.metadata.get("source") == "claude"


def _same(one: SuggestionView, other: SuggestionView) -> bool:
    """Whether they say the same. An end that moved by a moment is no news."""

    apart = abs((one.ends or 0) - (other.ends or 0))
    alike = {"rev": other.rev, "ends": other.ends}
    return apart < _SAME_END_MS and one.model_copy(update=alike) == other


def _going_on(steps: Sequence[SuggestedAction]) -> InterventionPlan:
    """What somebody chose to go on with, as something that can be done and undone."""

    headline = steps[0].label[:100] if len(steps) == 1 else "Going on where you left off"
    return InterventionPlan(
        level="overlay_only",
        headline=headline,
        situation_summary="",
        primary_focus=headline,
        micro_steps=[MicroStep.model_validate({"text": headline})],
        ui_plan=UIPlan.model_validate({}),
        suggested_actions=list(steps),
        metadata={"source": "person"},
    )


__all__ = ["Card", "Suggestion"]
