"""All that Cortex does with Claude, joined: whoever asks, whoever reads before it goes, what went,
and how that stands.

The rest of Cortex says when nothing may go any more, and asks whether somebody can be shown what
Claude would get. Nobody else has to know that there are four modules behind it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, Final

from cortex.application.clock import Clock
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import route
from cortex.libs.ports.spending import Spending
from cortex.libs.ports.store import Store
from cortex.libs.schemas.context import EditorContext
from cortex.libs.schemas.settings import Chosen
from cortex.libs.schemas.views import ClaudeView, RequestView, WentView
from cortex.services.asking import Asking, Card
from cortex.services.claude import Claude, Planner
from cortex.services.keeping.settings import claude_as_chosen
from cortex.services.llm_engine.client import READY
from cortex.services.llm_engine.standing import OTHERS_CAN_SEE, PAUSED, Ahead
from cortex.services.presentation.claude import How, tell_claude
from cortex.services.presentation.request import Fate, tell_ahead, tell_went, withheld
from cortex.services.presentation.words import Calendar
from cortex.services.suggesting.writer import ClaudeWriter
from cortex.storage.database import SQLiteDatabase
from cortex.storage.went_store import WentStore

_WHO_IS_ASKED: Final = frozenset({"claude", "claude_terms", "claude_through", "bedrock_region"})
"""Whoever asks is another one after a change of these."""


class AboutClaude:
    """``chosen`` says what the person has chosen, and ``config`` what the program goes by where they
    have not. ``paused`` and ``watched``, whether others can see this screen, keep back what nobody
    has read. ``editor`` says what somebody has in front of them there, ``fate`` what became of a
    suggestion, and ``has_window`` whether there is a window to read in. ``tell`` is for the page in
    Settings, and ``say`` for a request that somebody reads."""

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        config: LLMConfig,
        *,
        chosen: Callable[[], Chosen],
        spending: Spending,
        store: Store,
        database: SQLiteDatabase,
        card: Card,
        paused: Callable[[], bool],
        watched: Callable[[], bool],
        editor: Callable[[], Awaitable[EditorContext | None]],
        fate: Callable[[str], Fate | None],
        has_window: Callable[[], bool],
        tell: Callable[[ClaudeView], None],
        say: Callable[[RequestView], None],
        changed: Callable[[], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
        planner: Callable[..., Planner],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._chosen = chosen
        self._spending = spending
        self._paused = paused
        self._watched = watched
        self._fate = fate
        self._has_window = has_window
        self._tell = tell
        self._changed = changed
        self.went = WentStore(database, clock)
        self.claude = Claude(
            lambda: claude_as_chosen(chosen(), config), clock, spending, spawn, store=store,
            book=self.went, code=lambda: chosen().claude_code,
            ahead=Ahead(lambda: chosen().claude_ahead, self._in_the_way),
            changed=self._stands_otherwise, build=planner,
        )  # fmt: skip
        self.writer = ClaudeWriter(self.claude, clock)
        """Asks before a suggestion comes, if somebody has said "Go ahead"."""
        self.asking = Asking(
            clock, self.claude, card, code=lambda: chosen().claude_code, editor=editor,
            watched=watched, spawn=spawn, say=say,
        )  # fmt: skip

    # -- what holds ----------------------------------------------------------

    def settings_changed(self, names: frozenset[str]) -> None:
        if names & _WHO_IS_ASKED:
            self.asking.forget()
            self.claude.choose()
        if names & {*_WHO_IS_ASKED, "claude_ahead"}:
            self.nothing_unread()
        if "claude_code" in names:
            self.asking.make_anew()
        if names & {"claude_ahead", "dollars_a_day"}:
            self._stands_otherwise()

    def nothing_unread(self) -> None:
        """What goes to Claude without having been read has to stay now, and what came back of it is
        thrown away."""

        self.claude.break_off()
        self.writer.forget()

    def may_be_asked(self) -> bool:
        """Somebody can be shown what Claude would get, and can send that."""

        return self.claude.state == READY and self._has_window() and not self.claude.fits().refuses

    def _in_the_way(self) -> str:
        """Why nothing may go at this moment that nobody has read."""

        if self._paused():
            return PAUSED
        return OTHERS_CAN_SEE if self._watched() else ""

    # -- what there is to say --------------------------------------------------

    async def look_again(self) -> ClaudeView:
        """How it stands, after another look for a key that was missing."""

        await self.claude.look_again()
        return self._view()

    def notes(self) -> dict[str, str]:
        """What there is to say about settings that hold, by their names."""

        given = self._chosen().claude_ahead
        if given is None:
            return {}
        return {"claude_ahead": tell_ahead(given, self._clock.unix_ms(), self._calendar())}

    async def what_went(self, forget: bool) -> WentView:
        """In the last seven days. ``forget`` erases that first."""

        if forget:
            # What waits for its second attempt would go without standing there.
            self.nothing_unread()
            await self.went.forget()
        if self._watched():
            return withheld()
        return tell_went(
            await self.went.of_the_week(), self._fate, self._clock.unix_ms(), self._calendar()
        )

    def _view(self) -> ClaudeView:
        how = How(
            route(self.claude.config), self.claude.state, self.claude.last, self._spending.spent(),
            self.claude.fits(), ahead=self._chosen().claude_ahead is not None,
        )  # fmt: skip
        return tell_claude(how, self._clock.unix_ms(), self._calendar())

    def _stands_otherwise(self) -> None:
        """Whoever has its page before them sees how it stands now."""

        if self._chosen().claude:
            self._tell(self._view())
        self._changed()


__all__ = ["AboutClaude"]
