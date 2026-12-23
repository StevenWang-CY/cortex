"""Keeps the display on for those who breathe along and touch nothing."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def display_on(why: str) -> Iterator[None]:
    """On battery, macOS switches the display off after two minutes without a touch.

    ``why`` is what it tells somebody who asks what keeps their Mac awake.
    """

    try:
        import Foundation
    except ImportError:
        yield
        return
    process = Foundation.NSProcessInfo.processInfo()
    kept = process.beginActivityWithOptions_reason_(
        Foundation.NSActivityUserInitiated | Foundation.NSActivityIdleDisplaySleepDisabled, why
    )
    try:
        yield
    finally:
        process.endActivity_(kept)
