"""Pages somebody was on and is not done with, to go on with them.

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
from cortex.libs.schemas.views import PickUp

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

    @property
    def id(self) -> str:
        """Names exactly what is shown. After a change it is another row."""

        shown = "\n".join((self.title, self.url, self.detail))
        return hashlib.sha256(shown.encode()).hexdigest()[:16]


class Rows:
    """The pages to go on with, whichever browser they were open in. ``since`` says from when on
    they count: a browser that was not open when everything was erased still tells of older ones."""

    def __init__(self, since: Callable[[], int] = lambda: 0) -> None:
        self._since = since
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

    def shown(self, now: int, *, why_not: str | None = None) -> tuple[PickUp, ...]:
        """What to offer, the latest first. ``why_not`` says why none can be opened now."""

        return tuple(
            PickUp(id=page.id, title=page.title, detail=page.detail, href=page.url, note=why_not)
            for page in self._open(now)
        )

    def named(self, ids: Iterable[str], now: int) -> list[Page]:
        """The pages under these names, as long as they are still what was shown."""

        there = {page.id: page for page in self._open(now)}
        return [there[name] for name in dict.fromkeys(ids) if name in there]

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Know nothing of them once everything else is erased."""

        yield
        self._pages = {}

    def _open(self, now: int) -> list[Page]:
        pages = sorted(self._pages.values(), key=lambda page: page.seen, reverse=True)
        since = max(self._since(), now - FORGOTTEN_MS)
        unfinished = [page for page in pages if page.percent < DONE and page.seen >= since]
        return unfinished[:MOST]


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
            ),
        )


__all__ = ["MOST", "Page", "Rows"]
