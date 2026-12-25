"""Distances and shapes, in pixels."""

from __future__ import annotations

from typing import Final

from cortex.apps.desktop_shell.theme.tokens import (
    BLOCK,
    BUTTON_HEIGHT,
    BUTTON_RADIUS,
    GUTTER,
    HAIR,
    MARK_RADIUS,
    SECTION,
    SHEET_RADIUS,
    SNUG,
    TIGHT,
)

ROOM: Final = (860, 640)
"""What the window offers a place that is more than one column, until somebody makes it another
size."""
MEASURE: Final = 440
"""A line of running text longer than this makes the eye lose its place."""


def round_ends(height: int) -> int:
    """The radius that makes both ends of a bar round.

    Qt's style sheets ignore a radius above half the height and draw corners.
    """

    return height // 2


__all__ = [
    "BLOCK", "BUTTON_HEIGHT", "BUTTON_RADIUS", "GUTTER", "HAIR", "MARK_RADIUS", "MEASURE", "ROOM",
    "SECTION", "SHEET_RADIUS", "SNUG", "TIGHT", "round_ends",
]
