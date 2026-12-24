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
        f"After {_span(SameError.WAIT)} of work, Cortex offers the page that explains it.",
    ),
    (
        "hard problem", "A hard problem",
        f"After {number(HardProblem.FAILED)} failed attempts on LeetCode, Cortex offers a page about"
        " the method.",
    ),
    (
        "adrift", "Videos and social sites",
        f"After {_span(Adrift.WAIT)}, or {number(round(Adrift.BREAK / 60))} of videos, Cortex offers"
        " the way back to your goal.",
    ),
    (
        "scattered", "Many pages",
        f"After {number(Scattered.MANY)} in {_span(Scattered.WINDOW)}, Cortex offers the one where you"
        " had stayed.",
    ),
)
"""What Cortex speaks about, by the names ``cortex/services/noticing`` has for it, when that is on
an ordinary day, and what it can do then. What makes it sooner or later stands with what does."""

MOST: Final = 6
"""In an hour. After it has spoken, Cortex is silent for ten minutes, so more would not fit."""


def would_speak(now: Chosen) -> bool:
    """Whether anything is left that Cortex would say by itself, breaks aside."""

    return now.suggestions and any(name not in now.reasons_off for name, *_ in REASONS)


def first_line(now: Chosen) -> tuple[str, str]:
    """The answer to what somebody came to find out, and what it means."""

    if not now.suggestions:
        return "Cortex says nothing by itself.", "Your day goes on drawing itself."
    if not would_speak(now):
        return "Cortex has nothing to speak about.", {
            "now and then": "It offers a break once a day.",
            "every": f"It offers a break after {duration(60_000 * now.break_after_minutes)} of work.",
        }.get(now.offer_breaks, "Your day goes on drawing itself.")
    often = in_an_hour(now.suggestions_an_hour)
    times = {1: "once", 2: "twice"}.get(often, f"{number(often)} times")
    # One that comes now and then is one of these times. The others somebody has set themselves.
    besides = " Regular breaks are not counted." if now.offer_breaks == "every" else ""
    return f"Cortex speaks at most {times} an hour.", (
        f"It offers one step, and nothing is done before you press.{besides}"
    )


def in_an_hour(value: int | None) -> int:
    """Earlier versions had more, and no limit at all."""

    return MOST if value is None else min(value, MOST)


__all__ = ["MOST", "REASONS", "first_line", "in_an_hour", "would_speak"]
