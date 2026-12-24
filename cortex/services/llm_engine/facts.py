"""What Claude is asked about, and the request that is made of it.

The words in here are the person's, or come from their screen. Nothing that prints an object
prints them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True, slots=True)
class Facts:
    """What a rule has noticed, for somebody who may know better what helps."""

    headline: str = field(repr=False)
    question: str = field(repr=False)
    """What exactly it is, on one line."""
    step: str = field(repr=False)
    """What Cortex would do about it by itself: "open str.split in the Python docs, docs.python.org"."""

    # The rest stays here.
    rule: str = ""
    reasons: tuple[str, ...] = field(default=(), repr=False)
    """Why Cortex speaks of it. The card says so, whoever has written the rest of it."""
    file: str = field(default="", repr=False)
    """If it is about an error: where, with its folders. Only the code of this file goes along."""
    line: int = 0


Code = Literal["left out", "none", "made up", "there"]
"""What became of the code in sight: nobody has let it go along, there was none, lines that are made
up stand in its place, or it is among the words."""


@dataclass(frozen=True, slots=True)
class Outbound:
    """One request.

    Only :mod:`~cortex.services.llm_engine.cleaning` makes one. It puts in no more than it says it
    does, and takes out whatever looks like a secret. A request can be made from nothing else.
    """

    name: str = field(repr=False)
    """Whoever has it can let this one go, once. Afterwards it stands under this name in the list."""
    words: str = field(repr=False)
    """All that it says about the person and their work. These words are shown, and these go, however
    the day has gone on meanwhile."""
    code: Code = "left out"
    secrets: int = 0
    """So many were taken out."""


__all__ = ["Code", "Facts", "Outbound"]
