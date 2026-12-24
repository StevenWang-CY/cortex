"""What has to be asked of the Mac itself.

Nobody listens to anything. Each question but the last is answered at once. None needs a
permission, says which key it was or what is in a window, or leaves anything behind.
What macOS cannot tell is no reason against anything.
"""

from __future__ import annotations

from typing import Literal, Protocol

Opens = Literal["pages", "code", "neither"]
"""What a program is there for: to show pages of the web, or to edit source code."""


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

    def front_plays(self) -> bool:
        """The program in front does that itself. A tool that keeps the whole Mac awake is another
        one, and so is Cortex. ``False`` if it cannot tell."""

    def others_see_it(self) -> bool:
        """A display is mirrored to another one, or taken over by a program."""

    def is_covered(self) -> bool:
        """The window in front fills a whole display."""

    def about(self, program: str) -> tuple[str, Opens]:
        """What people call a program that runs, and what it opens. That is read from a file of
        it, which can take a moment."""


__all__ = ["Mac", "Opens"]
