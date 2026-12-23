"""The offer of a break, on the same card as a suggestion."""

from __future__ import annotations

from cortex.libs.schemas.views import Choice, SuggestionView
from cortex.services.presentation.words import MINUTE_MS, count, sentence


def tell_break(
    name: str, *, worked_minutes: int, seconds: int, ends: int, screen: bool, rev: int
) -> SuggestionView:
    """``screen`` says whether there is a breathing screen to open."""

    return SuggestionView(
        rev=rev, id=name, phase="proposed",
        title=sentence(f"{count(worked_minutes, 'minute')} of work"),
        text="You wanted to be told about a break.",
        main=Choice(act="do", label="Take a break") if screen else None,
        note=sentence(count(max(1, seconds * 1000 // MINUTE_MS), "minute")) if screen else "",
        asides=(Choice(act="not_now", label="Not now"),),
        ends=ends,
    )  # fmt: skip


def gone(name: str, rev: int) -> SuggestionView:
    """Whatever had this name is to be put away."""

    return SuggestionView(rev=rev, id=name, phase="gone", title="")


__all__ = ["gone", "tell_break"]
