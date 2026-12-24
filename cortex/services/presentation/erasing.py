"""What somebody reads before they erase a day. Nobody can take that back."""

from __future__ import annotations

from collections.abc import Sequence


def about_a_day(
    *, is_today: bool, goal_stays: bool, others: Sequence[str], copies: bool, then: Sequence[str]
) -> str:
    """What goes, and where. ``others`` are the Macs that are told of it, by their names, and ``then``
    is what holds for those that cannot do it now. ``copies``: some that were made of everything since
    that day are still there. Nobody can take a day out of one, so they go whole."""

    where = "on this Mac"
    if others:
        where += f" and on {others[0] if len(others) == 1 else 'your other Macs'}"
    said = [
        f"Its hours{' until now' if is_today else ''}, its goals, every suggestion, what was estimated"
        f" and what went to Claude are erased for good, {where}."
    ]
    if goal_stays:
        said.append("The goal you have now stays.")
    if copies:
        said.append("Copies from before an update go with it: they hold this day, too.")
    return " ".join([*said, *then])


__all__ = ["about_a_day"]
