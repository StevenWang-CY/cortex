"""What an older Cortex did and this one does not, in the words for whoever comes from there. No Qt."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from cortex.services.presentation.words import LOOKED_ON, listed, number

GONE: Final = (
    "Closing sites to you by itself, and notifications. The camera is closed now. It looks while you work"
    " only if you switch that on in Settings, Camera."
)
_NAMED: Final = 6
"""So many sites are called by their names. Of more than that nobody reads the last."""


def what_has_gone(sites: Sequence[str] = (), *, others: bool | None = None) -> str:
    """``sites``: those that somebody had listed there. Which ones keep them from their work is
    nobody else's business, so they are named only if ``others`` cannot see the screen. ``None``: that
    is not known yet."""

    if not sites:
        return GONE
    alone = len(sites) == 1
    had = f"{GONE} You had {'a site' if alone else 'sites'} of your own"
    if others:
        seen = LOOKED_ON[0].removesuffix(".")
        return f"{had}. {seen}, so {'it is' if alone else 'they are'} hidden meanwhile."
    more = [f"{number(len(sites) - _NAMED)} more"] if len(sites) > _NAMED else []
    names = f": {listed([*sites[:_NAMED], *more])}" if others is False else ""
    them = "it" if alone else "them"
    return f"{had}{names}. Name {them} once more in the browser, where it says which sites wait."


__all__ = ["GONE", "what_has_gone"]
