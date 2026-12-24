"""Asks Claude for one plan, within a time and within a sum of money.

*   **Two attempts at most.** What may pass by itself is tried once more: a connection that was
    not there, too many requests, an answer that cannot be used. It has to be likely that the
    second one is over in time, and it has to be paid like the first.
*   **A limit on money.** The most that a request can cost is set aside before it leaves, and
    what it has cost takes its place afterwards. If nobody can say what that was, it stays at the
    most. If nobody keeps account, nothing is sent.
*   **Whoever stops waiting still pays.** A request that has left goes on to its end after its
    caller has given up, because only its answer says what it costs. The answer itself is thrown
    away. A request that has not left by then does not leave any more.
*   **Whoever is closed is silent.** What is on its way is broken off, nothing is tried once more,
    and nobody is asked again.
*   **Every error says whether something went,** in any of the attempts.
"""

from __future__ import annotations

import asyncio
import logging
import random
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Final

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm import wire
from cortex.libs.llm.google import NobodyPays, SignedOut
from cortex.libs.llm.keys import Opener
from cortex.libs.llm.models import MODELS, cost
from cortex.libs.llm.providers import route
from cortex.libs.llm.wire import Departure, Heard, KeyAnswer, Trouble
from cortex.libs.logging.correlation import get_correlation_id
from cortex.libs.ports.spending import MICROS, Spending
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
from cortex.services.llm_engine.plan_draft import read_answer
from cortex.services.llm_engine.request import costs_at_most, request_for

logger = logging.getLogger(__name__)

_LEAST: Final = 3.0
"""Seconds. With less than that left, a second attempt would only cost something."""
_PAUSE: Final = (0.4, 0.9)
"""Seconds between two attempts, if the provider does not say how long. Never quite the same."""
_ABOUT_A_KEY: Final = 8.0
"""Seconds. Somebody has just pasted it and looks at the page."""
_NOT_PAID: Final = frozenset({"budget_reached", "budget_unaccountable"})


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


@dataclass(slots=True)
class _Asking:
    """What has happened so far to somebody who asks."""

    attempts: list[_Attempt] = field(default_factory=list)
    first: str = ""

    @property
    def went(self) -> bool:
        return any(attempt.departure.went for attempt in self.attempts)


