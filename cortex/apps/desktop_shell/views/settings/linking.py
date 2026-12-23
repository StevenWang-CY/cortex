"""Linking Macs: what can be pressed, and what is typed. No Qt."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Literal
from urllib.parse import urlsplit

RELAY_GUIDE: Final = "https://github.com/StevenWang-CY/cortex/blob/main/relay/README.md"
SHORTEST_KEY: Final = 16
"""The relay takes no shorter door key."""

# -- what somebody pressed --------------------------------------------------
#
# What opens a door is not in the picture of a press: that may end up in a log.


@dataclass(frozen=True, slots=True)
class ShowCode:
    """Let another Mac in. Relay and door key are empty if these Macs have one already."""

    relay: str = ""
    door_key: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class HideCode:
    """Nobody is to come in with it any more."""


@dataclass(frozen=True, slots=True)
class LetIn:
    """The answer to the Mac at the door."""

    yes: bool


@dataclass(frozen=True, slots=True)
class UseCode:
    """Come in with the code that another Mac shows."""

    relay: str
    code: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class StopWaiting:
    """Do not come in after all."""


@dataclass(frozen=True, slots=True)
class Rename:
    """This Mac. The others bear names of their own."""

    label: str


@dataclass(frozen=True, slots=True)
class Unlink:
    mac: str


@dataclass(frozen=True, slots=True)
class Leave:
    """Stop linking this Mac."""


@dataclass(frozen=True, slots=True)
class Share:
    what: Literal["day", "goals", "workspace"]
    on: bool


@dataclass(frozen=True, slots=True)
class SpeakApart:
    """Whether to suggest something while the others cannot be reached."""

    on: bool


@dataclass(frozen=True, slots=True)
class Help:
    """What the document offered against a trouble, by its name there."""

    act: str


@dataclass(frozen=True, slots=True)
class GiveKey:
    """The new door key of the relay."""

    door_key: str = field(repr=False)


MacsPress = (
    ShowCode | HideCode | LetIn | UseCode | StopWaiting | Rename | Unlink | Leave | Share | SpeakApart
    | Help | GiveKey
)


# -- what somebody typed ----------------------------------------------------
#
# Each of these raises a ValueError with a sentence for the person.

_ADDRESS: Final = "That is not an address. One looks like relay.example.org."
_CODE: Final = "A code has sixteen letters and digits, as in K7QM-2XPD-9RTW-4HNB."
_ONE_LINE: Final = (
    "The line above the code belongs to it, too: the address of your relay, then the code."
)


def relay_address(typed: str) -> str:
    """The relay as the Macs name it: its host, and the port if there is one.

    A dot at the end belongs to the sentence it was taken from.
    """

    text = "".join(typed.split())
    if not text:
        raise ValueError("Which relay? Its address looks like relay.example.org.")
    try:
        parts = urlsplit(text if "://" in text else f"wss://{text}")
        host, port = (parts.hostname or "").encode("idna").decode().removesuffix("."), parts.port
    except (UnicodeError, ValueError):
        raise ValueError(_ADDRESS) from None
    if parts.scheme not in ("wss", "https"):
        raise ValueError("The way to a relay has to be sealed: wss://, or nothing in front at all.")
    if parts.path not in ("", "/"):
        raise ValueError("That is more than an address. A code goes under “Enter a code”.")
    plain = host.replace(".", "").replace("-", "").isalnum() and not host.startswith((".", "-"))
    if not plain or not ("." in host or host == "localhost") or parts.username or parts.query:
        raise ValueError(_ADDRESS)
    return host if port in (None, 443) else f"{host}:{port}"


def door_key(typed: str) -> str:
    text = typed.strip()
    if len(text) < SHORTEST_KEY or not (text.isascii() and text.isprintable()):
        raise ValueError("A door key is one line of at least sixteen plain characters.")
    return text


def use_code(typed: str, known_relay: str = "") -> UseCode:
    """The relay and the code are one string: relay.example.org/K7QM-2XPD-9RTW-4HNB."""

    # Only here, because it brings the whole cryptography along, and few people link Macs.
    from cortex.link.envelope import show_code, tidy_code

    before, _, last = typed.strip().rstrip(".").rpartition("/")
    try:
        code = show_code(tidy_code(last))
    except ValueError:
        raise ValueError(_CODE) from None
    if not before and not known_relay:
        raise ValueError(_ONE_LINE)
    return UseCode(relay_address(before) if before else known_relay, code)


__all__ = [
    "RELAY_GUIDE", "SHORTEST_KEY", "GiveKey", "Help", "HideCode", "Leave", "LetIn", "MacsPress",
    "Rename", "Share", "ShowCode", "SpeakApart", "StopWaiting", "Unlink", "UseCode", "door_key",
    "relay_address", "use_code",
]
