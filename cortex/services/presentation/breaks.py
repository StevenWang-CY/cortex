"""The offer of a break, on the same card as a suggestion."""

from __future__ import annotations

from cortex.libs.schemas.views import Choice, Silence, SuggestionView
from cortex.services.presentation.words import duration, number, sentence


def tell_break(name: str, *, worked: int, ends: int, screen: bool, rev: int) -> SuggestionView:
    """``worked`` is in milliseconds. ``screen`` says whether there is one to breathe along with.

    The time they have worked is all there is to say. What it may have done to them is not.
    """

    breathe = (Choice(act="breathe", label="Breathe for five"),) if screen else ()
    return SuggestionView(
        rev=rev, id=name, phase="proposed",
        title=sentence(f"{duration(worked)} without a break"),
        text="Ten minutes, best away from the desk. Everything here stays as it is.",
        main=Choice(act="do", label="Take ten minutes"),
        asides=(*breathe, Choice(act="not_now", label="Not now")),
        ends=ends,
    )  # fmt: skip


def tell_stopped(taken: int, of: int) -> Silence:
    """So few were taken that none are offered any more, until they say otherwise."""

    some = "none" if not taken else number(taken)
    return Silence(
        reason="break", line=f"Cortex has stopped offering them. You took {some} of the last {number(of)}.",
        label="Offer them again",
    )


def gone(name: str, rev: int) -> SuggestionView:
    """Whatever had this name is to be put away."""

    return SuggestionView(rev=rev, id=name, phase="gone", title="")


__all__ = ["gone", "tell_break", "tell_stopped"]
