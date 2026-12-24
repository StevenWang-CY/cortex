"""The page "Your Macs", from what the link knows."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from cortex.libs.schemas.views import (
    ArrivalView,
    InvitationView,
    MacsView,
    MacView,
    TroubleView,
)
from cortex.services.presentation.words import Calendar, count, listed, number, sentence

SHARES: Final = (
    "Linked Macs share one day and one pause, and together they interrupt you no more often than one."
)
SEALED: Final = "It passes sealed letters between your Macs, and can read none of them."
"""The relay. Whoever is to run one is told the same."""
_SHORT: Final = 48
"""Letters of two names, so that the first line of the page has two lines at the most."""

What = Literal[
    "copied", "unlinked", "clocks disagree", "needs update", "broken entry", "relay differs",
    "kept back", "full", "not let in", "gone", "no network", "proxy", "refused", "keychain", "lost",
    "not told", "switched off", "not trusted", "no relay", "no room", "other version",
    "code over", "code lost", "declined", "no answer there", "key not kept", "told nothing", "changed",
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
    much, in words. For "changed", what is another now, in sentences."""
    shares_day: bool = True
    shares_goals: bool = True
    shares_workspace: bool = False
    speaks_apart: bool = False


def tell_arrival(name: str, model: str) -> ArrivalView:
    """``model`` is "Mac Studio, Apple M2 Max", as the other Mac has said it."""

    kind, _, chip = model.partition(", ")
    article = "an" if chip[:1].lower() in tuple("aeiou") else "a"
    return ArrivalView(
        label=name or "Another Mac",
        model=f"{kind} with {article} {chip}" if chip else kind or "Mac of a kind it does not name",
    )


def tell_changed(*, an_hour: int | None, dollars: float | None, limits_of: str, week_of: str) -> str:
    """What holds here since these Macs were linked. Of two limits it is the stricter one, and of two
    weeks that of whoever was there first. ``None`` and nothing: that has stayed as it was."""

    limits = []
    if an_hour is not None:
        times = {1: "once", 2: "twice"}.get(an_hour, f"{number(an_hour)} times")
        limits.append(f"Cortex speaks at most {times} an hour")
    if dollars is not None:
        limits.append(f"Claude may cost ${dollars:.2f} a day")
    said = [f"{listed(limits)}, as on {limits_of}."] if limits else []
    if week_of:
        said.append(f"The quiet hours are those of {week_of}.")
    return " ".join(said)


def compose_macs(facts: LinkFacts, calendar: Calendar, *, rev: int) -> MacsView:
    (state, title, detail), trouble = _state(facts), _trouble(facts)
    if (arrival := facts.arrival) is not None:
        title, detail = f"{arrival.label} is at the door.", (
            f"It knows the code, and says that it is a {arrival.model}. If that is the Mac in front of"
            " you, let it in."
        )
    elif trouble is not None and state not in ("inviting", "joining"):
        # Somebody comes because of that. How it would stand without it is no answer.
        title, detail = trouble.title, trouble.text
    # If no other Mac is known to be in use, it is the one on which this page is looked at.
    used = next((mac for mac in facts.macs if mac.speaks), None)
    return MacsView(
        rev=rev, state=state, title=title, detail=detail,
        macs=tuple(
            _mac(mac, facts, calendar, in_use=mac is used if used else mac.here) for mac in facts.macs
        ),
        invitation=facts.invitation, arrival=arrival, trouble=trouble,
        shares_day=facts.shares_day, shares_goals=facts.shares_goals,
        shares_workspace=facts.shares_workspace, speaks_apart=facts.speaks_apart,
        relay=facts.relay,
    )


State = Literal["alone", "inviting", "joining", "connecting", "connected", "apart"]


def _state(facts: LinkFacts) -> tuple[State, str, str]:
    if facts.invitation is not None:
        return "inviting", "Type both lines on the other Mac.", "The code works once, for ten minutes."
    if facts.joining:
        return "joining", "Now say yes on the other Mac.", ""
    if len(facts.macs) < 2:
        return "alone", "Only this Mac so far.", SHARES
    if facts.connected:
        return "connected", _linked(facts.macs), f"They meet at {facts.relay}. {SEALED}"
    if facts.connecting:
        # As long as when it is connected, because nothing may move whenever it dials.
        return "connecting", _linked(facts.macs), f"Connecting to {facts.relay}. {SEALED}"
    away = [mac.label for mac in facts.macs if not mac.here]
    until = "At most one suggestion an hour" if facts.speaks_apart else "No suggestions"
    others = away[0] if len(away) == 1 else "the others"
    return "apart", f"Cortex can’t reach {others}.", f"{until} until it can."


