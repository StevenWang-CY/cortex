"""What Cortex speaks about, how often, and whether it would say anything at all. No Qt."""

from __future__ import annotations

from typing import Final

from cortex.apps.desktop_shell.views.settings.chosen import Chosen
from cortex.services.noticing.rules import Adrift, HardProblem, Name, SameError, Scattered
from cortex.services.presentation.words import duration, number


def _span(seconds: float) -> str:
    return duration(round(seconds * 1000))


REASONS: Final[tuple[tuple[Name, str, str], ...]] = (
    (
        "same error", "The same error",
        f"In sight for {_span(SameError.WAIT)} of work, or for {_span(SameError.SOON)} if you have"
        f" said that it is hard going, or for {_span(SameError.LATE)} after long work with one"
        " thing. Cortex offers the page that explains it.",
    ),
    (
        "hard problem", "A hard problem",
        f"{number(HardProblem.FAILED).capitalize()} failed attempts at one problem on LeetCode, or"
        f" {number(HardProblem.SOON)} if you have said that it is hard going or have been at it for"
        f" {_span(HardProblem.LONG)}. Cortex offers a page about the method.",
    ),
    (
        "adrift", "Somewhere else",
        f"{_span(Adrift.WAIT).capitalize()} of videos or social sites, although you said what you"
        f" are working on, or {_span(Adrift.BREAK)} after long work. Cortex offers the way back to"
        " where you were.",
    ),
    (
        "scattered", "Many pages",
        f"{number(Scattered.MANY).capitalize()} of them in {_span(Scattered.WINDOW)}, and one"
        " where you had stayed. Cortex offers to bring that one forward.",
    ),
)
"""What Cortex speaks about, by the names ``cortex/services/noticing`` has for it, and what it can
do then."""

MOST: Final = 6
"""In an hour. After it has spoken, Cortex is silent for ten minutes, so more would not fit."""


def would_speak(now: Chosen) -> bool:
    """Whether anything is left that Cortex would say by itself, breaks aside."""

    return now.suggestions and any(name not in now.reasons_off for name, *_ in REASONS)


def first_line(now: Chosen) -> tuple[str, str]:
    """The answer to what somebody came to find out, and what it means."""

    if not now.suggestions:
        return "Cortex says nothing by itself.", "Your day goes on drawing itself."
    breaks = f"It offers a break after {duration(60_000 * now.break_after_minutes)} of work."
    if not would_speak(now):
        return "Cortex has nothing to speak about.", breaks if now.breaks else (
            "Your day goes on drawing itself."
        )
    often = in_an_hour(now.suggestions_an_hour)
    times = {1: "once", 2: "twice"}.get(often, f"{number(often)} times")
    about = (
        "Only about something that happened on your screen, and only if there is one step it can"
        " take for you, and take back."
    )
    if now.breaks:
        return f"Cortex speaks at most {times} an hour, breaks aside.", f"{about} {breaks}"
    return f"Cortex speaks at most {times} an hour.", about


def in_an_hour(value: int | None) -> int:
    """Earlier versions had more, and no limit at all."""

    return MOST if value is None else min(value, MOST)


__all__ = ["MOST", "REASONS", "first_line", "in_an_hour", "would_speak"]
