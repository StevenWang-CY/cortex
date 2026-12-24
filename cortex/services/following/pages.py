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
from cortex.libs.schemas.views import FocusView, SpokenView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.estimate import Said, words
from cortex.services.estimate.hard import HOLDS_MS
from cortex.services.eval.helpfulness import BREAK, Helpfulness
from cortex.services.following.findings import Findings
from cortex.services.following.following import Following
from cortex.services.presentation.breaks import tell_stopped
from cortex.services.presentation.focus import FocusFacts, Look, compose_focus
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.spoken import tell_spoken
from cortex.services.presentation.words import LOOKED_ON, Calendar
from cortex.services.suggesting.breaks import Breaks

EVERY = 5.0
"""Seconds between two looks at a page that somebody has in front of them."""
A_WHILE = 5 * 60
"""Seconds with one thing, and it is worth saying since when. Before that it is only said of
somebody who was with nothing else at all."""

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
    """``watched`` says whether others may see the screen, and ``look`` what there is to say of the
    camera."""

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        following: Following,
        findings: Findings,
        look: Callable[[], Look],
        watched: Callable[[], bool],
        chosen: Callable[[], Chosen],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._following = following
        self._findings = findings
        self._look = look
        self._watched = watched
        self._chosen = chosen
        self._before = FocusFacts(0, unknown="too little seen")
        """How it stood when somebody was there last."""

    def view(self, rev: int) -> FocusView:
        now, calendar = self._clock.unix_ms(), self._calendar()
        if self._watched():
            return FocusView(rev=rev, title=LOOKED_ON[0], text=LOOKED_ON[1])
        if not self._chosen().keyboard_and_mouse:
            return compose_focus(FocusFacts(now, on=False), calendar, rev=rev)
        word = self._following.their_word()
        facts = replace(
            self._how_it_stands(),
            now=now,
            said=None if word is None else word.at_ms,
            holds=0 if word is None else word.end_ms + HOLDS_MS,
            usual=self._following.estimate.usual_day(calendar.zone),
            finding=self._findings.told(),
            silent=[
                name for name, at in self._following.unheard().items()
                if day_of(at, calendar) == day_of(now, calendar)
            ],
            look=self._look(),
        )
        return compose_focus(facts, calendar, rev=rev)

    def _how_it_stands(self) -> FocusFacts:
        """While nobody is there it stays as it was: somebody who comes back to this page wants to
        read of the time before, and not that they were away."""

        now = self._following.estimate.now()
        if now.unknown == "nobody there":
            return self._before
        piece, long = now.piece, now.piece is not None and now.piece.seconds >= A_WHILE
        self._before = FocusFacts(
            0,
            unknown=now.unknown,
            front=self._following.name_in_front,
            since=piece.start_ms if piece is not None and (long or now.undivided == 1.0) else None,
            hard=words(now.why) if now.why is not None and not isinstance(now.why, Said) else "",
        )
        return self._before


class SpokenPage:
    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        said: Helpfulness,
        breaks: Breaks,
        watched: Callable[[], bool],
        chosen: Callable[[], Chosen],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._said = said
        self._breaks = breaks
        self._watched = watched
        self._chosen = chosen

    def view(self, rev: int) -> SpokenView:
        """A silence about something that is switched off is none."""

        if self._watched():
            return SpokenView(rev=rev)
        chosen, stopped = self._chosen(), self._breaks.stopped
        view = tell_spoken(self._said.spoken(), self._clock.unix_ms(), self._calendar(), rev=rev)
        off = {*chosen.reasons_off, *([] if chosen.offer_breaks == "now and then" else [BREAK])}
        silent = [one for one in view.silent if one.reason not in off]
        if stopped is not None and BREAK not in off:
            silent = [*(one for one in silent if one.reason != BREAK), tell_stopped(*stopped)]
        return view.model_copy(update={"silent": tuple(silent)})


__all__ = ["EVERY", "FocusPage", "Pages", "SpokenPage"]
