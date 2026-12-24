"""Going on where somebody left off: here, or at another of their Macs.

All rows to go on with come from here. First stands what :mod:`cortex.services.following.onward`
knows: where somebody wanted to begin, and where they left their goal. Then come the pages they are
not done with, and what was open at the Mac they were at before.

The Mac somebody is at says to the others what they have open, if they share that: five pages, and
the file with the line they are in. It does so once their hands rest, now and then while they do not,
and before the lid is closed. Only the latest of it exists, and only for a day. It is sealed for their
own Macs, a page has no address with anything in it that is not needed to open it, and a file is
named by its place in a repository, and never by its place on a disk.

On the Mac they come to it is a few of these rows. Nothing opens by itself, and no Mac opens
anything on another one. A press names exactly the rows that were on the screen. It is one permission
for these steps, and all of them can be taken back.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, NoReturn
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cortex.application.clock import Clock
from cortex.application.pace import look_again
from cortex.libs.ports.clients import BROWSERS, EDITORS, Client, Clients
from cortex.libs.schemas.intervention import SuggestedAction
from cortex.libs.schemas.views import OpenFile, OpenPage, PickUp, WorkspaceReport
from cortex.link.driver import Shut
from cortex.link.service import LinkService
from cortex.services.following import Onward, WhyNot
from cortex.services.keeping.rows import Rows
from cortex.services.presentation.facts import Begin
from cortex.services.sharing import Sharing
from cortex.services.steps import a_line, open_file, open_page
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)

MOST: Final = 6
"""Rows. No surface shows more."""
PAGES: Final = 5
RESTS: Final = 15.0
"""Seconds without a touch after which somebody may just be getting up."""
AT_LEAST_EVERY: Final = 120.0
"""Seconds. Somebody may also close the lid in the middle of a word."""
IN_USE, AWAY = 10.0, 30.0
"""Seconds between two looks."""
PATIENCE: Final = 1.5
"""Seconds that a program has to say what is open in it."""
_JUST_CAME: Final = 30 * 60_000
"""So long after somebody has sat down here it is only about what they come from."""
_NAMES_A_PAGE: Final = frozenset(
    {"v", "list", "p", "id", "page", "title", "t", "f", "item", "article", "abstract_id"}
)
"""Parameters with which sites say which page it is. The browser takes all others away."""
_NAMES_A_PLACE: Final = re.compile(r"(slide=id\.[\w.-]+|scrollTo=[\w-]+|page=\d+)?", re.ASCII)
_VERSION: Final = 1


class _File(BaseModel):
    """Where the cursor stood."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    repository: str = Field(pattern=r"^[0-9a-f]{32}$")
    """What these Macs call it between themselves. Whoever has it open knows which one is meant."""
    path: str = Field(min_length=1, max_length=1_024)
    line: int = Field(ge=1)
    branch: str = Field("", max_length=200)


