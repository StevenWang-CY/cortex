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
    "copied", "unlinked", "clock is wrong", "needs update", "broken entry", "relay differs",
    "no network", "proxy", "refused", "keychain",
]


@dataclass(frozen=True, slots=True)
class Mac:
    id: str
    label: str
    here: bool = False
    speaks: bool = False
    connected: bool = False
    seen: int | None = None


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
    """What went wrong, and the label of the Mac it is about, if any."""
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
        return "inviting", "Type this code on the other Mac. It works once, for ten minutes."
    if facts.joining:
        return "joining", "Now say yes on the other Mac."
    if len(facts.macs) < 2:
        return "alone", "Only this Mac so far."
    if facts.connected:
        return "connected", f"Connected through {facts.relay}."
    if facts.connecting:
        return "connecting", f"Connecting through {facts.relay}."
    waiting = f" {_changes(facts.unsent)} until then." if facts.unsent else ""
    others = "the other" if len(facts.macs) == 2 else "the others"
    manner = (
        "Until then it makes at most one suggestion an hour here."
        if facts.speaks_apart
        else "Until then it makes no suggestions."
    )
    return "apart", f"Cortex can’t reach {others}. {manner}{waiting}"


def _changes(unsent: int) -> str:
    noun = count(unsent, "change")
    return f"{noun[0].upper()}{noun[1:]} {'waits' if unsent == 1 else 'wait'} here"


def _mac(mac: Mac, facts: LinkFacts, calendar: Calendar) -> MacView:
    if mac.speaks:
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
        connected=mac.connected or (mac.here and facts.connected),
    )


def _trouble(facts: LinkFacts) -> TroubleView | None:
    if facts.trouble is None:
        return None
    what, mac = facts.trouble
    name = mac or "Another Mac"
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
        "clock is wrong": (
            f"The clock on {name} is wrong.",
            "What it says would seem to come from the future, so it waits. Set the clock in"
            " System Settings, General, Date & Time.",
            "check_clock", None,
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
            "The relay does not let this Mac in.",
            "Its door key has changed. Ask whoever runs it.",
            "retry", "Try now",
        ),
        "keychain": (
            "The keychain is locked.",
            "This Mac’s key is in it. Unlock it, and Cortex goes on.",
            "retry", "Try now",
        ),
    }[what]
    return TroubleView(title=title, text=text, act=act, label=label)
