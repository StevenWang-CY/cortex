"""What somebody does not want to hear about, from before that could be said as it is meant.

What could be switched off once were kinds of steps, such as opening a page. A step is never the
reason to speak, so now it is the reasons that can be switched off. Whoever had switched off every
kind of step that a reason has to offer never heard of it, and that stays so.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from cortex.services.consent.ladder import ConsentLadder
from cortex.services.keeping.settings import Settings
from cortex.services.noticing.rules import Name

_HAS_TO_OFFER: Mapping[Name, frozenset[str]] = MappingProxyType(
    {
        "same error": frozenset({"open_url", "search_error"}),
        "hard problem": frozenset({"open_url"}),
        "adrift": frozenset({"highlight_tab", "resume_last_active_file"}),
        "scattered": frozenset({"highlight_tab"}),
    }
)


async def take_over_kinds(consent: ConsentLadder, settings: Settings) -> None:
    """Once after an update. Whatever cannot be written down is taken over at the next start."""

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


__all__ = ["take_over_kinds"]
