"""Requests to Claude that somebody reads, from "show me" to what came of it.

There are two places for one. The desktop has a window for the one about the suggestion on the card,
and Settings has a page for the example. How it stands there is told as one document, and every change
of it is a newer one. Nothing goes from here but by the name of the very request that somebody has
read, and an example never does. Whoever says "Go ahead" to it has given the permission that
:mod:`cortex.services.llm_engine.standing` describes.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field, replace
from typing import Any, Final, Protocol

from cortex.application.clock import Clock
from cortex.libs.llm.providers import route
from cortex.libs.schemas.context import EditorContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import Standing
from cortex.libs.schemas.views import RequestAct, RequestView
from cortex.services.claude import Claude
from cortex.services.llm_engine.client import READY, PlannerError
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.request import costs_at_most
from cortex.services.llm_engine.standing import given
from cortex.services.presentation.request import Request, Seen, tell_request

logger = logging.getLogger(__name__)

AT_ONCE: Final = 0.4
"""Seconds. An editor may take a while to answer. Whoever has pressed something sees by then that it
is being done."""
LOOK: Final = 20.0
"""Seconds between two looks at the clock while somebody reads. A request can be sent until a certain
time of the day, and that also comes while this Mac sleeps."""
THE_EXAMPLE: Final = ""
"""Its place. It is about no suggestion."""


class Card(Protocol):
    """Where the suggestion stands that a request is about."""

    async def answer(self, name: str, plan: InterventionPlan, request: str) -> bool:
        """Says whether it is on the card now."""

    async def read(self, name: str) -> None:
        """Nobody reads about it any more."""


@dataclass(slots=True)
class _Place:
    """What stands there."""

    request: Request
    facts: Facts | None = field(default=None, repr=False)
    """What it is about. The example is about nothing that has happened."""
    work: asyncio.Task[object] | None = None
    """Whoever prepares it, sends it, or looks at the clock."""
    watched: bool = False
    """The last document had nothing in it, because others could see."""

    def rest(self) -> None:
        if self.work is not None:
            self.work.cancel()
            self.work = None


class Asking:
    """``editor`` says what somebody has in front of them there, or nothing while Cortex is paused, and
    is asked only if the code may go along. ``watched`` says whether others can see this screen."""

    def __init__(
        self, clock: Clock, claude: Claude, card: Card,
        *,
        code: Callable[[], bool],
        editor: Callable[[], Awaitable[EditorContext | None]],
        watched: Callable[[], bool],
        say: Callable[[RequestView], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
    ) -> None:  # fmt: skip
        self._clock = clock
        self._claude = claude
        self._card = card
        self._code = code
        self._editor = editor
        self._watched = watched
        self._say = say
        self._spawn = spawn
        self._places: dict[str, _Place] = {}
        self._rev = 0

    # -- what somebody does ------------------------------------------------

    def about(self, suggestion: str, facts: Facts) -> None:
        """Somebody has pressed "Ask Claude" on the card."""

        self._begin(suggestion, facts)

    async def press(self, act: RequestAct) -> None:
        """What takes long is done beside everything else: a pause does not wait for it."""

        match act.act:
            case "show":
                self._begin(act.about)
            case "send":
                self._spawn(self.send(act.id, act.about), "cortex-asks-claude")
            case "close":
                await self.close(act.about)

    def _begin(self, about: str, facts: Facts | None = None) -> None:
        """Its place is taken at once, so that whoever closes it in the next moment has closed it."""

        self._spawn(self._show(self._take_place(about, facts)), "cortex-shows-a-request")

    async def show(self, about: str, facts: Facts | None = None) -> RequestView:
        """Make a request of what is there now, and show it. The one that stood there before can no
        longer be sent. Whoever wants another one about the same suggestion need not say again what
        it was."""

        return await self._show(self._take_place(about, facts))

    def _take_place(self, about: str, facts: Facts | None) -> _Place:
        before = self._places.pop(about, None)
        if before is not None:
            before.rest()
            facts = facts or before.facts
        rule = facts.rule if facts is not None else ""
        place = self._places[about] = _Place(Request("preparing", about=about, rule=rule), facts)
        return place

    async def _show(self, place: _Place) -> RequestView:
        about = place.request.about
        if not self._is_there(place):
            return self._how_it_stands(about)
        place.work = making = asyncio.create_task(self._make(place))
        await asyncio.wait({making}, timeout=AT_ONCE)
        if not making.done() and self._is_there(place):
            self._tell(place)
            await asyncio.wait({making})
        if making.cancelled() or not self._is_there(place):
            # Something else is wanted there by now, or nothing any more.
            return self._how_it_stands(about)
        place.request = making.result()
        place.work = self._spawn(self._watch(place), "cortex-watches-a-request")
        return self._tell(place)

    async def send(self, name: str, about: str) -> RequestView:
        """Somebody has read this one, and it is to go. Comes back with what came of it."""

        place = self._named(name)
        if place is None or place.request.stands != "shown" or not place.request.about:
            view = self._compose(Request("failed", name, about, why="not_there", went=False))
            self._say(view)
            return view
        place.rest()
        place.request = replace(place.request, stands="sending")
        self._tell(place)
        place.work = sending = asyncio.create_task(self._ask(place))
        await asyncio.wait({sending})
        if sending.cancelled() or not self._is_there(place):
            return self._how_it_stands(place.request.about)
        place.request, place.work = sending.result(), None
        if place.request.stands == "gone":
            del self._places[place.request.about]
        return self._tell(place)

    async def close(self, about: str) -> None:
        """Somebody has seen enough of what stands there, or does not want to send it. From now on
        nobody can."""

        if (place := self._places.pop(about, None)) is None:
            return
        place.rest()
        place.request = Request("gone", place.request.name, about)
        if about:
            await self._card.read(about)
        self._tell(place)

    async def agree(self, name: str) -> Standing | None:
        """Somebody says "Go ahead" to the example that they have in front of them. It is used up by
        that. ``None`` if it does not stand there any more, or for too long."""

        place, now = self._named(name), self._clock.unix_ms()
        seen = place.request.seen if place is not None else None
        if place is None or seen is None or place.request.about or self._watched() or now >= seen.until:
            return None
        await self.close(THE_EXAMPLE)
        return given(self._claude.config, code=seen.outbound.code != "left out", at=now)

    # -- what happens by itself --------------------------------------------

    def make_anew(self) -> None:
        """Something else may go along now, so whoever reads one sees how it is from here on."""

        for about, place in tuple(self._places.items()):
            if place.request.stands in ("preparing", "shown"):
                self._begin(about)

    def forget(self) -> None:
        """Cortex is paused, Claude is another one by now, or everything is erased. What is on its
        way goes to its end, and nobody waits for it."""

        places, self._places = self._places, {}
        for place in places.values():
            place.rest()
            place.request = Request("gone", place.request.name, place.request.about)
            self._tell(place)

    def look_again(self) -> None:
        """Others may see this screen now, or no longer."""

        watched = self._watched()
        for place in tuple(self._places.values()):
            if place.watched != watched:
                self._tell(place)

    @property
    def stands_there(self) -> bool:
        """Somebody has a request in front of them, or is about to."""

        return bool(self._places)

    def documents(self) -> tuple[RequestView, ...]:
        """How it stands everywhere, for a window that has just come."""

        return tuple(self._compose(place.request) for place in self._places.values())

    # -- one request -------------------------------------------------------

    async def _make(self, place: _Place) -> Request:
        """Prepare it. Nothing goes."""

        request, claude = place.request, self._claude
        nothing = replace(request, stands="nothing")
        if request.about and place.facts is None:
            return replace(nothing, why="not_there")
        if (state := await claude.look_again()) != READY:
            return replace(nothing, why=state)
        try:
            editor = await self._editor() if self._code() else None
            outbound = claude.example(editor) if place.facts is None else claude.prepare(place.facts, editor)
        except Exception:
            logger.exception("A request to Claude could not be prepared")
            return nothing
        config = claude.config
        seen = Seen(
            outbound, route(config), costs_at_most(config, outbound.words), claude.fits(outbound),
            self._clock.unix_ms() + config.privacy.preview_ttl_seconds * 1000,
        )  # fmt: skip
        return replace(request, stands="shown", name=outbound.name, seen=seen)

    async def _ask(self, place: _Place) -> Request:
        request = place.request
        assert request.seen is not None and place.facts is not None
        if self._clock.unix_ms() >= request.seen.until:
            return replace(request, stands="failed", why="too_late", went=False)
        try:
            plan = await self._claude.send(request.seen.outbound)
        except PlannerError as error:
            return replace(request, stands="failed", why=error.reason, went=error.went)
        except Exception:
            logger.exception("A request to Claude has failed")
            return replace(request, stands="failed", why="failed")
        if await self._card.answer(request.about, plan, request.name):
            return replace(request, stands="gone")
        return replace(request, stands="failed", why="suggestion_over", went=True)

    async def _watch(self, place: _Place) -> None:
        """Its time is over at some moment, although nothing has happened."""

        seen = place.request.seen
        while seen is not None and (left := seen.until - self._clock.unix_ms()) > 0:
            await asyncio.sleep(min(left / 1000 + 0.01, LOOK))
        if seen is not None:
            self._tell(place)

    # -- the document ------------------------------------------------------

    def _named(self, name: str) -> _Place | None:
        return next((p for p in self._places.values() if name and p.request.name == name), None)

    def _is_there(self, place: _Place) -> bool:
        return self._places.get(place.request.about) is place

    def _how_it_stands(self, about: str) -> RequestView:
        place = self._places.get(about)
        return self._compose(place.request if place is not None else Request("gone", about=about))

    def _tell(self, place: _Place) -> RequestView:
        # Asked once: what is remembered here has to be what the document goes by.
        place.watched = watched = self._watched()
        view = self._compose(place.request, watched)
        self._say(view)
        return view

    def _compose(self, request: Request, watched: bool | None = None) -> RequestView:
        now = self._clock.unix_ms()
        self._rev = max(self._rev + 1, now)
        watched = self._watched() if watched is None else watched
        return tell_request(request, now, rev=self._rev, watched=watched)


__all__ = ["THE_EXAMPLE", "Asking"]
