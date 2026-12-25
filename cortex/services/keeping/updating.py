"""What versions up to 0.6 have kept in another way, taken over once after the update.

What they had in files goes into the database in :mod:`cortex.storage.legacy_migrator`. This here
has an owner by now, and only that one can take it: the days, what a day had cost, and what somebody
does not want to hear about. Whatever cannot be written down is taken over at the next start.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from types import MappingProxyType

from cortex.libs.ports.spending import MICROS
from cortex.libs.ports.store import Store
from cortex.services.consent.ladder import ConsentLadder
from cortex.services.keeping.day import Day
from cortex.services.keeping.session_files import SessionFiles
from cortex.services.keeping.settings import Settings
from cortex.services.noticing.rules import Name
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)

COSTS = "cost_ledger.json"
"""In the folder for settings."""
_LINE = "line"
"""Under this name it is noted that the days were taken over. An erasing does not reach it, so what
somebody has erased does not come back with the next start."""
_HAS_TO_OFFER: Mapping[Name, frozenset[str]] = MappingProxyType(
    {
        "same error": frozenset({"open_url", "search_error"}),
        "hard problem": frozenset({"open_url"}),
        "adrift": frozenset({"highlight_tab", "resume_last_active_file"}),
        "scattered": frozenset({"highlight_tab"}),
    }
)


async def take_over_days(day: Day, sessions: SessionFiles, lasting: Store, now: int) -> None:
    """They have kept sessions, and drew no days."""

    if await lasting.get_json(_LINE) is not None:
        return
    try:
        await day.take_over(await sessions.before_the_line())
        await lasting.set_json(_LINE, {"since": now})
    except StorageError as error:
        logger.warning("The days from before the update come with the next start: %s", error)


async def take_over_costs(
    add: Callable[[int], Awaitable[None]], folder: Path, now: int
) -> None:
    """They added up in a file what a day had cost. An update does not fill up the limit of the day
    on which it comes."""

    ledger = folder / COSTS
    try:
        if micros := _spent(ledger, now):
            await add(micros)
    except StorageError as error:
        logger.warning("What was spent before the update is not counted yet: %s", error)
        return
    # Nobody reads it any more. If somebody has locked it, it stays.
    with suppress(OSError):
        ledger.unlink()


async def take_over_reasons(consent: ConsentLadder, settings: Settings) -> None:
    """What could be switched off were kinds of steps, such as opening a page. A step is never the
    reason to speak, so now it is the reasons that can be switched off. Whoever had switched off
    every kind of step that a reason has to offer never heard of it, and that stays so."""

    off = {kind for kind, on in (await consent.kinds()).items() if not on}
    if not off:
        return
    silent = [reason for reason, steps in _HAS_TO_OFFER.items() if steps <= off]
    if silent:
        nobody_chose, known = settings.nothing_chosen, settings.now.reasons_off
        await settings.change({"reasons_off": (*known, *(r for r in silent if r not in known))})
        # A window up to 0.6 may still have to say what somebody has chosen there.
        settings.nothing_chosen = nobody_chose
        if not settings.written:
            return
    for kind in sorted(off):
        await consent.switch(kind, on=True)


def _spent(ledger: Path, now: int) -> int:
    """What was written down there for today, in millionths of a dollar."""

    try:
        days = json.loads(ledger.read_text(encoding="utf-8"))
        days = days.get("days", days)
        today = datetime.fromtimestamp(now / 1000).date().isoformat()
        return round(float(days.get(today, {}).get("total_usd", 0.0)) * MICROS)
    except FileNotFoundError:
        return 0
    except (OSError, ValueError, AttributeError, TypeError) as error:
        logger.warning("What was spent before the update cannot be read: %s", error)
        return 0


__all__ = ["COSTS", "take_over_costs", "take_over_days", "take_over_reasons"]
