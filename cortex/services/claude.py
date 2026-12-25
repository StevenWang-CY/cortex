"""Claude, in the way that is chosen at the moment, and the only two ways in which a request gets there.

*   **Read first.** Somebody has it in front of them, word for word, and sends it.
*   **Unread,** if they have said "Go ahead" to one like it
    (:mod:`~cortex.services.llm_engine.standing`). Then Cortex is more careful than they would be.
    Nothing goes if anything in it was taken for a secret, however well that was taken out, while
    others can see the screen, while Cortex is paused, or if it would only be turned away. Whether
    they still want it is asked again right before it leaves.

Somebody can switch Claude on and off, choose through whom it is asked, and put a new key into the
Keychain. Whoever asks is then built anew. That takes a moment, because the Keychain is asked and a
large library is loaded. So it is done beside everything else, and only those wait for it who want to
ask something.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from functools import partial
from typing import Any, Protocol

from cortex.application.clock import Clock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import Route, route
from cortex.libs.ports.spending import Spending, Verdict
from cortex.libs.ports.store import Store
from cortex.libs.ports.went import Book
from cortex.libs.schemas.context import EditorContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.services.keeping.record import Record
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.llm_engine.cleaning import clean, example
from cortex.services.llm_engine.client import (
    AFTER_SEND,
    CLAUDE_IS_OFF,
    FOR_A_CARD,
    READY,
    PlannerError,
)
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.llm_engine.last_word import A_QUESTION_SHOWS, AN_HOUR, STAYS, LastWord
from cortex.services.llm_engine.request import costs_at_most
from cortex.services.llm_engine.standing import Ahead

logger = logging.getLogger(__name__)


class Planner(Protocol):
    """Whoever sends a request, and makes a plan of the answer."""

    @property
    def state(self) -> str: ...
    def reload_credentials(self) -> bool: ...
    async def ask_about_the_key(self) -> str: ...
    async def write_plan(
        self, outbound: Outbound, *, within: float, unless: Callable[[], str] | None = None
    ) -> InterventionPlan: ...
    def break_off(self) -> None: ...
    async def close(self) -> None: ...


class Claude:
    """``chosen`` says how Claude is to be asked. It is read each time somebody chooses another way.
    ``code`` says whether the code in sight may go along, and ``ahead`` whether anything may go that
    nobody has read. ``changed`` hears that something else is to be said of how it goes."""

    def __init__(
        self,
        chosen: Callable[[], LLMConfig],
        clock: Clock,
        spending: Spending,
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
        *,
        store: Store,
        book: Book,
        code: Callable[[], bool],
        ahead: Ahead,
        changed: Callable[[], None] = lambda: None,
        build: Callable[..., Planner] = AnthropicPlanner,
        patience: float = FOR_A_CARD,
    ) -> None:
        self._chosen = chosen
        self._clock = clock
        self._spending = spending
        self._spawn = spawn
        self._book = book
        self._code = code
        self._ahead = ahead
        self._changed = changed
        self._build = build
        self._patience = patience
        self._planner: Planner | None = None
        self._building: asyncio.Task[object] | None = None
        self._way: Route | None = None
        self._record = Record(store, "claude", self._to_write)
        self.last = LastWord()
        """What came of the last request, also across a restart."""
        self._heard_at: float | None = None
        """When that was, in seconds. ``None``: before this start of Cortex."""

    async def load(self) -> None:
        kept = await self._record.read()
        self._way = route(self.config)
        if kept.get("about") == _about(self._way):
            self.last = LastWord(kept["came"], kept["since"])

    @property
    def config(self) -> LLMConfig:
        """How it is to be asked, whether or not whoever asks is there already."""

        return self._chosen()

    # -- whether it can be asked -------------------------------------------

    @property
    def state(self) -> str:
        """``ready``, or a reason why nobody can be asked. It is as old as the last look."""

        return CLAUDE_IS_OFF if self._planner is None else self._planner.state

    async def look_again(self) -> str:
        """The same, once whoever asks is there, and after another look for a key that was missing.
        macOS may ask the person for a password then."""

        await self.ready()
        if self._planner is not None and self._planner.state != READY:
            await asyncio.to_thread(self._planner.reload_credentials)
        return self.state

    async def ready(self) -> None:
        while (building := self._building) is not None:
            await asyncio.wait({building})

    def fits(self, outbound: Outbound | None = None) -> Verdict:
        """Whether this one can be paid, or without any, one of the usual size."""

        words = None if outbound is None else outbound.words
        return self._spending.fits(costs_at_most(self.config, words))

    # -- a request ---------------------------------------------------------

    def prepare(self, facts: Facts, editor: EditorContext | None) -> Outbound:
        return clean(facts, editor, code=self._code())

    def example(self, editor: EditorContext | None) -> Outbound:
        """One that never goes."""

        return example(editor, code=self._code())

    async def send(self, outbound: Outbound) -> InterventionPlan:
        """Somebody has read it, and wants it sent."""

        await self.ready()
        if self._planner is None:
            raise PlannerError(CLAUDE_IS_OFF)
        return await self._planner.write_plan(outbound, within=AFTER_SEND)

    async def send_unread(self, outbound: Outbound) -> InterventionPlan:
        """Nobody has. To switch Claude on is no permission for that, and whoever asks here is not the
        person: nobody looks for a key either, because macOS may ask them for a password then."""

        planner, config, standing = self._planner, self.config, self._ahead.standing()
        if planner is None:
            raise PlannerError(CLAUDE_IS_OFF)
        if standing is None:
            raise PlannerError("not_allowed")
        why_not = partial(
            self._ahead.why_not, standing, config, code=outbound.code in ("there", "made up")
        )
        if why := why_not() or ("held_a_secret" if outbound.secrets else ""):
            raise PlannerError(why)
        if planner.state != READY:
            raise PlannerError(planner.state)
        began = self._now()
        if why := await self._would_be_turned_away(planner):
            raise PlannerError(why)
        left = self._patience - (self._now() - began)
        return await planner.write_plan(outbound, within=max(0.0, left), unless=why_not)

    def break_off(self) -> None:
        """What nobody has read does not go any more, and what of it is on its way is broken off."""

        if self._planner is not None:
            self._planner.break_off()

    async def _would_be_turned_away(self, planner: Planner) -> str:
        """Why the next one would be, like the last. Whoever has sent one themselves and got an
        answer, has put in another key or has started Cortex again has given reason to think that it
        would not."""

        why, heard = self.last.came, self._heard_at
        if why not in STAYS or heard is None:
            return ""
        assert self._way is not None
        if why in A_QUESTION_SHOWS and self._way.provider.tells_whether_a_key_works:
            await self._ask_about_the_key(planner)
            return self.last.came if self.last.came in STAYS else ""
        return "" if self._now() - heard >= AN_HOUR else why

    # -- who asks ----------------------------------------------------------

    def choose(self) -> None:
        """It is switched on or off, or to be asked through somebody else."""

        if self._planner is not None:
            self._spawn(self._planner.close(), "cortex-claude-ends")
        self._planner, self._building = None, None
        # What is chosen while it is being built holds for the next one.
        config = self.config
        way, before = route(config), self._way
        if way != before:
            self._way = way
            if before is not None:
                self._know_nothing()
        if config.privacy.external_transport_enabled:
            self._building = self._spawn(self._make(config, way), "cortex-claude")
        else:
            # Whoever switches it on again wants to know how it is then.
            self._know_nothing()

    async def use_new_key(self) -> None:
        """Take the key that was kept a moment ago, and ask whoever it is for whether it works.
        Nothing of the person's goes along."""

        await self.ready()
        if (planner := self._planner) is not None:
            # What was said to the one before says nothing about this one.
            self._know_nothing()
            await asyncio.to_thread(planner.reload_credentials)
            self._changed()
            await self._ask_about_the_key(planner)

    async def _ask_about_the_key(self, planner: Planner) -> None:
        way = self._way
        if said := await planner.ask_about_the_key():
            self._hear(way, said)

    async def close(self) -> None:
        """Cortex ends. What is on its way is broken off, and what it can have cost is written
        down."""

        if self._planner is not None:
            await self._planner.close()

    async def _make(self, config: LLMConfig, way: Route) -> None:
        this, planner = asyncio.current_task(), None
        try:
            planner = await asyncio.to_thread(
                self._build, config, clock=self._clock, spending=self._spending, book=self._book,
                heard=partial(self._hear, way),
            )  # fmt: skip
        except Exception as error:
            logger.warning("Claude cannot be asked: %s", type(error).__name__)
        finally:
            if self._building is this:
                self._planner, self._building = planner, None
                self._changed()

    # -- what came of it ---------------------------------------------------

    def _hear(self, way: Route | None, came: str) -> None:
        if way != self._way:
            return
        before = self.last
        self.last = before.then(came, self._clock.unix_ms())
        if self.last.came == came:
            self._heard_at = self._now()
        if self.last != before:
            self._spawn(self._record.write(), "cortex-claude-last-word")
            self._changed()

    def _know_nothing(self) -> None:
        self._heard_at = None
        if self.last != LastWord():
            self.last = LastWord()
            self._spawn(self._record.write(), "cortex-claude-last-word")

    def _to_write(self) -> dict[str, Any]:
        assert self._way is not None
        return {"about": _about(self._way), "came": self.last.came, "since": self.last.since}

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1e9


def _about(way: Route) -> str:
    return f"{way.receiver}: {way.model_there}"


__all__ = ["Claude", "Planner"]
