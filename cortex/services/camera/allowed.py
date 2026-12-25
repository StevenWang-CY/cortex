"""Whether the camera may be opened now, and if not, why, in words for the person.

It is asked before the camera is opened and every second while it is open. What cannot be
told counts as a reason against it.
"""

from __future__ import annotations

from typing import Literal, Protocol

Permission = Literal["granted", "refused", "not asked"]

NEARLY_EMPTY, LOW = 0.1, 0.3
"""Of the battery. Below the first the camera stays closed also for somebody who has just
asked for it, and below the second for everything else."""


class Facts(Protocol):
    """What has to be known first. Each of these is asked anew every time, from a thread that
    is not the daemon's own, and has to answer at once."""

    def paused(self) -> bool:
        """Cortex is paused, here or on another Mac."""

    def locked(self) -> bool:
        """The screen is locked, asleep or another user's."""

    def lid_closed(self) -> bool: ...

    def on_a_call(self) -> bool:
        """The microphone is in use."""

    def in_use(self) -> bool:
        """A program uses a camera. This is not asked while Cortex does."""

    def saving_power(self) -> bool:
        """Low Power Mode is on."""

    def too_warm(self) -> bool:
        """macOS asks its programs to do less, because the Mac is warm."""

    def battery(self) -> float | None:
        """How full it is, up to 1. ``None``: it is not needed, or there is none."""

    def permission(self) -> Permission:
        """What the person has told macOS about Cortex and the camera. This is not asked
        while it is open: macOS takes it away by itself."""


def why_not(facts: Facts, *, asked_for: bool, is_open: bool = False) -> str | None:
    """A reason against the camera, as a sentence, or ``None``.

    ``asked_for``: the person has just pressed something that needs it. Then macOS may ask
    them for the permission, and what only spares the battery is no reason.
    """

    try:
        return _reason(facts, asked_for, is_open)
    except Exception:
        return "Cortex can’t tell whether it may use the camera."


def _reason(facts: Facts, asked_for: bool, is_open: bool) -> str | None:
    if facts.paused():
        return "Cortex is paused."
    if facts.locked():
        return "The screen is locked."
    if facts.lid_closed():
        return "The lid is closed."
    if facts.on_a_call():
        return "You are on a call."
    if not is_open:
        if facts.in_use():
            return "Another program is using the camera."
        permission = facts.permission()
        if permission == "refused":
            return "macOS doesn’t let Cortex use the camera."
        if permission == "not asked" and not asked_for:
            return "You haven’t allowed Cortex to use the camera."
    if facts.too_warm():
        return "This Mac is too warm."
    left = facts.battery()
    if left is not None and left < (NEARLY_EMPTY if asked_for else LOW):
        return "The battery is nearly empty." if left < NEARLY_EMPTY else "The battery is low."
    if facts.saving_power() and not asked_for:
        return "Low Power Mode is on."
    return None
