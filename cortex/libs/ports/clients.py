"""The programs that are connected to Cortex: its own window, browsers and editors.

Whoever has something to say to them or to ask them does it through this port, and need
not know what connects them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal, Protocol

Kind = Literal["desktop", "chrome", "edge", "vscode"]

BROWSERS: tuple[Kind, ...] = ("chrome", "edge")
EDITORS: tuple[Kind, ...] = ("vscode",)

_NAMES = {"desktop": "Cortex", "chrome": "Chrome", "edge": "Edge", "vscode": "VS Code"}
_FOR_SHORT = {
    "Visual Studio Code": "VS Code", "Visual Studio Code - Insiders": "VS Code Insiders",
}  # fmt: skip
"""What nobody calls by the whole name that it has for itself."""


def called(kind: str, program: str = "") -> str:
    """What a person calls it, by its kind and by what it says it is."""

    return _FOR_SHORT.get(program, program) or _NAMES[kind]


class Client(Protocol):
    """One browser profile, one editor window, or the desktop app."""

    @property
    def id(self) -> str:
        """Its name. It is the same after a restart of the program and of Cortex."""

    @property
    def kind(self) -> Kind: ...

    @property
    def program(self) -> str:
        """Which one of its kind it says it is: ``Cursor``. Empty if it does not say."""

    @property
    def since(self) -> int:
        """When it connected, in Unix milliseconds."""

    @property
    def open(self) -> bool:
        """It is still there. What it said last may be heard only after it has left."""

    def say(
        self, what: str, payload: Mapping[str, Any], *, answers: str | None = None
    ) -> None:
        """Send it, after everything that was said before. Nobody waits for it, and nobody
        is told whether it arrived. ``answers`` names the question, if it is an answer."""

    async def ask(
        self, what: str, payload: Mapping[str, Any] | None = None, *, within: float
    ) -> Mapping[str, Any]:
        """Send a question and wait for the answer, so many seconds at most.

        An empty answer means that it could not say, did not answer, or is gone.
        """


class Clients(Protocol):
    def connected(self, *kinds: Kind) -> Sequence[Client]:
        """Those that are there now, of these kinds or of any, the latest one first."""


__all__ = ["BROWSERS", "EDITORS", "Client", "Clients", "Kind", "called"]
