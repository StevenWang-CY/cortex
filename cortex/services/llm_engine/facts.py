"""What Claude is told, the request that is made of it, and what stays here to see whether the
answer can be true.

The words in here are the person's, or come from their screen. Nothing that prints an object
prints them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from cortex.libs.schemas.context import TaskContext


@dataclass(frozen=True, slots=True)
class Facts:
    """What was noticed, in the words of the rule that noticed it."""

    headline: str = field(repr=False)
    summary: str = field(repr=False)
    reasons: tuple[str, ...] = field(repr=False)
    rule: str = ""
    """Its name. It does not go: it says in the list of what went what a request was about."""


@dataclass(frozen=True, slots=True)
class OpenTab:
    page: str
    """The first letters of a hash of its address, made by the browser."""
    title: str = field(repr=False)
    in_front: bool


@dataclass(frozen=True, slots=True)
class Here:
    """What an answer is compared with, and what a step needs to find its way on this Mac. It
    goes nowhere."""

    file: str = field(default="", repr=False)
    """The file in front of the editor, as the editor calls it, with its folders."""
    tabs: tuple[OpenTab, ...] = ()
    """In the order in which Claude is shown them, if it is."""
    sites: frozenset[str] = field(default=frozenset(), repr=False)
    """Those that their own work names, and not only the title of a page."""


@dataclass(frozen=True, slots=True)
class Outbound:
    """One request.

    Only :mod:`~cortex.services.llm_engine.cleaning` makes one. It has taken out what was not
    selected, shortened addresses and paths, and removed whatever looks like a secret. A request
    can be made from nothing else.
    """

    words: str = field(repr=False)
    """All that is said about the person and their work. These words were shown, and these go,
    however the day has gone on meanwhile."""
    context: TaskContext = field(repr=False)
    """What the words were made of. A tab or a line that Claude names has to be in here."""
    here: Here = field(default_factory=Here)
    rule: str = ""
    """What had noticed something, for the list. Empty: somebody asks of themselves."""


__all__ = ["Facts", "Here", "OpenTab", "Outbound"]