class AnthropicPlanner:
    """Turns what the broker lets out into a plan. ``spending`` keeps account.

    To make one takes a moment: the key is looked for, and with one the SDK is loaded.
    """

    def __init__(self, config: LLMConfig, *, spending: Spending | None = None) -> None:
        self._config = config
        self._spending = spending
        self.route = route(config)
        self._opener: Opener | None = None
        self._refused: Opener | None = None
        """A sign-in that is over. It counts for none until there is another one."""
        self._state = TRANSPORT_CREDENTIALS_MISSING
        self._on_the_way: dict[asyncio.Task[Heard | Trouble], _Attempt] = {}
        self._closed = asyncio.Event()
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
        # Before the SDK is loaded: whoever looks meanwhile may find a newer key.
        self._opener, self._state = opener if ready else None, state
        if ready:
            wire.load()
        return ready

    async def does_the_key_work(self) -> KeyAnswer:
        """Ask the provider, if it has a question that costs nothing. Nothing of the person's goes
        along."""

        opener, has_one = self._opener, self.route.provider.tells_whether_a_key_works
        if opener is None or not has_one or self._closed.is_set():
            return "unknown"
        try:
            async with asyncio.timeout(_ABOUT_A_KEY):
                return await wire.ask_about_the_key(self.route, opener.show())
        except TimeoutError:
            return "no_answer"

    # -- one plan ----------------------------------------------------------

    async def write_plan(
        self, outbound: Outbound, *, within: float = FOR_A_CARD
    ) -> InterventionPlan:
        """The plan, within so many seconds. Raises
        :class:`~cortex.services.llm_engine.client.PlannerError`."""

        asking = _Asking()
        try:
            async with asyncio.timeout(within) as limit:
                return await self._twice_at_most(outbound, asking, limit)
        except TimeoutError:
            pass
        raise PlannerError("out_of_time", went=asking.went, first=asking.first)

    async def _twice_at_most(
        self, outbound: Outbound, asking: _Asking, limit: asyncio.Timeout
    ) -> InterventionPlan:
        first = await self._once(outbound, asking)
        if isinstance(first, InterventionPlan):
            return first
        pause = 0.0 if first.reason == "invalid_response" else random.uniform(*_PAUSE)
        pause = max(pause, first.after)
        ends = limit.when() or 0.0
        if first.temporary and asyncio.get_running_loop().time() + pause + _LEAST <= ends:
            asking.first = first.reason
            with suppress(TimeoutError):
                await asyncio.wait_for(self._closed.wait(), pause)
            second = await self._once(outbound, asking)
            if isinstance(second, InterventionPlan):
                return second
            if second.reason not in _NOT_PAID:
                raise PlannerError(second.reason, went=asking.went, first=first.reason)
        raise PlannerError(first.reason, went=asking.went)

    async def _once(self, outbound: Outbound, asking: _Asking) -> InterventionPlan | Trouble:
        if self._closed.is_set():
            return Trouble("broken_off")
        attempt = _Attempt(costs_at_most(self._config, outbound.words))
        asking.attempts.append(attempt)
        carrying = asyncio.create_task(self._carry(outbound, attempt), name="cortex-claude-asks")
        self._on_the_way[carrying] = attempt
        carrying.add_done_callback(self._on_the_way.pop)
        try:
            heard = await asyncio.shield(carrying)
        except asyncio.CancelledError:
            if not attempt.departure.went:
                # Nobody waits any more, so what has not left yet stays here.
                attempt.break_off()
            raise
        if isinstance(heard, Trouble):
            return heard
        try:
            return read_answer(heard, outbound)
        except PlannerError as error:
            logger.info("What Claude wrote cannot be used: %s", error)
            return Trouble(error.reason, temporary=error.reason == "invalid_response")

    # -- one request -------------------------------------------------------

    async def _carry(self, outbound: Outbound, attempt: _Attempt) -> Heard | Trouble:
        """Set the money aside, send the request, and settle what it has cost. It does so in a
        task of its own, which goes on if nobody waits for it any more."""

        if self._spending is None or (reserved := await self._reserve(attempt.most)) is None:
            return Trouble("budget_unaccountable")
        if not reserved:
            return Trouble("budget_reached")
        came: Heard | Trouble = Trouble("broken_off")
        try:
            if attempt.wanted:
                attempt.sending = asyncio.current_task()
                came = await self._send(outbound, attempt)
        except asyncio.CancelledError:
            pass
        except Exception as error:
            logger.error("Cortex could not ask Claude: %s", type(error).__name__)
            came = Trouble("failed", may_cost=True)
        finally:
            attempt.sending = None
            await self._settle(attempt, came)
        return came

    async def _send(self, outbound: Outbound, attempt: _Attempt) -> Heard | Trouble:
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
        body = request_for(self.route, outbound.words)
        return await wire.ask(self.route, shown, body, attempt.departure)

    async def _reserve(self, most: int) -> bool | None:
        """``None`` if it cannot be written down. Then it is as if nobody kept account."""

        assert self._spending is not None
        try:
            return await self._spending.reserve(most)
        except Exception as error:
            logger.warning("Nobody can say what was spent: %s", type(error).__name__)
            return None

    async def _settle(self, attempt: _Attempt, came: Heard | Trouble) -> None:
        price = self._price(attempt, came)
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

    def _price(self, attempt: _Attempt, came: Heard | Trouble) -> int:
        """What it has cost, or the most that it can have cost if nobody can say."""

        if not attempt.departure.went:
            return 0
        if isinstance(came, Heard):
            if came.used is None:
                return attempt.most
            return cost(self.route.model, came.used, share=self.route.place.share)
        return attempt.most if came.may_cost or came.reason == "broken_off" else 0

    async def close(self) -> None:
        """Nobody asks this one any more. Whatever is on its way is broken off. Its price is not
        known then, so it counts at the most it can have been."""

        self._closed.set()
        carrying = dict(self._on_the_way)
        for attempt in carrying.values():
            attempt.break_off()
        await asyncio.gather(*carrying, return_exceptions=True)


__all__ = ["AnthropicPlanner"]