def _linked(macs: Sequence[Mac]) -> str:
    """Two are called by their names, if these are short and tell them apart."""

    names = [mac.label for mac in macs]
    called = len(names) == 2 and names[0] != names[1] and len("".join(names)) <= _SHORT
    return sentence(f"{listed(names) if called else count(len(names), 'Mac')} are linked")


def _mac(mac: Mac, facts: LinkFacts, calendar: Calendar, *, in_use: bool) -> MacView:
    if mac.unlinking:
        line = "Unlinked as soon as the relay can be reached"
    elif mac.here:
        # Where the highlighter says "you are here", there is nothing left to say.
        line = "" if in_use else "This Mac"
    elif mac.connected:
        line = "Connected"
    elif mac.seen is None:
        line = "Not here yet"
    else:
        line = f"Last here {calendar.when(mac.seen, facts.now)}"
    return MacView(
        id=mac.id, label=mac.label, line=line, here=mac.here, in_use=in_use,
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
        "gone": (
            "The other Mac was gone.",
            "It did not wait for its keys. Nothing has changed. Show a new code and try once more.",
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
            "It has lost its memory, was put back from an old copy, or is not the one these Macs were"
            " linked through. Each of them still knows everything, so link them again.",
            "link_again", "Link them again",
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
        "lost": (
            "This Mac has lost its key.",
            "What it needs to open the letters of the others is not in the keychain any more, or"
            " can’t be read. Your days are here. Link it again, and unlink its old name elsewhere.",
            "link_again", "Link this Mac again",
        ),
        "not told": (
            "The relay could not be reached.",
            "This Mac is not linked any more, but the others still list it. Unlink it on one of"
            " them, too.",
            None, None,
        ),
        "switched off": (
            "Linking is switched off.",
            "Somebody has set that in the configuration of Cortex on this Mac.",
            None, None,
        ),
        "not trusted": (
            "This Mac does not trust the relay.",
            "Its certificate says nothing that macOS believes, so nothing was sent. Whoever runs the"
            " relay can put that right.",
            "retry", "Try now",
        ),
        "no relay": (
            "There is no relay at this address.",
            f"Something else answers at {facts.relay}, or a relay that goes by another name.",
            "retry", "Try now",
        ),
        "no room": (
            "The relay takes nobody in.",
            "It has too many visitors just now, or nobody has given it a door key yet.",
            "retry", "Try now",
        ),
        "other version": (
            "The relay is of another version.",
            "Cortex and the relay don’t understand each other. Update the older one of the two.",
            "update", None,
        ),
        "code over": (
            "Nobody came with the code.",
            "It works for ten minutes, and is worth nothing now. Nothing has changed.",
            "retry", "Show a new code",
        ),
        "code lost": (
            "The code is worth nothing any more.",
            "The connection to the relay was interrupted. Nothing has changed.",
            "retry", "Show a new code",
        ),
        "declined": (
            "The other Mac said no.",
            "Somebody turned this one away there. Nothing has changed.",
            "link_again", "Try again",
        ),
        "no answer there": (
            "The other Mac did not answer.",
            "Its code is worth nothing any more. Show a new one there, and enter it here.",
            "link_again", "Try again",
        ),
        "key not kept": (
            "This Mac could not keep its key.",
            "The keychain did not take it, so this Mac is not linked. The other one lists it already:"
            " unlink it there, then try again.",
            "link_again", "Try again",
        ),
        "told nothing": (
            "The other Mac has told nothing yet.",
            "A pause reaches it already. Everything else waits here until it does. Perhaps its clock is"
            " wrong: “Your Macs” says so there.",
            None, None,
        ),
        "changed": (
            "Linking has changed what you had chosen here.",
            f"{about} You can change that in Settings, for all of them.",
            "retry", "Got it",
        ),
        "keychain": (
            "The keychain is locked.",
            "This Mac’s key is in it. Unlock it, and Cortex goes on.",
            "retry", "Try now",
        ),
    }[what]
    return TroubleView(title=title, text=text, act=act, label=label)
