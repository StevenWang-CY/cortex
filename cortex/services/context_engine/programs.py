"""What the editor and the browser have in front of them.

Whoever looks asks only the program that is in front, and in it only the window. A browser
or an editor that says by itself what has come to its front is asked less often still: a
browser only if it has said something new since its last answer. So its extension can sleep
while somebody reads.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

from cortex.application.clock import Clock
from cortex.libs.ports.clients import BROWSERS, EDITORS, Client, Clients, called
from cortex.libs.schemas.context import BrowserContext, EditorContext, InFront, TaskContext
from cortex.libs.schemas.leetcode import LeetCodeContext
from cortex.services.context_engine.known import KnownPrograms

logger = logging.getLogger(__name__)

PATIENCE = 3.0
"""Seconds. Somebody else looks again soon."""

Answer = Mapping[str, Any]
Said = TypeVar("Said", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class Told:
    """What they have told at one look."""

    context: TaskContext
    named_by: Mapping[str, str]
    """Whose words these are, by what they carry out: ``browser``, ``editor``. Only they can
    find again what they named in there, a tab for example."""


class Programs:
    """The editors and browsers that are connected, and which of them is in front.

    ``in_front`` names the program that has the keyboard, as macOS does, and ``known`` says what it
    is.
    """

    def __init__(
        self, clients: Clients, in_front: Callable[[], str], clock: Clock, known: KnownPrograms
    ) -> None:
        self._clients = clients
        self._in_front = in_front
        self._clock = clock
        self._known = known
        self._fronts: dict[str, InFront] = {}
        """What each of them has said last by itself. Whoever never does is not in here."""
        self._answers: dict[str, Answer] = {}
        """What a browser has answered, until it says that something else is in front."""
        self._used: dict[str, int] = {}

    def used(self, client: Client) -> int:
        """When somebody was in this window last, as far as it has said. Unix ms."""

        return self._used.get(client.id, 0)

    # -- what they say by themselves ---------------------------------------

    def hear(self, client: Client, front: InFront) -> None:
        """Something else has come to the front in there, or it is not in front any more."""

        self._fronts[client.id] = front
        self._answers.pop(client.id, None)
        if not front.nothing:
            self._used[client.id] = self._clock.unix_ms()

    def gone(self, client: Client) -> None:
        for kept in (self._fronts, self._answers, self._used):
            kept.pop(client.id, None)

    def word(self, program: str) -> tuple[Client, InFront] | None:
        """The window of this program that says that it is in front, and what it shows. ``None`` if
        none does: it may be on its way, or nobody's business."""

        saying = [c for c in self._answering(program) if (word := self._fronts.get(c.id)) and not word.nothing]
        window = max(saying, key=self.used, default=None)
        return None if window is None else (window, self._fronts[window.id])

    def could_say(self, program: str) -> bool:
        """Whether a window of just this program is connected. Every browser made from Chromium says
        that it is Chrome, but an editor says which one it is."""

        return any(
            client.kind not in EDITORS or not client.program
            or called(client.kind, client.program) == self._known.name_of(program)
            for client in self._answering(program)
        )  # fmt: skip

    # -- asking ------------------------------------------------------------

    async def learn(self) -> None:
        """Find out what kind of program is in front, if nobody knows that yet."""

        await self._known.learn(self._in_front())

    async def look(self, goal: str = "", *, anew: bool = False) -> Told:
        """What is in front now. ``anew`` also asks a browser that has said nothing new."""

        if anew:
            self._answers.clear()
        program = self._in_front()
        return await self._ask(self._could_be_in_front(program), program, goal)

    async def everything(self, goal: str = "") -> Told:
        """What every editor and browser has in front of it, whichever is in front itself."""

        self._answers.clear()
        there = self._clients.connected(*EDITORS, *BROWSERS)
        return await self._ask(there, self._in_front(), goal)

    async def in_the_editor(self) -> EditorContext | None:
        """What the editor that somebody was in last has in front of it, whatever is in front itself."""

        there = self._clients.connected(*EDITORS)
        return (await self._ask(there, self._in_front(), "")).context.editor_context

    def rest(self) -> None:
        """Nobody looks any more. Forget what they answered."""

        self._answers.clear()

    def pause(self) -> None:
        """Nobody hears them for a while. What they have said until now may be wrong by the
        time they are heard again, so it counts as if they had never said anything."""

        self._answers.clear()
        self._fronts.clear()

    def _could_be_in_front(self, program: str) -> Sequence[Client]:
        """The one window of this program that says so. If none does, those that never say
        anything by themselves, as long as it is sure that they belong to it. What a private
        window shows is nobody's business."""

        if (word := self.word(program)) is not None:
            return [word[0]]
        if not self._known.can_be_connected(program):
            return ()
        return [client for client in self._answering(program) if client.id not in self._fronts]

    def _answering(self, program: str) -> Sequence[Client]:
        kinds = self._known.who_answers(program)
        return self._clients.connected(*kinds) if kinds else ()

    async def _ask(self, clients: Sequence[Client], program: str, goal: str) -> Told:
        answers = await asyncio.gather(*(self._answer_of(client) for client in clients))
        said = list(zip(clients, answers, strict=True))
        for client, answer in said:
            if client.kind in EDITORS and (at := _whole(answer.get("used_at_unix_ms"))):
                self._used[client.id] = max(at, self.used(client))
        front = self._known.who_answers(program)
        editor = _best(said, "editor_context", EditorContext, lambda c, _: (self.used(c), 0.0))
        browser = _best(
            said, "browser_context", BrowserContext,
            lambda c, context: (c.kind in front, _nearness(context)),
        )  # fmt: skip
        context = TaskContext(
            active_app=self._known.what_is(program),
            goal=goal,
            editor_context=editor[1] if editor else None,
            browser_context=browser[1] if browser else None,
        )
        found = {"editor": editor, "browser": browser}
        return Told(context, {name: best[0] for name, best in found.items() if best})

    async def _answer_of(self, client: Client) -> Answer:
        if (known := self._answers.get(client.id)) is not None:
            return known
        before = self._fronts.get(client.id)
        answer = await client.ask("CONTEXT_REQUEST", within=PATIENCE)
        # An editor finds errors while the same file stays in front, so it has to be asked.
        told = client.kind in BROWSERS and before is not None
        if told and answer and self._fronts.get(client.id) is before:
            self._answers[client.id] = answer
        return answer


