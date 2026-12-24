"""Requests to Claude that somebody reads before they go, from "show me" to what came of it.

There are two places for one. The desktop has a window for the one that is about the suggestion on the
card, and Settings has a page for whoever asks of themselves. How it stands there is told as one
document, and every change of it is a newer one. Nothing goes from here but by the name of the very
request that somebody has read.

An example stands in the second place and never goes. Whoever says "Go ahead" to it has given the
permission that :mod:`cortex.services.llm_engine.standing` describes.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Final, Protocol

from cortex.application.clock import Clock
from cortex.libs.ports.spending import MICROS, Spending
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import ContextPreviewRequest, ContextSourceSelection, Standing
from cortex.libs.schemas.views import RequestView
from cortex.services.claude import Claude
from cortex.services.context_engine import Told
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.context_broker import PrivacyAwarePlanner
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.standing import given
from cortex.services.presentation.request import Request, changes_at, tell_request
from cortex.services.suggesting.writer import as_shown

logger = logging.getLogger(__name__)

AT_ONCE: Final = 0.4
"""Seconds. An editor may take a while to answer. Whoever has pressed something sees by then that it
is being done."""
LOOK: Final = 20.0
"""Seconds between two looks at the clock while somebody reads. A request can be sent until a certain
time of the day, and that also comes while this Mac sleeps."""
OF_THEIR_OWN: Final = ""
"""The place for a request that is about no suggestion."""

EXAMPLE: Final = Facts(
    "Here stands what Cortex has noticed, for example: The same error for eight minutes.",
    "Then what exactly it was: parser.py, line 88: 'str' object is not callable",
    ("And why it speaks of it: It appeared eight minutes ago, while you were working on parser.py.",),
)
"""If nothing is noticed at the moment."""


class Card(Protocol):
    """Where the suggestion stands that a request is about."""

    async def answer(self, name: str, plan: InterventionPlan, hands: Mapping[str, str]) -> bool:
        """Says whether it is on the card now."""

    async def read(self, name: str) -> None:
        """Nobody reads about it any more."""


@dataclass(slots=True)
class _Place:
    """What stands there."""

    request: Request
    facts: Facts | None = field(default=None, repr=False)
    """What it is about."""
    told: Told | None = field(default=None, repr=False)
    """What it was made of. A tab that Claude names has to be found again."""
    work: asyncio.Task[object] | None = None
    """Whoever prepares it, sends it, or looks at the clock."""
    watched: bool = False
    """The last document had nothing in it, because others could see."""

    def rest(self) -> None:
        if self.work is not None:
            self.work.cancel()
            self.work = None


class Asking:
    """``context`` says what somebody has in front of them, or nothing while Cortex is paused, and
    ``watched`` whether others can see this screen."""

    def __init__(
        self, clock: Clock, claude: Claude, spending: Spending, card: Card,
        *,
        context: Callable[[], Awaitable[Told | None]],
        watched: Callable[[], bool],
        say: Callable[[RequestView], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
    ) -> None:  # fmt: skip
        self._clock = clock
        self._claude = claude
        self._spending = spending
        self._card = card
        self._context = context
        self._watched = watched
        self._say = say
        self._spawn = spawn
        self._places: dict[str, _Place] = {}
        self._rev = 0

    # -- what somebody does ------------------------------------------------

    def about(self, suggestion: str, facts: Facts, kinds: ContextSourceSelection) -> None:
        """Somebody has pressed "Ask Claude" on the card. They ask about what was noticed, so that is
        always among what goes along."""

        wanted = kinds.model_copy(update={"noticed": True, "extra_context": False})
        self._spawn(self.show(wanted, facts=facts, about=suggestion), "cortex-shows-a-request")

    async def show(
        self, kinds: ContextSourceSelection, *, facts: Facts | None = None, note: str = "",
        about: str = OF_THEIR_OWN, example: bool = False,
    ) -> RequestView:  # fmt: skip
        """Make a request of what is there now, and show it. The one that stood there before can no
        longer be sent. Whoever wants another one about the same suggestion need not say again what
        it was."""

        before = self._places.pop(about, None)
        if before is not None:
            await self._take_away(before)
            facts = facts or (before.facts if about else None)
        name = f"ctx_{secrets.token_urlsafe(32)}"
        place = self._places[about] = _Place(Request("preparing", name, about, example), facts)
        place.work = making = asyncio.create_task(self._make(place, kinds, note))
        await asyncio.wait({making}, timeout=AT_ONCE)
        if not making.done() and self._is_there(place):
            self._tell(place)
            await asyncio.wait({making})
        if making.cancelled() or not self._is_there(place):
            # Something else is wanted there by now, or nothing any more.
            return self._how_it_stands(about)
        place.request, now = making.result(), self._clock.unix_ms()
        place.work = self._spawn(self._watch(place, now), "cortex-watches-a-request")
        return self._tell(place)

    async def send(self, name: str, phrase: str) -> RequestView:
        """Somebody has read this one, and it is to go. Comes back with what came of it."""

        place = self._named(name)
        if place is None or place.request.stands != "shown" or place.request.example:
            return self._compose(
                Request("failed", name, why="context_preview_missing_or_replayed", went=False)
            )
        place.rest()
        place.request = replace(place.request, stands="sending")
        self._tell(place)
        place.work = sending = asyncio.create_task(self._ask(place, phrase))
        await asyncio.wait({sending})
        if sending.cancelled() or not self._is_there(place):
            return self._how_it_stands(place.request.about)
        place.request, place.work = sending.result(), None
        if place.request.stands == "gone":
            del self._places[place.request.about]
        return self._tell(place)

    async def close(self, name: str) -> RequestView:
        """Somebody has seen enough of it, or does not want to send it. From now on nobody can."""

        place = self._named(name)
        if place is None:
            return self._compose(Request("gone", name))
        about = place.request.about
        del self._places[about]
        await self._take_away(place)
        place.request = Request("gone", name, about)
        if about:
            await self._card.read(about)
        return self._tell(place)

    async def agree(self, name: str) -> Standing | None:
        """Somebody says "Go ahead" to the example that they have in front of them. It is used up by
        that. ``None`` if it does not stand there any more, or for too long."""

        place = self._named(name)
        seen = place.request.seen if place is not None else None
        if place is None or seen is None or not place.request.example or self._watched():
            return None
        now = self._clock.unix_ms()
        if now >= seen.expires_at_unix_ms:
            return None
        await self.close(name)
        return given(seen, at=now)

    # -- what happens by itself --------------------------------------------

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

    async def _make(self, place: _Place, kinds: ContextSourceSelection, note: str) -> Request:
        """Prepare it. Nothing goes."""

        request = place.request
        nothing = replace(request, stands="nothing")
        if request.about and place.facts is None:
            return replace(nothing, why="suggestion_over")
        try:
            place.told = told = await self._context()
            if told is None:
                return replace(nothing, why="paused")
            client = await self._claude.ready()
            if not isinstance(client, PrivacyAwarePlanner):
                return replace(nothing, why="claude_is_off")
            seen = await client.preview_external_request(
                ContextPreviewRequest(
                    task_context=told.context, selection=kinds, extra_context=note
                ),
                facts=place.facts or (EXAMPLE if request.example else None), about=request.about,
            )  # fmt: skip
        except PlannerError as error:
            return replace(nothing, why=error.reason)
        except ValueError:
            return replace(nothing, why="too_long")
        except Exception:
            logger.exception("A request to Claude could not be prepared")
            return nothing
        spent, most = self._spending.spent(), (seen.costs_at_most_usd or 0) * MICROS
        fits = spent.limit is None or spent.micros + most <= spent.limit
        return replace(request, stands="shown", seen=seen, fits=fits)

    async def _ask(self, place: _Place, phrase: str) -> Request:
        request, told = place.request, place.told
        assert request.seen is not None and told is not None
        client = await self._claude.ready()
        try:
            if not isinstance(client, PrivacyAwarePlanner):
                raise PlannerError("claude_is_off")
            plan = await client.confirm_external_request(request.seen.preview_id, phrase)
        except PlannerError as error:
            return replace(request, stands="failed", why=error.reason, went=error.went)
        except Exception:
            logger.exception("A request to Claude has failed")
            return replace(request, stands="failed", why="failed")
        if request.about and place.facts is not None:
            better = as_shown(plan.model_copy(deep=True), told.context, place.facts.rule)
            if better is not None and await self._card.answer(request.about, better, told.named_by):
                return replace(request, stands="gone")
        return replace(request, stands="answered", plan=plan)

    async def _watch(self, place: _Place, told_at: int) -> None:
        """Say anew how it stands whenever that is another matter because of the time alone."""

        while (then := changes_at(place.request, told_at)) is not None:
            if (now := self._clock.unix_ms()) < then:
                await asyncio.sleep(min((then - now) / 1000 + 0.01, LOOK))
            else:
                self._tell(place)
                told_at = now

    async def _take_away(self, place: _Place) -> None:
        place.rest()
        if place.request.stands == "shown" and place.request.seen is not None:
            await self._claude.drop(place.request.seen.preview_id)

    # -- the document ------------------------------------------------------

    def _named(self, name: str) -> _Place | None:
        return next((p for p in self._places.values() if p.request.name == name), None)

    def _is_there(self, place: _Place) -> bool:
        return self._places.get(place.request.about) is place

    def _how_it_stands(self, about: str) -> RequestView:
        place = self._places.get(about)
        return self._compose(place.request if place is not None else Request("gone", about=about))

    def _tell(self, place: _Place) -> RequestView:
        place.watched = self._watched()
        view = self._compose(place.request)
        self._say(view)
        return view

    def _compose(self, request: Request) -> RequestView:
        now = self._clock.unix_ms()
        self._rev = max(self._rev + 1, now)
        return tell_request(request, now, rev=self._rev, watched=self._watched())


__all__ = ["EXAMPLE", "OF_THEIR_OWN", "Asking"]
