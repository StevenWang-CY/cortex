"""Distances and shapes, in pixels."""

from __future__ import annotations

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


def round_ends(height: int) -> int:
    """The radius that makes both ends of a bar round.

    Qt's style sheets ignore a radius above half the height and draw corners.
    """

    return height // 2


__all__ = [
    "BLOCK", "BUTTON_HEIGHT", "BUTTON_RADIUS", "GUTTER", "HAIR", "MARK_RADIUS", "SECTION",
    "SHEET_RADIUS", "SNUG", "TIGHT", "round_ends",
]
