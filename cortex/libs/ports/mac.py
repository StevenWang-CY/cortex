"""What has to be asked of the Mac itself.

Nobody listens to anything. Each question is answered at once and without a permission,
says nothing about which key it was or what is in a window, and leaves nothing behind.
What macOS cannot tell is no reason against anything.
"""

from __future__ import annotations

from typing import Protocol


class Mac(Protocol):
    def since_input(self) -> float | None:
        """Seconds since the last key, click, turn of the wheel or movement of the pointer,
        without those for which the Mac slept. ``None`` if it cannot tell."""

    def since_hands(self) -> float | None:
        """The same without the pointer. It also moves when somebody bumps into the desk."""

    def in_use(self) -> bool:
        """Whether somebody could be looking: the display is awake, and the screen is neither
        locked nor given to another user."""

    def in_front(self) -> str:
        """The program that has the keyboard, as macOS names it: ``com.apple.Terminal``.
        Empty if it cannot tell."""

    def listeners(self) -> frozenset[str] | None:
        """The programs that listen to a microphone, as macOS names them, but for those that write
        down what somebody says. ``None``: one may listen, and it cannot tell which."""

    def something_plays(self) -> bool:
        """A program keeps the display awake: a film, slides or a call."""

    def others_see_it(self) -> bool:
        """A display is mirrored to another one, or taken over by a program."""

    def is_covered(self) -> bool:
        """The window in front fills a whole display."""


__all__ = ["Mac"]