class _Workspace(BaseModel):
    """What travels. A newer Cortex may say more, and that is left aside."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    v: int = Field(ge=1)
    pages: tuple[OpenPage, ...] = Field((), max_length=PAGES)
    file: _File | None = None


@dataclass(frozen=True, slots=True)
class Row:
    """Something to go on with, as it is shown, and the step that opens it."""

    title: str
    detail: str
    seen: int
    step: SuggestedAction | None
    """``None``: it cannot be opened here."""
    why_not: str = ""

    @property
    def id(self) -> str:
        """Names exactly what is shown. After a change it is another row."""

        what = "" if self.step is None else f"{self.step.target}\n{self.step.metadata}"
        shown = "\n".join((self.title, self.detail, what))
        return hashlib.sha256(shown.encode()).hexdigest()[:16]

    @property
    def address(self) -> str | None:
        """Of a page."""

        return self.step.target if self.step and self.step.action_type == "open_url" else None


class Handoff:
    """``idle`` says for how many seconds nobody has touched this Mac, and ``used`` when somebody
    was in a window last. While ``paused`` says so, no program is asked anything, and the Mac neither.
    ``why_not`` says what stands in the way of opening something here now. ``came`` says since when
    somebody is here, if anybody is, and ``so_far`` has the others told how long that is by now."""

    def __init__(
        self,
        link: LinkService,
        sharing: Sharing,
        clients: Clients,
        onward: Onward,
        pages: Rows,
        clock: Clock,
        *,
        idle: Callable[[], float | None],
        paused: Callable[[], bool],
        used: Callable[[Client], int],
        came: Callable[[], int | None],
        so_far: Callable[[], None],
        why_not: Callable[[], WhyNot],
        changed: Callable[[], None],
        spawn: Callable[[Coroutine[Any, Any, object], str], asyncio.Task[object]],
    ) -> None:
        self._link = link
        self._sharing = sharing
        self._clients = clients
        self._onward = onward
        self._pages = pages
        self._clock = clock
        self._idle = idle
        self._paused = paused
        self._used = used
        self._came = came
        self._so_far = so_far
        self._why_not = why_not
        self._changed = changed
        self._spawn = spawn
        self._said: dict[str, Any] | None = None
        self._said_at: float | None = None
        """What the others were told last, and when, in seconds of the clock that nobody sets."""
        self._news = asyncio.Event()
        self._open_here: dict[str, str] = {}
        """The repositories that are open in an editor here, by what the Macs call them."""
        self._gone_on_with = 0
        """The date of an offer from which somebody has opened something. After that it is one
        thing among others."""

    # -- what is open here -------------------------------------------------------

    async def run(self) -> NoReturn:
        while True:
            self._news.clear()
            again: float | None = AWAY
            try:
                again = await self.look()
            except Exception as error:
                logger.warning("What is open here is told later: %s", type(error).__name__)
            if again is None:
                await self._news.wait()
            else:
                await look_again(again, self._news)

    def look_now(self) -> None:
        """Somebody has pressed a switch or Pause, or the link stands otherwise now."""

        self._news.set()

    async def look(self) -> float | None:
        """Tell the others what is open, if it is time. Says after how many seconds to come back, or
        nothing if there is no reason to before something happens."""

        if not self._may_tell():
            await self._take_back()
            return None
        if self._paused():
            return None
        idle, now, said = self._idle(), self._now(), self._said_at
        if idle is None:
            return AWAY
        if self._link.offers != self._said:
            said = None  # It never came there, or somebody has been at another Mac since.
        news = said is None or now - idle > said
        if news and (idle >= RESTS or said is None or now - said >= AT_LEAST_EVERY):
            await self.tell()
        return IN_USE if idle < 60.0 else AWAY

    async def tell(self) -> None:
        """Ask the programs, and tell the others, if this is the Mac that somebody is at."""

        if self._paused() or not self._may_tell() or not self._link.may_offer:
            return
        at, workspace = self._now(), await self._what_is_open()
        # A pause may have been pressed meanwhile, or the switch.
        if not self._paused() and self._may_tell() and await self._link.left_off(workspace):
            self._said, self._said_at = workspace, at

    async def tell_before_sleep(self) -> None:
        """The lid is being closed. macOS waits, but not for long. How long somebody was here comes
        first: whoever goes on at another Mac has had no break, and without the last minutes it
        would look like one."""

        self._so_far()
        try:
            async with asyncio.timeout(1.0):
                await self._sharing.settle()
                await self.tell()
        except (TimeoutError, Shut, StorageError) as error:
            logger.warning("What is open here was not told before sleep: %s", type(error).__name__)

    def _may_tell(self) -> bool:
        return self._link.is_open and self._sharing.shares("workspace") and bool(self._link.others())

    async def _take_back(self) -> None:
        """Somebody shares this no longer."""

        self._said = self._said_at = None
        if self._link.offers is not None:
            await self._link.left_off(None)

    def forget(self) -> None:
        """Everything is erased. The link has taken back what was offered."""

        self._open_here = {}
        self._said = self._said_at = None

    async def _what_is_open(self) -> dict[str, Any]:
        reports = await self._ask()
        pages: dict[str, OpenPage] = {}
        for page in sorted((p for _, said in reports for p in said.pages), key=lambda p: -p.seen):
            if _is_clean(page.url):
                pages.setdefault(page.url, page)
        files = [
            (self._used(client), said.file) for client, said in reports
            if said.file is not None and _step_to(said.file) is not None
        ]  # fmt: skip
        told: dict[str, Any] = {
            "v": _VERSION, "pages": [page.model_dump() for page in [*pages.values()][:PAGES]]
        }  # fmt: skip
        if files:
            _, file = max(files, key=lambda one: one[0])
            told["file"] = {
                "repository": self._name(file.repository), "path": file.path, "line": file.line,
                "branch": file.branch,
            }  # fmt: skip
        return told

    async def _ask(self) -> list[tuple[Client, WorkspaceReport]]:
        """What each program says. What makes no sense is not passed on."""

        there = self._clients.connected(*BROWSERS, *EDITORS)
        answers = await asyncio.gather(
            *(client.ask("WORKSPACE_REPORT", within=PATIENCE) for client in there)
        )
        found = []
        for client, answer in zip(there, answers, strict=True):
            try:
                found.append((client, WorkspaceReport.model_validate(dict(answer))))
            except ValidationError as error:
                logger.warning(
                    "%s described what is open in a form nobody knows (%d mistakes)",
                    client.kind, error.error_count(),
                )  # fmt: skip
        return found

    def _name(self, repository: str) -> str:
        return self._link.label(f"repository/{repository.casefold()}")

    # -- what was open there -------------------------------------------------------

    def look_soon(self) -> None:
        """An editor has come or gone, another Mac has told something new, or a pause is over."""

        if self._link.offered() is not None and not self._paused():
            self._spawn(self.look_what_is_open_here(), "cortex-what-is-open")
        self._changed()

    async def look_what_is_open_here(self) -> None:
        names = {name for _, said in await self._ask() for name in _repositories(said)}
        known = {self._name(name): name for name in names}
        if known != self._open_here:
            self._open_here = known
            self._changed()

    # -- the rows ------------------------------------------------------------------

    def rows(self, now: int) -> tuple[tuple[PickUp, ...], str | None]:
        """The most important first, and the Mac they are from, if all of them can be opened here at
        once and are from the same. Whoever has just come from there has that, and before it only
        where they have said themselves that they want to begin."""

        there, mac = self._all(now)
        own = self._onward.rows(now, only_chosen=mac is not None)
        known = {row.href for row in own if row.href}
        others = [row for row in there if row.address not in known]
        shown = tuple(
            PickUp(
                id=row.id, title=row.title, detail=row.detail, href=row.address,
                note=row.why_not or None,
            )
            for row in others
        )  # fmt: skip
        at_once = others and not own and not any(row.why_not for row in others)
        return (*own, *shown)[:MOST], mac if at_once else None

    def begin(self) -> Begin | None:
        """Where tomorrow could begin."""

        return self._onward.begin()

    async def take(self, ids: Iterable[str]) -> list[SuggestedAction]:
        """What opens the rows under these names, as long as they are still what was shown. Whatever
        cannot be opened here is none of them."""

        names = list(dict.fromkeys(ids))
        rows, mac = self._all(self._clock.unix_ms())
        there = {row.id: row.step for row in rows if row.step is not None}
        found = [there[name] for name in names if name in there]
        if found and mac is not None and (offer := self._link.offered()) is not None:
            self._gone_on_with = offer.at_ms
        return [*await self._onward.take(names), *found]

    def _all(self, now: int) -> tuple[list[Row], str | None]:
        """Whoever has just come from another Mac wants to go on with what was there. Later it is
        one thing among others."""

        here = [
            self._page(page.title, page.detail, page.url, page.seen)
            for page in self._pages.latest(now)
        ]
        offer = self._link.offered()
        left = _read(offer.workspace) if offer is not None and offer.workspace else None
        if offer is None or left is None:
            return here[:MOST], None
        there = [self._page(p.title, p.detail, p.url, p.seen) for p in left.pages]
        if left.file is not None:
            there.insert(0, self._file(left.file, offer.at_ms))
        came = self._came()
        just_came = came is None or (came > offer.at_ms and now - came < _JUST_CAME)
        if there and just_came and self._gone_on_with != offer.at_ms:
            return there[:MOST], self._link.called(offer.mac) or None
        known = {row.address for row in there}
        rows = [*there, *(row for row in here if row.address not in known)]
        return sorted(rows, key=lambda row: -row.seen)[:MOST], None

    def _page(self, title: str, detail: str, url: str, seen: int) -> Row:
        return Row(title, detail, seen, open_page(url, title), self._why_not().page or "")

    def _file(self, file: _File, seen: int) -> Row:
        title, detail = a_line(file.path, file.line), f"on {file.branch}" if file.branch else ""
        repository = self._open_here.get(file.repository)
        why_not = self._why_not().file or ""
        if repository is None:
            return Row(title, detail, seen, None, why_not or "Open its project in the editor first")
        step = _step_to(file.model_copy(update={"repository": repository}))
        if step is None:
            return Row(title, detail, seen, None, "This file has no place in its project")
        return Row(title, detail, seen, step, why_not)

    def _now(self) -> float:
        return self._clock.continuous_ns() / 1_000_000_000


def _read(workspace: Mapping[str, Any]) -> _Workspace | None:
    try:
        return _Workspace.model_validate(workspace)
    except ValidationError as error:
        logger.warning("Another Mac has described what was open badly (%d mistakes)", error.error_count())
        return None


def _step_to(file: _File | OpenFile) -> SuggestedAction | None:
    """What opens it, or nothing if it is not named by its place in a repository. One that leads out
    of that, or begins at the root of a disk, is neither opened nor told of."""

    try:
        return open_file(file.repository, file.path, file.line)
    except ValidationError:
        return None


def _repositories(said: WorkspaceReport) -> Sequence[str]:
    return (*said.repositories, *((said.file.repository,) if said.file is not None else ()))


def _is_clean(address: str) -> bool:
    """Whether there is nothing in it that is not known to say which page it is. A browser that has
    not seen to that is an older one, and then this page does not go."""

    try:
        parts = urlsplit(address)
        named = {name for name, _ in parse_qsl(parts.query, keep_blank_values=True)}
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc
        and named <= _NAMES_A_PAGE and _NAMES_A_PLACE.fullmatch(parts.fragment) is not None
    )  # fmt: skip


__all__ = ["MOST", "Handoff", "Row"]
