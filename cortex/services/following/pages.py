"""The two pages of the desktop that are told for as long as somebody looks at them.

"Focus and strain" says what the estimate concludes, and "Interruptions" what became of what Cortex
has said. Both go to the windows in which they are seen, and to nobody else: at once when somebody
opens one or has pressed something on it, and then every few seconds if it says something else.
While others may see the screen, neither says anything about the person.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import NoReturn

from cortex.application.clock import Clock
from cortex.application.pace import look_again
from cortex.libs.ports.clients import Client
from cortex.libs.schemas.realtime import PageName
from cortex.libs.schemas.settings import Chosen
from cortex.libs.schemas.views import FocusView, Quieted, SpokenView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.estimate.hard import HOLDS_MS
from cortex.services.eval.helpfulness import BREAK, Helpfulness
from cortex.services.following.following import Following
from cortex.services.following.silent import Silent
from cortex.services.presentation.focus import FocusFacts, Look, compose_focus
from cortex.services.presentation.spoken import tell_spoken
from cortex.services.presentation.words import LOOKED_ON, Calendar

EVERY = 5.0
"""Seconds between two looks at a page that somebody has in front of them."""

View = FocusView | SpokenView


class Pages:
    """``pages`` says of each what it is told as, and who makes it. It is given the number of the
    document. ``look_up`` finds out what takes a moment, while somebody sees the first of them."""

    def __init__(
        self,
        clock: Clock,
        pages: Mapping[PageName, tuple[MessageType, Callable[[int], View]]],
        look_up: Callable[[], Awaitable[None]],
    ) -> None:
        self._clock = clock
        self._pages = pages
        self._look_up = look_up
        self._windows: dict[PageName, list[Client]] = {page: [] for page in pages}
        self._told: dict[PageName, View] = {}
        """What everybody knows who looks at it."""
        self._rev = 0
        self._news = asyncio.Event()

    def watch(self, window: Client, page: PageName, *, on: bool) -> None:
        """Somebody looks at it in this window, or does not any more."""

        there = [other for other in self._windows[page] if other is not window]
        self._windows[page] = [*there, window] if on and window.open else there
        if on:
            self._told.pop(page, None)
            self.tell()
            self._news.set()

    def gone(self, window: Client) -> None:
        for page in self._pages:
            self.watch(window, page, on=False)

    def tell(self) -> None:
        """Tell each that says something else than before."""

        for page, (about, make) in self._pages.items():
            if not self._windows[page]:
                continue
            self._rev = max(self._rev + 1, self._clock.unix_ms())
            view, known = make(self._rev), self._told.get(page)
            if known is not None and known == view.model_copy(update={"rev": known.rev}):
                continue
            self._told[page] = view
            for window in self._windows[page]:
                window.say(about.value, view.model_dump(mode="json"))

    async def run(self) -> NoReturn:
        while True:
            self._news.clear()
            if not any(self._windows.values()):
                await self._news.wait()
                continue
            if self._windows["focus"]:
                await self._look_up()
            self.tell()
            await look_again(EVERY, self._news)


class FocusPage:
    """``began`` says when the day began that they are at, and ``quieted`` what holds if nothing is
    measured. ``look`` says what there is to say of the camera, ``other_macs`` whether they have some,
    and ``watched`` whether others may see the screen."""

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        following: Following,
        silent: Silent,
        began: Callable[[], int],
        quieted: Callable[[], Quieted | None],
        look: Callable[[], Look],
        other_macs: Callable[[], bool],
        watched: Callable[[], bool],
        chosen: Callable[[], Chosen],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._following = following
        self._silent = silent
        self._began = began
        self._quieted = quieted
        self._look = look
        self._other_macs = other_macs
        self._watched = watched
        self._chosen = chosen

    def view(self, rev: int) -> FocusView:
        now, calendar = self._clock.unix_ms(), self._calendar()
        if self._watched():
            return FocusView(rev=rev, title=LOOKED_ON[0], text=LOOKED_ON[1])
        if not self._chosen().keyboard_and_mouse:
            return compose_focus(FocusFacts(now, on=False), calendar, rev=rev)
        stands, held = self._following.stands(), self._quieted()
        if held is None and stands.unknown == "paused":
            # Somebody has just pressed "Resume", and nobody has looked again yet.
            stands = replace(stands, unknown="too little seen")
        word, began = self._following.their_word(), self._began()
        last = max((piece.end_ms for piece in self._following.pieces(began, now)), default=None)
        facts = replace(
            stands,
            now=now,
            quieted=held,
            said=None if word is None else word.at_ms,
            holds=0 if word is None else word.end_ms + HOLDS_MS,
            last=last,
            mostly=self._silent.most_since(last or began),
            other_macs=self._other_macs(),
            usual=self._following.estimate.usual_day(calendar.zone),
            silent=self._silent.not_connected(),
            look=self._look(),
        )
        return compose_focus(facts, calendar, rev=rev)


class SpokenPage:
    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        spoken: Helpfulness,
        watched: Callable[[], bool],
        chosen: Callable[[], Chosen],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._spoken = spoken
        self._watched = watched
        self._chosen = chosen

    def view(self, rev: int) -> SpokenView:
        """A silence about something that is switched off is none, and neither is one about breaks
        for whoever has asked to be told of them."""

        if self._watched():
            return SpokenView(rev=rev)
        chosen, spoken = self._chosen(), self._spoken.spoken()
        off = {*chosen.reasons_off, *([] if chosen.offer_breaks == "now and then" else [BREAK])}
        silent = [one for one in spoken.silent if one.reason not in off]
        return tell_spoken(
            replace(spoken, silent=silent), self._clock.unix_ms(), self._calendar(), rev=rev
        )


__all__ = ["EVERY", "FocusPage", "Pages", "SpokenPage"]
