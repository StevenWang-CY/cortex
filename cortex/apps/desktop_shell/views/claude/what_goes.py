"""What goes to Claude: the kinds of things that may, and one request, word for word.

What there is of a kind Cortex finds by itself, on this Mac. A window says only which of them
may go, and shows what came of it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from cortex.libs.schemas.privacy import ContextPreviewResponse, ContextSourceSelection
from cortex.services.presentation.words import count


@dataclass(frozen=True, slots=True)
class Kind:
    """One kind of thing that may go along, and what exactly that is."""

    id: str
    name: str
    help: str


KINDS: Final = (
    Kind(
        "noticed", "What Cortex noticed",
        "The words on the card: what happened, and why it speaks of it.",
    ),
    Kind("user_goal", "Your goal", "In your own words."),
    Kind(
        "editor_metadata", "Where you are in a file",
        "The name of the file, without its folder, that of the function, and the numbers of the"
        " lines with errors.",
    ),
    Kind(
        "editor_content", "Code and errors",
        "The code in sight, at most 3,000 letters of it, and up to three errors.",
    ),
    Kind(
        "browser_metadata", "Open tabs",
        "Titles and sites of at most thirty of them, and what you have searched for. Never the"
        " whole address.",
    ),
    Kind(
        "workspace_aggregates", "What is in front",
        "Only whether that is the editor, the browser or another program.",
    ),
)
"""In the order in which they help Claude. All are off until somebody chooses them."""

NOTE: Final = "extra_context"
"""The seventh kind has no switch of its own: it goes if there is a note."""
LONGEST_NOTE: Final = 2_000


@dataclass(frozen=True, slots=True)
class Choice:
    """What somebody lets go along."""

    kinds: frozenset[str] = frozenset()
    note: str = ""

    @property
    def is_empty(self) -> bool:
        return not self.kinds and not self.words

    @property
    def words(self) -> str:
        """The note as it goes."""

        return self.note.strip()[:LONGEST_NOTE]

    @property
    def selection(self) -> ContextSourceSelection:
        chosen = {kind.id: kind.id in self.kinds for kind in KINDS}
        return ContextSourceSelection.model_validate(chosen | {NOTE: bool(self.words)})

    def letter(self) -> dict[str, Any]:
        """For Cortex: which kinds, and the note. Nothing that is on the screen is in it."""

        return {"selection": self.selection.model_dump(), "extra_context": self.words}


# -- a request that can be read ---------------------------------------------


@dataclass(frozen=True, slots=True)
class Became:
    """What became of one kind that was chosen."""

    name: str
    text: str


@dataclass(frozen=True, slots=True)
class Prepared:
    """One request. It has a name, which is good for one sending of exactly these words."""

    id: str
    phrase: str
    words: str
    """All that Cortex tells about the person and their work, exactly as it would go."""
    receiver: str
    model: str
    rules: str
    """How long the receiver keeps it, as far as anybody can say from here."""
    rules_at: str
    until: int
    """When its name is no longer good, in Unix milliseconds."""
    kinds: tuple[Became, ...]
    selection: ContextSourceSelection


def read(payload: Mapping[str, Any]) -> Prepared:
    """What Cortex has prepared. Raises ``ValueError`` if it is not to be understood."""

    seen = ContextPreviewResponse.model_validate(payload)
    return Prepared(
        id=seen.preview_id, phrase=seen.confirmation_phrase, words=seen.outbound_user_prompt,
        receiver=seen.retention.destination, model=seen.model, rules=seen.retention.summary,
        rules_at=str(seen.retention.documentation_url), until=seen.expires_at_unix_ms,
        kinds=_became(seen), selection=seen.selection,
    )


def first_line(prepared: Prepared, *, going: bool) -> tuple[str, str]:
    """What somebody has before them, and to whom it goes. ``going``: it has just been sent."""

    whole = "Every word about you and your work"
    with_it = "Only Cortex’s own instructions go with it, the same for everybody"
    if going:
        return "This is on its way to Claude.", (
            f"{whole}. {with_it}. It goes to {prepared.receiver}, and {prepared.model} reads it."
        )
    return "This is what Claude would get.", (
        f"{whole}, and nothing has gone yet. {with_it}. It would go to {prepared.receiver}, and"
        f" {prepared.model} would read it."
    )


def time_left(milliseconds: int) -> tuple[str, int]:
    """What there is to say about it, and after how many milliseconds that is no longer true.

    Nobody is hurried as long as there is more than a minute.
    """

    if milliseconds > 60_000:
        return "", milliseconds - 60_000
    if milliseconds > 10_000:
        return "Less than a minute is left to send it.", milliseconds - 10_000
    return "A few seconds are left to send it.", milliseconds


def kind_of(field_path: str) -> str:
    """Which kind a field of a request belongs to."""

    if field_path in ("editor_context.visible_code", "editor_context.diagnostics[].message"):
        return "editor_content"
    return {
        "noticed": "noticed", "active_app": "workspace_aggregates", "goal": "user_goal",
        "editor_context": "editor_metadata", "browser_context": "browser_metadata", NOTE: NOTE,
    }.get(field_path.partition(".")[0], "")


def _became(seen: ContextPreviewResponse) -> tuple[Became, ...]:
    found = []
    for name, id in (*((kind.name, kind.id) for kind in KINDS), ("Your note", NOTE)):
        if not getattr(seen.selection, id):
            continue
        fields = [one for one in seen.field_disclosures if kind_of(one.field_path) == id]
        taken = sum(one.redaction_count for one in fields)
        if all(one.disposition == "omitted" for one in fields):
            text = "there is nothing now"
        elif taken:
            text = f"goes, and {count(taken, 'secret')} {'was' if taken == 1 else 'were'} taken out"
        else:
            text = "goes"
        found.append(Became(name, text))
    return tuple(found)


__all__ = [
    "KINDS", "LONGEST_NOTE", "NOTE", "Became", "Choice", "Kind", "Prepared", "first_line", "kind_of",
    "read", "time_left",
]