def _best(
    answers: Sequence[tuple[Client, Answer]],
    name: str,
    form: type[Said],
    rank: Callable[[Client, Said], tuple[int, float]],
) -> tuple[str, Said] | None:
    """Whoever comes first by ``rank`` among those that answered in the right form."""

    good: list[tuple[Client, Said]] = []
    for client, said in answers:
        if not said.get(name):
            continue
        try:
            good.append((client, form.model_validate(said[name])))
        except ValidationError as error:
            logger.warning(
                "%s described itself in a form nobody knows (%d mistakes)",
                client.kind, error.error_count(),
            )  # fmt: skip
    if not good:
        return None
    client, best = max(good, key=lambda one: rank(*one))
    return client.id, best


def _nearness(said: BrowserContext) -> float:
    """Of several browsers the one with the tab that was used last."""

    ages = [tab.last_activated_ago_seconds for tab in said.all_tabs if tab.is_active]
    known = [age for age in ages if age is not None]
    return -min(known) if known else float("-inf")


def _whole(value: object) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


def _is_judged_since(before: LeetCodeContext, now: LeetCodeContext) -> bool:
    return now.problem_id == before.problem_id and (
        now.wrong_answer_count > before.wrong_answer_count or now.accepted > before.accepted
    )


class Attempts:
    """The LeetCode problem somebody is at.

    Its page reports by itself, at least every ten seconds while it can be seen.
    """

    FRESH = 60.0
    """Seconds after which nobody can say that they are still at it."""
    SITES = ("leetcode.com", "leetcode.cn")

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._heard: tuple[float, LeetCodeContext] | None = None

    def hear(self, said: object) -> bool:
        """Says whether something they have handed in was judged just now."""

        try:
            attempt = LeetCodeContext.model_validate(said)
        except ValidationError as error:
            logger.warning(
                "A LeetCode page described itself in a form nobody knows (%d mistakes)",
                error.error_count(),
            )
            return False
        before, self._heard = self._heard, (self._now(), attempt)
        return before is not None and _is_judged_since(before[1], attempt)

    def forget(self) -> None:
        self._heard = None

    def at(self, context: TaskContext) -> LeetCodeContext | None:
        """The attempt, if it was reported within the last minute and its page is in front."""

        browser = context.browser_context if context.active_app == "chrome" else None
        if self._heard is None or browser is None:
            return None
        heard, attempt = self._heard
        fresh = self._now() - heard <= self.FRESH
        return attempt if fresh and urlsplit(browser.active_tab_url).hostname in self.SITES else None

    def _now(self) -> float:
        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["Attempts", "Programs", "Told"]
