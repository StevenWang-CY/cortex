"""Asks Claude for one plan, within a time and within a sum of money.

*   **Two attempts at most.** What may pass by itself is tried once more: a connection that was
    not there, too many requests, an answer that nobody can read. It has to be likely that the
    second one is over in time, and it has to be paid like the first.
*   **The time goes on while the Mac sleeps.** A lid that was closed for an hour in between has let
    an hour go by, and whatever was asked is about another moment by then.
*   **A limit on money.** The most that a request can cost is set aside before it leaves, and
    what it has cost takes its place afterwards. If nobody can say what that was, it stays at the
    most. If nobody keeps account, nothing is sent.
*   **It stands in the book before it leaves,** with every word, and afterwards what came of it. If
    it cannot be written there, or somebody has had it forgotten between two attempts, it is not sent.
*   **Whoever stops waiting still pays.** A request that has left goes on to its end after its
    caller has given up, because only its answer says what it costs. The answer itself is thrown
    away. A request that has not left by then does not leave any more.
*   **What nobody has read is asked about once more** at the last moment, and can be broken off by
    itself. Whoever is closed is silent altogether: what is on its way is broken off, nothing is
    tried once more, and nobody is asked again.
*   **Every error says whether something went,** in any of the attempts, and whoever chose this one
    hears what came of each.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm import wire
from cortex.libs.llm.google import NobodyPays, SignedOut
from cortex.libs.llm.keys import Opener
from cortex.libs.llm.models import MODELS, cost
from cortex.libs.llm.providers import route
from cortex.libs.llm.wire import Departure, Heard, Trouble
from cortex.libs.logging.correlation import get_correlation_id
from cortex.libs.ports.spending import MICROS, Spending
from cortex.libs.ports.went import ANSWERED, LATE, Book, Question
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.utils.secrets import KeychainSilent
from cortex.services.llm_engine.client import (
    FOR_A_CARD,
    KEYCHAIN_SILENT,
    NO_KEY,
    NO_PROJECT,
    READY,
    PlannerError,
)
from cortex.services.llm_engine.facts import Outbound
from cortex.services.llm_engine.last_word import STAYS, WORKS
from cortex.services.llm_engine.plan_draft import in_words, read_answer
from cortex.services.llm_engine.request import costs_at_most, request_for

logger = logging.getLogger(__name__)

_LEAST: Final = 3.0
"""Seconds. With less than that left, a second attempt would only cost something."""
_PAUSE: Final = (0.4, 0.9)
"""Seconds between two attempts, if the provider does not say how long. Never quite the same."""
_ABOUT_A_KEY: Final = 8.0
"""Seconds. Somebody has just pasted it and looks at the page."""
_NOT_SENT: Final = frozenset(
    {
        "budget_reached", "out_of_touch", "budget_elsewhere", "budget_unaccountable",
        "not_written_down",
    }
)  # fmt: skip
"""Why a second attempt was not made. Then the first one is told."""
_NO_MONEY: Final = MappingProxyType({"out of touch": "out_of_touch", "not yet": "budget_elsewhere"})
"""What is said if whoever keeps account has this against it. Whatever else that is, it is the limit."""
_ANSWERS: Final = frozenset({ANSWERED, "no_step"})
"""Claude has done what it was asked for."""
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
    opener: Opener | None = None
    """What it goes with."""
    took: float = 0.0
    """Seconds, until there was an answer or there would be none."""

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
    until: int
    """In nanoseconds, on the clock that goes on while the Mac sleeps. Then nobody wants it any more."""
    attempts: list[_Attempt] = field(default_factory=list)
    first: str = ""
    """What the first attempt ended with, once there is a second one."""
    waits: bool = True
    """Somebody still wants the answer."""
    over: asyncio.Event = field(default_factory=asyncio.Event)
    """It was broken off."""
    written: bool = False
    """It stands in the book."""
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


class AnthropicPlanner:
    """Turns a request into a plan. ``spending`` keeps account, and into ``book`` goes whatever is
    sent. ``heard`` is told in a word what came of each: that it works, or a reason of
    ``PlannerError``.

    To make one takes a moment: the key is looked for, and with one the SDK is loaded.
    """

    def __init__(
        self, config: LLMConfig, *, clock: Clock | None = None, spending: Spending | None = None,
        book: Book | None = None, heard: Callable[[str], object] = lambda came: None,
    ) -> None:  # fmt: skip
        self._config = config
        self._clock = clock or SYSTEM_CLOCK
        self._spending = spending
        self._heard = heard
        self._book = book
        self.route = route(config)
        self._opener: Opener | None = None
        self._refused: Opener | None = None
        """A sign-in that is over. It counts for none until there is another one."""
        self._state = NO_KEY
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
        """``ready``, or a reason why nobody can be asked. It is as old as the last look."""

        return self._state

    def reload_credentials(self) -> bool:
        """Look for what opens the provider. Returns whether there is something.

        It may take some seconds, because macOS may ask the person first.
        """

        opener: Opener | None = None
        state = NO_KEY
        try:
            opener = self.route.provider.opens.find(self._config)
        except KeychainSilent as silent:
            logger.warning("The Keychain does not say whether there is a key: %s", silent)
            state = KEYCHAIN_SILENT
        except NobodyPays:
            state = NO_PROJECT
        if ready := opener is not None and opener != self._refused:
            state = READY
        # Before the SDK is loaded: whoever looks meanwhile may find a newer key.
        self._opener, self._state = opener if ready else None, state
        if ready:
            wire.load()
        return ready

    async def ask_about_the_key(self) -> str:
        """Whether it opens the model, if the provider has a question that costs nothing: ``works``,
        a reason why not, or nothing if nobody can say. Nothing of the person's goes along."""

        opener, has_one = self._opener, self.route.provider.tells_whether_a_key_works
        if opener is None or not has_one or self._closed:
            return ""
        try:
            async with asyncio.timeout(_ABOUT_A_KEY):
                trouble = await wire.ask_about_the_key(self.route, opener.show())
        except TimeoutError:
            return "out_of_time"
        return WORKS if trouble is None else trouble.reason

    # -- one plan ----------------------------------------------------------

    async def write_plan(
        self, outbound: Outbound, *, within: float = FOR_A_CARD, unless: Unless | None = None
    ) -> InterventionPlan:
        """The plan, within so many seconds. Raises
        :class:`~cortex.services.llm_engine.client.PlannerError`.

        ``unless`` belongs to words that nobody has read. It is asked right before they leave."""

        asking = _Asking(outbound, unless, self._clock.continuous_ns() + round(within * 1e9))
        self._waiting.add(asking)
        try:
            async with asyncio.timeout(within) as limit:
                plan = await self._twice_at_most(asking, limit)
                if not self._is_late(asking):
                    return plan
        except TimeoutError:
            pass
        finally:
            asking.waits = False
            self._waiting.discard(asking)
        self._heard("out_of_time")
        raise PlannerError("out_of_time", went=asking.went, first=asking.first)

    def _is_late(self, asking: _Asking) -> bool:
        """The time of the event loop stands still while the Mac sleeps, and nothing else does."""

        return self._clock.continuous_ns() >= asking.until

    async def _twice_at_most(self, asking: _Asking, limit: asyncio.Timeout) -> InterventionPlan:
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
            if self._is_late(asking):
                raise TimeoutError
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
            against = self._spending.fits(attempt.most).why
            return Trouble(_NO_MONEY.get(against, "budget_reached"))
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
        self._pass_on(asking, attempt, ended)
        return ended

    def _pass_on(
        self, asking: _Asking, attempt: _Attempt, ended: InterventionPlan | Trouble
    ) -> None:
        """Say what came of it, unless that is about a key that is not there any more, or about nobody
        but the person. Of one that is late it was said already that it is, but a refusal is news."""

        what = ended.reason if isinstance(ended, Trouble) else ANSWERED
        asked_nobody = not attempt.departure.went and what != "no_connection"
        if asked_nobody or what == "broken_off" or attempt.opener != self._opener:
            return
        if what in STAYS or (asking.waits and not self._is_late(asking)):
            self._heard(WORKS if what in _ANSWERS else what)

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
                self._state = NO_KEY
            return Trouble(NO_KEY)
        except ConnectionError:
            return Trouble("no_connection", temporary=True)
        attempt.opener = opener
        body = request_for(self.route, asking.outbound.words)
        if asking.unless is not None and (why := asking.unless()):
            return Trouble(why)
        began = self._clock.monotonic_ns()
        try:
            return await wire.ask(self.route, shown, body, attempt.departure)
        finally:
            attempt.took = (self._clock.monotonic_ns() - began) / 1e9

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
            "Claude: ended=%s went=%s http=%s seconds=%.1f usd=%.6f model=%s cid=%s",
            came.reason if isinstance(came, Trouble) else came.stopped,
            attempt.departure.went,
            came.status if isinstance(came, Trouble) else 200,
            attempt.took,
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
            if asking.written:
                return await self._book.ends(
                    asking.outbound.name, "", micros=asking.micros + most, at_most=True
                )
            words = asking.outbound.words
            question = Question(self.route.receiver, self.model, words, read=asking.unless is None)
            await self._book.goes(asking.outbound.name, question, most)
            asking.written = True
        except Exception as error:
            logger.warning("What goes cannot be written down: %s", type(error).__name__)
            return False
        return True

    async def _note(
        self, asking: _Asking, attempt: _Attempt, came: Heard | Trouble,
        ended: InterventionPlan | Trouble,
    ) -> None:  # fmt: skip
        """What came of it. If nothing has gone, nothing of it stands there."""

        if self._book is None or not asking.written:
            return
        what, answer = ended.reason if isinstance(ended, Trouble) else ANSWERED, ""
        if asking.first and not attempt.departure.went:
            what = asking.first
        elif isinstance(came, Heard) and (not asking.waits or self._is_late(asking)):
            what = LATE
        elif isinstance(came, Heard):
            answer = in_words(ended) if isinstance(ended, InterventionPlan) else came.text or ""
        try:
            if asking.went:
                await self._book.ends(
                    asking.outbound.name, what, answer=answer[:_KEPT], micros=asking.micros,
                    at_most=asking.at_most,
                )  # fmt: skip
            else:
                await self._book.stays(asking.outbound.name)
                asking.written = False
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
        return read_answer(heard, outbound.words)
    except PlannerError as error:
        logger.info("What Claude wrote cannot be used: %s", error)
        return Trouble(error.reason, temporary=error.reason == "invalid_response")


__all__ = ["AnthropicPlanner", "Unless"]
