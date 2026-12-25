"""What stands on the page "Your Macs" for one document. No Qt."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from cortex.libs.schemas.views import MacsView
from cortex.services.presentation.macs import SEALED

MOST_MACS: Final = 8
"""The relay links no more at a time."""
FULL: Final = "Eight Macs are linked. Unlink one to link another."
RELAY: Final = f"They meet at a relay, a small program that you run yourself. {SEALED}"

Doing = Literal["", "beginning", "entering", "again", "giving the key"]
"""What somebody has begun here, and no document knows of yet: to found a link, to enter a
code, to choose between the two after a trouble, to type the relay's new key."""

Block = Literal["trouble", "door", "code", "waiting", "form", "begin"]


@dataclass(frozen=True, slots=True)
class Sight:
    """Which words and which blocks there are, and which of these has the main button."""

    first_line: str
    about: str = ""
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
    said = view if view.trouble is not None else before
    return view.model_copy(update={
        "state": before.state, "title": said.title, "detail": said.detail, "trouble": said.trouble,
    })


def stand(view: MacsView, doing: Doing) -> Sight:
    linked = len(view.macs) > 1
    full = len(view.macs) >= MOST_MACS and doing != "again"
    blocks: set[Block] = set()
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
    main = _main(view, doing, blocks, full=full)
    sharing = linked or "begin" not in blocks
    if main == "trouble" or not said_above(view):
        blocks.add("trouble")
    return Sight(
        view.title, view.detail, frozenset(blocks), main, linked, sharing=sharing, full=full
    )


def said_above(view: MacsView) -> bool:
    """There is no trouble, or the page begins with it."""

    return view.trouble is None or view.trouble.title == view.title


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
    "FULL", "MOST_MACS", "RELAY", "Begun", "Block", "Doing", "Sight", "Way", "begun", "said_above",
    "stand", "still",
]
