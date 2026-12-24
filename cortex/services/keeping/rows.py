"""Pages somebody was on at this Mac and is not done with.

The browser tells how far they got on the pages of learning sites. A handful of the
latest are offered. Nothing of it is written down here, because the browser keeps it.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from urllib.parse import urlsplit

from pydantic import ValidationError

from cortex.libs.schemas.activity import ActivitySummary
from cortex.libs.schemas.context import TabInfo
from cortex.libs.schemas.intervention import SuggestedAction
from cortex.services.noticing.about import is_about
from cortex.services.steps import open_page

logger = logging.getLogger(__name__)

MOST = 5
DONE = 95.0
"""Percent. What follows on a page are credits and comments."""
FORGOTTEN_MS = 7 * 24 * 3_600_000
"""Whoever has not been back for a week does not mean to go on."""
_KNOWN = 50


@dataclass(frozen=True, slots=True)
class Page:
    """One page, however often somebody was on it."""

    title: str
    url: str
    detail: str
    percent: float
    seen: int
    is_video: bool = False

    @property
    def step(self) -> SuggestedAction:
        """To open it."""

        return open_page(self.url, self.title)


class Rows:
    """The pages to go on with, whichever browser they were open in. ``since`` says from when on
    they count: a browser that was not open when everything was erased still tells of older ones.
    Whoever has a ``goal`` is offered no video that has nothing to do with it."""

    def __init__(
        self, since: Callable[[], int] = lambda: 0, goal: Callable[[], str] = str
    ) -> None:
        self._since = since
        self._goal = goal
        self._pages: dict[str, Page] = {}

    def hear(self, activities: object) -> bool:
        """A browser tells of the latest pages. Says whether that is news."""

        before, known = self._pages, dict(self._pages)
        for name, page in _read(activities):
            if name not in known or page.seen >= known[name].seen:
                known[name] = page
        latest = sorted(known.items(), key=lambda item: item[1].seen, reverse=True)
        self._pages = dict(latest[:_KNOWN])
        return self._pages != before

    def latest(self, now: int) -> list[Page]:
        """What to offer, the latest first."""

        pages = sorted(self._pages.values(), key=lambda page: page.seen, reverse=True)
        since, goal = max(self._since(), now - FORGOTTEN_MS), self._goal()
        unfinished = [
            page for page in pages
            if page.percent < DONE and page.seen >= since
            and not (goal and page.is_video and not is_about(page.title, goal))
        ]
        return unfinished[:MOST]

    def known(self, tab: TabInfo) -> Page | None:
        """The page in this tab, if a browser has told its address."""

        title = " ".join(tab.title.split())[:160]
        for page in self._pages.values():
            if hashlib.sha256(page.url.encode()).hexdigest()[:16] == tab.page:
                return page
            site = urlsplit(page.url)
            if page.title == title and f"{site.scheme}://{site.netloc}" == tab.url:
                return page
        return None

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Know nothing of them once everything else is erased."""

        yield
        self._pages = {}

    async def forget_between(self, first: int, until: int) -> None:
        """Of those that somebody was on last between these two moments. The browser forgets them
        by itself."""

        self._pages = {
            name: page for name, page in self._pages.items() if not first <= page.seen < until
        }


def _read(activities: object) -> Iterable[tuple[str, Page]]:
    for told in activities if isinstance(activities, list) else ():
        try:
            visit = ActivitySummary.model_validate(told)
            site = urlsplit(visit.url)
        except (ValidationError, ValueError) as error:
            # Not what it said: that names a page.
            logger.warning("A browser described a page badly: %s", type(error).__name__)
            continue
        if site.scheme not in ("http", "https") or not site.hostname:
            continue
        yield (
            visit.content_id,
            Page(
                title=" ".join(visit.title.split())[:160] or site.hostname,
                url=visit.url,
                detail=" ".join(visit.position_description.split())[:40],
                percent=visit.completion_pct,
                seen=int(visit.last_visited),
                is_video=visit.content_type == "video",
            ),
        )


__all__ = ["MOST", "Page", "Rows"]
