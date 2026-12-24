"""Asks Claude for one plan, within a time and within a sum of money.

*   **Two attempts at most.** What may pass by itself is tried once more: a connection that was
    not there, too many requests, an answer that cannot be used. It has to be likely that the
    second one is over in time, and it has to be paid like the first.
*   **A limit on money.** The most that a request can cost is set aside before it leaves, and
    what it has cost takes its place afterwards. If nobody can say what that was, it stays at the
    most. If nobody keeps account, nothing is sent.
*   **It stands in the book before it leaves,** with every word, and afterwards what came of it. If
    it cannot be written there, or somebody has had it forgotten between two attempts, it is not sent.
*   **After a refusal that will not pass by itself** nothing goes that nobody has read, until there
    is reason to think that it would be taken.
*   **Whoever stops waiting still pays.** A request that has left goes on to its end after its
    caller has given up, because only its answer says what it costs. The answer itself is thrown
    away. A request that has not left by then does not leave any more.
*   **What nobody has read is asked about once more** at the last moment, and can be broken off by
    itself. Whoever is closed is silent altogether: what is on its way is broken off, nothing is
    tried once more, and nobody is asked again.
*   **Every error says whether something went,** in any of the attempts.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Final

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm import wire
from cortex.libs.llm.google import NobodyPays, SignedOut
from cortex.libs.llm.keys import Opener
from cortex.libs.llm.models import MODELS, cost
from cortex.libs.llm.providers import route
from cortex.libs.llm.wire import Departure, Heard, KeyAnswer, Trouble
from cortex.libs.logging.correlation import get_correlation_id
from cortex.libs.ports.spending import MICROS, Spending
from cortex.libs.ports.went import ANSWERED, LATE, Book, Question
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.utils.secrets import KeychainSilent
from cortex.services.llm_engine.client import (
    FOR_A_CARD,
    TRANSPORT_CREDENTIALS_MISSING,
    TRANSPORT_KEYCHAIN_SILENT,
    TRANSPORT_PROJECT_MISSING,
    TRANSPORT_READY,
    PlannerError,
)
from cortex.services.llm_engine.facts import Outbound
from cortex.services.llm_engine.plan_draft import in_words, read_answer
from cortex.services.llm_engine.request import costs_at_most, request_for

logger = logging.getLogger(__name__)

_LEAST: Final = 3.0
"""Seconds. With less than that left, a second attempt would only cost something."""
_PAUSE: Final = (0.4, 0.9)
"""Seconds between two attempts, if the provider does not say how long. Never quite the same."""
_ABOUT_A_KEY: Final = 8.0
"""Seconds. Somebody has just pasted it and looks at the page."""
_NOT_SENT: Final = frozenset({"budget_reached", "budget_unaccountable", "not_written_down"})
"""Why a second attempt was not made. Then the first one is told."""
_WILL_NOT_PASS: Final = frozenset(
    {
        "auth_error", "workspace_missing", "model_unavailable", "retention_too_short", "bad_request",
        "account_limit",
    }
)  # fmt: skip
"""The next request would be turned away like this one, unless somebody does something about it."""
_ABOUT_THE_KEY: Final = frozenset({"auth_error", "workspace_missing"})
"""Whether that is still so shows a question that costs nothing."""
_AN_HOUR: Final = 3_600.0
"""Seconds until one more goes, where there is no such question."""
_KEPT: Final = 4_000
"""Letters of an answer. One that can be used has far fewer."""

Unless = Callable[[], str]
"""In a word why nothing may go now that nobody has read. Empty: it may."""


@dataclass(slots=True)
class _Attempt:
    """One request, from setting money aside for it until its price is known."""

    most: int
    departure: Departure = field(default_factory=Departure)
    wanted: bool = True
    """It may still leave."""
    sending: asyncio.Task[object] | None = None
    """Who sends it, as long as it can be broken off. The money is never left half counted."""

    def break_off(self) -> None:
        self.wanted = False
        if self.sending is not None:
            self.sending.cancel()


@dataclass(slots=True, eq=False)
class _Asking:
    """What has happened so far to one question."""

    outbound: Outbound
    unless: Unless | None
    """``None`` if somebody has read these words and has sent them."""
    attempts: list[_Attempt] = field(default_factory=list)
    first: str = ""
    """What the first attempt ended with, once there is a second one."""
    waits: bool = True
    """Somebody still wants the answer."""
    over: asyncio.Event = field(default_factory=asyncio.Event)
    """It was broken off."""
    name: str = ""
    """In the book."""
    micros: int = 0
    """What it has cost so far."""
    at_most: bool = False
    """Of an attempt nobody can say what it was."""

    @property
    def went(self) -> bool:
        return any(attempt.departure.went for attempt in self.attempts)

    def break_off(self) -> None:
        self.over.set()
        for attempt in self.attempts:
            attempt.break_off()


@dataclass(frozen=True, slots=True)
class _TurnedAway:
    """The last request was, for a reason that will not pass by itself."""

    why: str
    opener: Opener
    """Whoever has another key or another sign-in by now may have better luck."""
    at: float
    """Seconds on a clock that goes on while the Mac sleeps."""


class AnthropicPlanner:
    """Turns what the broker lets out into a plan. ``spending`` keeps account, and into ``book``
    goes whatever is sent.

    To make one takes a moment: the key is looked for, and with one the SDK is loaded.
    """

    def __init__(
        self, config: LLMConfig, *, clock: Clock | None = None, spending: Spending | None = None,
        book: Book | None = None,
    ) -> None:  # fmt: skip
        self._config = config
        self._clock = clock or SYSTEM_CLOCK
        self._spending = spending
        self._book = book
        self.route = route(config)
        self._opener: Opener | None = None
        self._refused: Opener | None = None
        """A sign-in that is over. It counts for none until there is another one."""
        self.key_answer: KeyAnswer | None = None
        """What the provider has said to the key that is there, last. ``None``: nothing."""
        self._turned_away: _TurnedAway | None = None
        self._state = TRANSPORT_CREDENTIALS_MISSING
        self._waiting: set[_Asking] = set()
        """Whose caller is still there."""
        self._on_the_way: dict[asyncio.Task[InterventionPlan | Trouble], _Asking] = {}
        self._closed = False
        self.reload_credentials()

    # -- the key, or the sign-in ------------------------------------------

    @property
    def model(self) -> str:
        """For a person."""

        return MODELS[self.route.model].name

    @property
    def state(self) -> str:
        """``ready``, or in a word why nobody can be asked. It is as old as the last look."""

        return self._state

    def reload_credentials(self) -> bool:
        """Look for what opens the provider. Returns whether there is something.

        It may take some seconds, because macOS may ask the person first.
        """

        opener: Opener | None = None
        state = TRANSPORT_CREDENTIALS_MISSING
        try:
            opener = self.route.provider.opens.find(self._config)
        except KeychainSilent as silent:
            logger.warning("The Keychain does not say whether there is a key: %s", silent)
            state = TRANSPORT_KEYCHAIN_SILENT
        except NobodyPays:
            state = TRANSPORT_PROJECT_MISSING
        if ready := opener is not None and opener != self._refused:
            state = TRANSPORT_READY
        if opener != self._opener:
            self.key_answer = None
        # Before the SDK is loaded: whoever looks meanwhile may find a newer key.
        self._opener, self._state = opener if ready else None, state
        if ready:
            wire.load()
        return ready

    async def does_the_key_work(self) -> KeyAnswer:
        """Ask the provider, if it has a question that costs nothing. Nothing of the person's goes
        along."""

        opener, has_one = self._opener, self.route.provider.tells_whether_a_key_works
        if opener is None or not has_one or self._closed:
            return "unknown"
        try:
            async with asyncio.timeout(_ABOUT_A_KEY):
                said = await wire.ask_about_the_key(self.route, opener.show())
        except TimeoutError:
            return "no_answer"
        self._was_said(said, opener)
        return said

    async def _why_not_unread(self) -> str:
        """Why nothing goes at the moment that nobody has read, although it may. It would be turned
        away like the last one, and all of it would have gone for nothing."""

        away = self._turned_away
        if away is None or away.opener != self._opener:
            return ""
        if away.why in _ABOUT_THE_KEY and self.route.provider.tells_whether_a_key_works:
            return "" if await self.does_the_key_work() == "works" else away.why
        return "" if self._now() - away.at >= _AN_HOUR else away.why

    def _now(self) -> float:
        return self._clock.continuous_ns() / 1e9

    def forget_key_answer(self) -> None:
        """Another key has just been kept, and is about to be looked for."""

        self.key_answer = None

    def _was_said(self, said: KeyAnswer | None, opener: Opener) -> None:
        """Somebody may have put another key in its place meanwhile. A sign-in is no key."""

        if self._opener is opener and self.route.provider.takes_a_key and said != "no_answer":
            self.key_answer = said or self.key_answer

    # -- one plan ----------------------------------------------------------

    async def write_plan(
        self, outbound: Outbound, *, within: float = FOR_A_CARD, unless: Unless | None = None
    ) -> InterventionPlan:
        """The plan, within so many seconds. Raises
        :class:`~cortex.services.llm_engine.client.PlannerError`.

        ``unless`` belongs to words that nobody has read. It is asked right before they leave."""

        asking = _Asking(outbound, unless)
        self._waiting.add(asking)
        try:
            async with asyncio.timeout(within) as limit:
                return await self._twice_at_most(asking, limit)
        except TimeoutError:
            pass
        finally:
            asking.waits = False
            self._waiting.discard(asking)
        raise PlannerError("out_of_time", went=asking.went, first=asking.first)

    async def _twice_at_most(self, asking: _Asking, limit: asyncio.Timeout) -> InterventionPlan:
        if asking.unless is not None and (why := await self._why_not_unread()):
            raise PlannerError(why)
        first = await self._once(asking)
        if isinstance(first, InterventionPlan):
            return first
        pause = 0.0 if first.reason == "invalid_response" else random.uniform(*_PAUSE)
        pause = max(pause, first.after)
        ends = limit.when() or 0.0
        if first.temporary and asyncio.get_running_loop().time() + pause + _LEAST <= ends:
            asking.first = first.reason
            with suppress(TimeoutError):
                await asyncio.wait_for(asking.over.wait(), pause)
            second = await self._once(asking)
            if isinstance(second, InterventionPlan):
                return second
            if second.reason not in _NOT_SENT:
                raise PlannerError(second.reason, went=asking.went, first=first.reason)
        raise PlannerError(first.reason, went=asking.went)

    async def _once(self, asking: _Asking) -> InterventionPlan | Trouble:
        if self._closed or asking.over.is_set():
            return Trouble("broken_off")
        attempt = _Attempt(costs_at_most(self._config, asking.outbound.words))
        asking.attempts.append(attempt)
        carrying = asyncio.create_task(self._carry(asking, attempt), name="cortex-claude-asks")
        self._on_the_way[carrying] = asking
        carrying.add_done_callback(self._on_the_way.pop)
        try:
            return await asyncio.shield(carrying)
        except asyncio.CancelledError:
            if not attempt.departure.went:
                # Nobody waits any more, so what has not left yet stays here.
                attempt.break_off()
            raise

    # -- one request -------------------------------------------------------

    async def _carry(self, asking: _Asking, attempt: _Attempt) -> InterventionPlan | Trouble:
        """Set the money aside, write the request down, send it, and settle both. It does so in a
        task of its own, which goes on if nobody waits for it any more."""

        if self._spending is None or (reserved := await self._reserve(attempt.most)) is None:
            return Trouble("budget_unaccountable")
        if not reserved:
            return Trouble("budget_reached")
        came: Heard | Trouble = Trouble("broken_off")
        try:
            if not await self._write_down(asking, attempt.most):
                came = Trouble("not_written_down")
            elif attempt.wanted:
                attempt.sending = asyncio.current_task()
                came = await self._send(asking, attempt)
        except asyncio.CancelledError:
            pass
        except Exception as error:
            logger.error("Cortex could not ask Claude: %s", type(error).__name__)
            came = Trouble("failed", may_cost=True)
        attempt.sending = None
        price, known = self._price(attempt, came)
        await self._settle(attempt, came, price)
        asking.micros, asking.at_most = asking.micros + price, asking.at_most or not known
        ended = came if isinstance(came, Trouble) else _read(came, asking.outbound)
        await self._note(asking, attempt, came, ended)
        return ended

    async def _send(self, asking: _Asking, attempt: _Attempt) -> Heard | Trouble:
        opener = self._opener
        if opener is None:
            return Trouble(self._state)
        try:
            shown = await asyncio.to_thread(opener.show)
        except SignedOut:
            logger.warning("Google does not take the sign-in on this Mac any more")
            if self._opener is opener:
                # The next one who asks looks whether the person has signed in again.
                self._opener, self._refused = None, opener
                self._state = TRANSPORT_CREDENTIALS_MISSING
            return Trouble(TRANSPORT_CREDENTIALS_MISSING)
        except ConnectionError:
            return Trouble("no_connection", temporary=True)
        body = request_for(self.route, asking.outbound.words)
        if asking.unless is not None and (why := asking.unless()):
            return Trouble(why)
        came = await wire.ask(self.route, shown, body, attempt.departure)
        self._was_said(wire.about_the_key(came), opener)
        if isinstance(came, Heard):
            self._turned_away = None
        elif came.reason in _WILL_NOT_PASS:
            self._turned_away = _TurnedAway(came.reason, opener, self._now())
        return came

    # -- what it costs -----------------------------------------------------

    async def _reserve(self, most: int) -> bool | None:
        """``None`` if it cannot be written down. Then it is as if nobody kept account."""

        assert self._spending is not None
        try:
            return await self._spending.reserve(most)
        except Exception as error:
            logger.warning("Nobody can say what was spent: %s", type(error).__name__)
            return None

    async def _settle(self, attempt: _Attempt, came: Heard | Trouble, price: int) -> None:
        logger.info(
            "Claude: ended=%s went=%s http=%s usd=%.6f model=%s cid=%s",
            came.reason if isinstance(came, Trouble) else came.stopped,
            attempt.departure.went,
            came.status if isinstance(came, Trouble) else 200,
            price / MICROS,
            self.route.model_there,
            get_correlation_id() or "-",
        )
        assert self._spending is not None
        try:
            await self._spending.settle(attempt.most, price)
        except Exception as error:
            # What was set aside stays set aside, and that is the most it can have been.
            logger.warning("The price could not be written down: %s", type(error).__name__)

    def _price(self, attempt: _Attempt, came: Heard | Trouble) -> tuple[int, bool]:
        """What it has cost, and whether that is known. If not, it is the most that it can have
        cost."""

        if not attempt.departure.went:
            return 0, True
        if isinstance(came, Heard) and came.used is not None:
            return cost(self.route.model, came.used, share=self.route.place.share), True
        if isinstance(came, Heard) or came.may_cost or came.reason == "broken_off":
            return attempt.most, False
        return 0, True

    # -- the book ----------------------------------------------------------

    async def _write_down(self, asking: _Asking, most: int) -> bool:
        """Before it leaves. Says whether it stands there."""

        if self._book is None:
            return False
        try:
            if asking.name:
                return await self._book.ends(
                    asking.name, "", micros=asking.micros + most, at_most=True
                )
            about = Question(
                asking.outbound.rule, self.route.receiver, self.model, asking.outbound.words,
                read=asking.unless is None,
            )  # fmt: skip
            asking.name = await self._book.goes(about, most)
        except Exception as error:
            logger.warning("What goes cannot be written down: %s", type(error).__name__)
            return False
        return True

    async def _note(
        self, asking: _Asking, attempt: _Attempt, came: Heard | Trouble,
        ended: InterventionPlan | Trouble,
    ) -> None:  # fmt: skip
        """What came of it. If nothing has gone, nothing of it stands there."""

        if self._book is None or not asking.name:
            return
        what, answer = ended.reason if isinstance(ended, Trouble) else ANSWERED, ""
        if asking.first and not attempt.departure.went:
            what = asking.first
        elif isinstance(came, Heard) and not asking.waits:
            what = LATE
        elif isinstance(came, Heard):
            answer = in_words(ended) if isinstance(ended, InterventionPlan) else came.text or ""
        try:
            if asking.went:
                await self._book.ends(
                    asking.name, what, answer=answer[:_KEPT], micros=asking.micros,
                    at_most=asking.at_most,
                )  # fmt: skip
            else:
                await self._book.stays(asking.name)
                asking.name = ""
        except Exception as error:
            # There it says that it may have gone, and what that can have cost at most.
            logger.warning("What came of it cannot be written down: %s", type(error).__name__)

    # -- its end -----------------------------------------------------------

    def break_off(self) -> None:
        """Nobody has read it, and nobody wants it to go any more. What somebody has read and sent
        themselves goes on."""

        for asking in self._all():
            if asking.unless is not None:
                asking.break_off()

    async def close(self) -> None:
        """Nobody asks this one any more. Whatever is on its way is broken off. Its price is not
        known then, so it counts at the most it can have been."""

        self._closed = True
        carrying = list(self._on_the_way)
        for asking in self._all():
            asking.break_off()
        await asyncio.gather(*carrying, return_exceptions=True)

    def _all(self) -> Iterable[_Asking]:
        return self._waiting.union(self._on_the_way.values())


def _read(heard: Heard, outbound: Outbound) -> InterventionPlan | Trouble:
    try:
        return read_answer(heard, outbound)
    except PlannerError as error:
        logger.info("What Claude wrote cannot be used: %s", error)
        return Trouble(error.reason, temporary=error.reason == "invalid_response")


__all__ = ["AnthropicPlanner", "Unless"]
