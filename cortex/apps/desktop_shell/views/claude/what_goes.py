"""What somebody lets go along with a request.

What there is of each kind Cortex finds by itself, on this Mac. A window says only which of them
may go.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from cortex.libs.schemas.privacy import ContextSourceSelection
from cortex.services.presentation.request import KINDS, NOTE, NOTICED

LONGEST_NOTE: Final = 2_000


@dataclass(frozen=True, slots=True)
class Choice:
    """The kinds of things, by their names, and a note for this one request."""

    kinds: frozenset[str] = frozenset()
    note: str = ""

    @property
    def words(self) -> str:
        """The note as it goes."""

        return self.note.strip()[:LONGEST_NOTE]

    @property
    def selection(self) -> dict[str, bool]:
        """As a ``ContextSourceSelection``."""

        chosen = {kind.id: kind.id in self.kinds for kind in KINDS}
        return ContextSourceSelection.model_validate(chosen | {NOTE: bool(self.words)}).model_dump()

    def letter(self) -> dict[str, Any]:
        """For Cortex. Nothing that is on the screen is in it."""

        return {"selection": self.selection, "extra_context": self.words}


__all__ = ["KINDS", "LONGEST_NOTE", "NOTE", "NOTICED", "Choice"]
