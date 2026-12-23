"""The page "Your Macs", from what the link knows."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from cortex.libs.schemas.views import (
    ArrivalView,
    InvitationView,
    MacsView,
    MacView,
    TroubleView,
)
from cortex.services.presentation.words import Calendar, count

What = Literal[
    "copied", "unlinked", "clocks disagree", "needs update", "broken entry", "relay differs",
    "kept back", "full", "not let in", "no network", "proxy", "refused", "keychain",
]


@dataclass(frozen=True, slots=True)
class Mac:
    id: str
    label: str
    here: bool = False
    speaks: bool = False
    connected: bool = False
    seen: int | None = None
    unlinking: bool = False
    """Unlinked here, while the relay was out of reach."""


@dataclass(frozen=True, slots=True)
class LinkFacts:
    now: int
    macs: Sequence[Mac] = ()
    relay: str = ""
    connected: bool = False
    connecting: bool = False
    invitation: InvitationView | None = None
    arrival: ArrivalView | None = None
    joining: bool = False
    trouble: tuple[What, str] | None = None
    """What went wrong, and which Mac it is about. For "clocks disagree", by how
    much, in words."""
    shares_day: bool = True
    shares_goals: bool = True
    shares_workspace: bool = False
    speaks_apart: bool = False
    unsent: int = 0


def compose_macs(facts: LinkFacts, calendar: Calendar, *, rev: int) -> MacsView:
    state, line = _state(facts)
    return MacsView(
        rev=rev, state=state, line=line,
        macs=tuple(_mac(mac, facts, calendar) for mac in facts.macs),
        invitation=facts.invitation, arrival=facts.arrival, trouble=_trouble(facts),
        shares_day=facts.shares_day, shares_goals=facts.shares_goals,
        shares_workspace=facts.shares_workspace, speaks_apart=facts.speaks_apart,
        relay=facts.relay, unsent=facts.unsent,
    )


def _state(
    facts: LinkFacts,
) -> tuple[Literal["alone", "inviting", "joining", "connecting", "connected", "apart"], str]:
    if facts.invitation is not None:
        return "inviting", "Type both lines on the other Mac. The code works once, for ten minutes."
    if facts.joining:
        return "joining", "Now say yes on the other Mac."
    if len(facts.macs) < 2:
        return "alone", "Only this Mac so far."
    if facts.connected:
        return "connected", f"Connected through {facts.relay}."
    if facts.connecting:
        return "connecting", f"Connecting through {facts.relay}."
    waiting = f" {_changes(facts.unsent)}." if facts.unsent else ""
    others = "the other" if len(facts.macs) == 2 else "the others"
    manner = (
        "It makes at most one suggestion an hour here until it can."
        if facts.speaks_apart
        else "It makes no suggestions until it can."
    )
    return "apart", f"Cortex can’t reach {others}. {manner}{waiting}"


def _changes(unsent: int) -> str:
    noun = count(unsent, "change")
    return f"{noun[0].upper()}{noun[1:]} {'waits' if unsent == 1 else 'wait'} here"


def _mac(mac: Mac, facts: LinkFacts, calendar: Calendar) -> MacView:
    if mac.unlinking:
        line = "Unlinked, as soon as the relay can be reached"
    elif mac.speaks:
        line = "Speaks for Cortex until you move" if len(facts.macs) > 1 else "This Mac"
    elif mac.here:
        line = "This Mac"
    elif mac.connected:
        line = "Listening"
    elif mac.seen is None:
        line = "Not here yet"
    else:
        line = f"Away, last here {calendar.when(mac.seen, facts.now)}"
    return MacView(
        id=mac.id, label=mac.label, line=line, here=mac.here, speaks=mac.speaks,
        connected=mac.connected or (mac.here and facts.connected), unlinking=mac.unlinking,
    )


def _trouble(facts: LinkFacts) -> TroubleView | None:
    if facts.trouble is None:
        return None
    what, about = facts.trouble
    name = about or "Another Mac"
    title, text, act, label = {
        "copied": (
            "This Mac is a copy.",
            "Its memory came from another Mac, by backup or migration. Two Macs can’t share"
            " one name, so link this one again.",
            "link_again", "Link this Mac again",
        ),
        "unlinked": (
            "This Mac was unlinked.",
            "What it already had stays here. It gets nothing new.",
            "link_again", "Link it again",
        ),
        "clocks disagree": (
            "This Mac and the relay disagree about the time.",
            f"They are {about or 'more than five minutes'} apart, so one of them is wrong. A pause"
            " still reaches the other Macs. Everything else waits here until they agree.",
            "check_clock", "Open Date & Time",
        ),
        "kept back": (
            f"The relay keeps something from {name} back.",
            "Another Mac has read more from it than arrives here. Pauses may be missing, too. Cortex"
            " goes on asking.",
            "link_again", "Link through another relay",
        ),
        "full": (
            "There is no room for another Mac.",
            "Eight can be linked at a time. Unlink one of them first.",
            None, None,
        ),
        "not let in": (
            "The relay did not let the other Mac in.",
            "Nothing has changed. Show a new code and try once more.",
            "retry", "Show a new code",
        ),
        "needs update": (
            f"{name} has a newer Cortex.",
            "Part of what it sends can’t be read here yet. Nothing is lost; update this one.",
            "update", None,
        ),
        "broken entry": (
            f"Something from {name} can’t be read.",
            "It was left out. If this comes back, link that Mac again.",
            None, None,
        ),
        "relay differs": (
            "The relay tells a different story.",
            "It is not the one these Macs were linked through, or it has lost its memory."
            " Cortex takes nothing from it.",
            "link_again", "Link through another relay",
        ),
        "no network": ("No network.", "Your day goes on. The Macs catch up later.", "retry", "Try now"),
        "proxy": (
            "This network’s proxy is in the way.",
            "Cortex can’t use a SOCKS proxy yet. On another network it connects by itself.",
            "retry", "Try now",
        ),
        "refused": (
            "The relay wants another door key.",
            "Whoever runs it has changed it. Enter the new one here, and on your other Macs.",
            "door_key", "Enter the key",
        ),
        "keychain": (
            "The keychain is locked.",
            "This Mac’s key is in it. Unlock it, and Cortex goes on.",
            "retry", "Try now",
        ),
    }[what]
    return TroubleView(title=title, text=text, act=act, label=label)
