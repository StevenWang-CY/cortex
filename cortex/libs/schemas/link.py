"""What the desktop asks for on the page "Your Macs".

Keys and codes open doors. So they are not in the picture of a request, which may end up in a
log.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

_HOST = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]{1,5})?", re.ASCII)
_IN_BRACKETS = re.compile(r"\[[0-9a-f:.]+\](:[0-9]{1,5})?", re.ASCII)


def _an_address(relay: str) -> str:
    if not (_HOST.fullmatch(relay) or _IN_BRACKETS.fullmatch(relay)):
        raise ValueError("That is not the address of a relay. One looks like relay.example.org.")
    return relay


def _a_door_key(key: str) -> str:
    if not (key.isascii() and key.isprintable()):
        raise ValueError("A door key is one line of at least sixteen plain characters.")
    return key


Relay = Annotated[str, Field(min_length=1, max_length=260), AfterValidator(_an_address)]
"""Its host, and the port if there is one, in small letters: what every letter to it is signed for."""
DoorKey = Annotated[str, Field(min_length=16, max_length=512), AfterValidator(_a_door_key)]


class _Asked(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShowCode(_Asked):
    """Let another Mac in. Without a relay it is the one that these Macs have already."""

    relay: Relay | None = None
    door_key: DoorKey | None = Field(None, repr=False)


class Answer(_Asked):
    """To the Mac at the door."""

    yes: bool


class UseCode(_Asked):
    """Come in with the code that another Mac shows."""

    relay: Relay
    code: str = Field(min_length=16, max_length=64, repr=False)


class Rename(_Asked):
    label: str = Field(min_length=1, max_length=200)


class Unlink(_Asked):
    mac: str = Field(pattern=r"^[0-9a-f]{32}$")


class Share(_Asked):
    what: Literal["day", "goals", "workspace"]
    on: bool


class SpeakApart(_Asked):
    on: bool


class GiveKey(_Asked):
    """The relay has another door key now."""

    door_key: DoorKey = Field(repr=False)


class Done(BaseModel):
    """It was done, or has begun. What it looks like now follows as ``MACS_VIEW``."""

    ok: Literal[True] = True


__all__ = [
    "Answer", "Done", "GiveKey", "Rename", "Share", "ShowCode", "SpeakApart", "Unlink", "UseCode",
]  # fmt: skip
