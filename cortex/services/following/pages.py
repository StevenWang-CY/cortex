"""The three pages of the desktop that are told for as long as somebody looks at them.

"Focus and strain" says what the estimate concludes, "Camera" what the camera sees, and
"Interruptions" what became of what Cortex has said. They go to the windows in which they are seen,
and to nobody else: at once when somebody opens one or has pressed something on it, and then every few
seconds if it says something else. While others may see the screen, none says anything about the
person.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import NoReturn

from pydantic import BaseModel

from cortex.application.clock import Clock
from cortex.application.pace import look_again
from cortex.libs.ports.clients import Client
from cortex.libs.schemas.realtime import PageName
from cortex.libs.schemas.settings import Chosen
from cortex.libs.schemas.views import CameraView, FocusView, Quieted, SpokenView
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.estimate.hard import HOLDS_MS
from cortex.services.eval.helpfulness import BREAK, Helpfulness
from cortex.services.following.following import Following
from cortex.services.following.silent import Silent
from cortex.services.presentation.camera import CameraFacts, Look, compose_camera
from cortex.services.presentation.focus import FocusFacts, TaughtFacts, compose_focus
from cortex.services.presentation.seen_day import SeenFacts
from cortex.services.presentation.spoken import tell_spoken
from cortex.services.presentation.words import LOOKED_ON, Calendar
from cortex.services.watching import KINDS, Learning, Sight, Standing, Taught, Usual, known

EVERY = 5.0
"""Seconds between two looks at a page that somebody has in front of them."""

View = CameraView | FocusView | SpokenView


class Pages:
    """``pages`` says of each what it is told as, and who makes it. It is given the number of the
    document. ``look_up`` finds out what takes a moment, while somebody sees the page "Camera", and
    ``shown`` hears whether anybody does."""

    def __init__(
        self,
        clock: Clock,
        pages: Mapping[PageName, tuple[MessageType, Callable[[int], View]]],
        look_up: Callable[[], Awaitable[None]],
        shown: Callable[[bool], None] = lambda on: None,
    ) -> None:
        self._clock = clock
        self._pages = pages
        self._look_up = look_up
        self._shown = shown
        self._windows: dict[PageName, list[Client]] = {page: [] for page in pages}
        self._told: dict[PageName, View] = {}
        """What everybody knows who looks at it."""
        self._rev = 0
        self._news = asyncio.Event()

    def watch(self, window: Client, page: PageName, *, on: bool) -> None:
        """Somebody looks at it in this window, or does not any more."""

        there = [other for other in self._windows[page] if other is not window]
        self._windows[page] = [*there, window] if on and window.open else there
        if page == "camera":
            self._shown(bool(self._windows[page]))
        if on:
            self._told.pop(page, None)
            self.tell()
            self._news.set()

    def gone(self, window: Client) -> None:
        for page in self._pages:
            self.watch(window, page, on=False)

    def say(self, page: PageName, about: MessageType, said: BaseModel) -> None:
        """Something that is only for whoever has this page in front of them just now."""

        for window in self._windows[page]:
            window.say(about.value, said.model_dump(mode="json"))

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
            if self._windows["camera"]:
                await self._look_up()
            self.tell()
            await look_again(EVERY, self._news)


class FocusPage:
    """``began`` says when the day began that they are at, and ``quieted`` what holds if nothing is
    measured. ``other_macs`` says whether they have some, and ``watched`` whether others may see the
    screen."""

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        following: Following,
        silent: Silent,
        began: Callable[[], int],
        quieted: Callable[[], Quieted | None],
        learning: Learning,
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
        self._learning = learning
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
        word, began = self._following.said_last(), self._began()
        last = max((piece.end_ms for piece in self._following.pieces(began, now)), default=None)
        facts = replace(
            stands,
            now=now,
            quieted=held,
            said=None if word is None or word.answer == "not one thing" else (word.answer, word.at_ms),
            holds=word.end_ms + HOLDS_MS if word is not None and word.answer == "hard" else 0,
            last=last,
            mostly=self._silent.most_since(last or began),
            other_macs=self._other_macs(),
            usual=self._following.estimate.usual_day(calendar.zone),
            silent=self._silent.not_connected(),
            taught=_taught(self._learning.taught),
            looks_hard=self._learning.hard_since,
        )
        return compose_focus(facts, calendar, rev=rev)


def _taught(taught: Taught) -> TaughtFacts:
    return TaughtFacts(
        taught.told, taught.open, taught.of, taught.right, taught.simple, taught.camera
    )


class CameraPage:
    """``look`` says what there is to say of the camera in general, ``stands`` how it is with it while
    they work, and ``sight`` what it sees and has seen. ``began`` says when the day began that they are
    at."""

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        paused: Callable[[], bool],
        look: Callable[[], Look],
        stands: Callable[[], Standing],
        sight: Sight,
        began: Callable[[], int],
        watched: Callable[[], bool],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._paused = paused
        self._look = look
        self._stands = stands
        self._sight = sight
        self._usual = Usual(sight, calendar)
        self._began = began
        self._watched = watched
        self.shows_face = False
        """Nobody else sees the screen, so the points may be drawn."""

    def view(self, rev: int) -> CameraView:
        self.shows_face = not self._watched()
        if not self.shows_face:
            return CameraView(rev=rev, title=LOOKED_ON[0], text=LOOKED_ON[1])
        now, stands, seen, began = self._clock.unix_ms(), self._stands(), self._sight.now(), self._began()
        rows = self._sight.between(began, now + 1)
        facts = CameraFacts(
            now=now, paused=self._paused(), look=self._look(),
            at_work=stands.on, is_open=stands.since is not None, closed=stands.closed, why=stands.why,
            there=seen.there, looks_away=seen.looks_away, pulse=seen.pulse, breathing=seen.breathing,
            today=SeenFacts(
                now, began, {kind: known(rows, kind) for kind in KINDS}, self._usual.before(began)
            ),
        )  # fmt: skip
        return compose_camera(facts, self._calendar(), rev=rev)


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


__all__ = ["EVERY", "CameraPage", "FocusPage", "Pages", "SpokenPage"]
