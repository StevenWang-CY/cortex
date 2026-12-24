"""What stands on the page "Your Macs" for one document. No Qt."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from cortex.libs.schemas.views import MacsView

MOST_MACS: Final = 8
"""The relay links no more at a time."""
FULL: Final = "Eight Macs are linked. Unlink one to link another."
SHARES: Final = "Linked Macs share one day, one pause and one allowance of interruptions."
SEALED: Final = "It passes sealed letters between your Macs, and can read none of them."
RELAY: Final = f"They meet at a relay, a small program that you run yourself. {SEALED}"

Doing = Literal["", "beginning", "entering", "again", "giving the key"]
"""What somebody has begun here, and no document knows of yet: to found a link, to enter a
code, to choose between the two after a trouble, to type the relay's new key."""

Block = Literal["trouble", "door", "code", "waiting", "form", "begin"]


@dataclass(frozen=True, slots=True)
class Sight:
    """Which words and which blocks there are, and which of these has the main button."""

    first_line: str
    about: str
    blocks: frozenset[Block] = frozenset()
    main: Block | None = None
    linked: bool = False
    sharing: bool = False
    """Whether it is worth saying what they share: they do, or are about to."""
    full: bool = False
    """There is no room for another one."""


def still(before: MacsView | None, view: MacsView) -> MacsView:
    """``view``, but as it was ``before`` if Cortex only tries once more to get through.

    As long as the relay is out of reach it does so every minute. Nothing is different for
    anybody until it succeeds, so nothing on a page comes, goes or moves because of it.
    """

    if view.state != "connecting" or before is None or before.state != "apart":
        return view
    return view.model_copy(update={
        "state": before.state, "line": before.line, "trouble": view.trouble or before.trouble,
    })


def stand(view: MacsView, doing: Doing) -> Sight:
    linked = len(view.macs) > 1
    full = len(view.macs) >= MOST_MACS and doing != "again"
    blocks: set[Block] = set()
    if view.trouble is not None:
        blocks.add("trouble")
    if view.arrival is not None:
        blocks.add("door")
    elif view.invitation is not None:
        blocks.add("code")
    elif view.state == "joining":
        blocks.add("waiting")
    elif doing in ("beginning", "entering", "giving the key"):
        blocks.add("form")
    elif doing == "again" or view.state in ("alone", "connected", "connecting"):
        blocks.add("begin")
    first_line, about = _words(view)
    return Sight(
        first_line, about, frozenset(blocks), _main(view, doing, blocks, full=full), linked,
        sharing=linked or "begin" not in blocks, full=full,
    )


def _main(view: MacsView, doing: Doing, blocks: set[Block], *, full: bool) -> Block | None:
    """One thing at a time. What somebody has begun comes before what went wrong."""

    if "door" in blocks:
        return "door"
    if "form" in blocks:
        return "form"
    if view.trouble is not None and view.trouble.label and doing != "again":
        return "trouble"
    # Whoever has linked Macs is done here. One more is possible, and nothing that waits.
    waits = doing == "again" or len(view.macs) < 2
    return "begin" if "begin" in blocks and waits and not full else None


def _words(view: MacsView) -> tuple[str, str]:
    if view.arrival is not None:
        return f"{view.arrival.label} is at the door.", (
            f"It knows the code, and says that it is a {view.arrival.model}. If that is the Mac in"
            " front of you, let it in."
        )
    first, more = first_sentence(view.line)
    if view.state == "alone":
        more = f"{more} {SHARES}".strip()
    elif view.state in ("connected", "connecting"):
        more = f"{more} {SEALED}".strip()
    return first, more


def first_sentence(text: str) -> tuple[str, str]:
    """The first sentence, large, and whatever follows, small. An address has dots, too."""

    first, dot, more = text.partition(". ")
    return (f"{first}.", more) if dot else (text, "")


# -- how one more Mac comes in ----------------------------------------------


@dataclass(frozen=True, slots=True)
class Way:
    """A button, and what begins with it. ``None``: the other Macs' relay is known, so a code
    can be shown at once."""

    label: str
    to: Doing | None


@dataclass(frozen=True, slots=True)
class Begun:
    """What this part of the page shows: a form, or else buttons."""

    ways: tuple[Way, ...] = ()
    main: bool = False
    """Whether the first of them is the main button of the page."""
    form: Doing = ""
    aside: str = ""


def begun(sight: Sight, doing: Doing) -> Begun:
    """A form is there as long as somebody is at it, also while it cannot be seen."""

    main = sight.main == "begin"
    if doing not in ("", "again"):
        return Begun(form=doing)
    if doing == "again":
        return Begun((
            Way("Enter a code", "entering"), Way("Begin a new link", "beginning"), Way("Never mind", ""),
        ), main)
    if sight.full:
        return Begun(aside=FULL)
    if sight.linked:
        return Begun((Way("Link another Mac", None),), main)
    return Begun((Way("Link another Mac", "beginning"), Way("Enter a code", "entering")), main)


__all__ = [
    "FULL", "MOST_MACS", "RELAY", "SEALED", "SHARES", "Begun", "Block", "Doing", "Sight", "Way", "begun",
    "first_sentence", "stand", "still",
]
