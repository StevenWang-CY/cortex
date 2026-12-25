"""What is said before somebody is let in: which versions they speak, and that both sides know the key
of this Mac. What a proof is made over is in :mod:`cortex.libs.auth.greeting`."""

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from cortex.libs.auth.greeting import NONCE

CURRENT_PROTOCOL_VERSION: Final = "3.0"
SUPPORTED_PROTOCOL_VERSIONS: Final = (CURRENT_PROTOCOL_VERSION,)


def parse_protocol_version(value: str) -> tuple[int, int]:
    """Read ``major.minor``. Raises if it is anything else."""

    parts = value.split(".")
    if len(parts) != 2 or any(not part.isdecimal() for part in parts):
        raise ValueError("a version of the protocol is two numbers with a dot between them")
    return int(parts[0]), int(parts[1])


def negotiate_protocol(offers: list[str]) -> str | None:
    """The newest version that both speak. A client that speaks 3.4 also speaks 3.0, and one that
    speaks 4.0 does not."""

    known = {parse_protocol_version(version): version for version in SUPPORTED_PROTOCOL_VERSIONS}
    common = [
        ours for theirs in map(parse_protocol_version, offers) for ours in known
        if ours[0] == theirs[0] and ours[1] <= theirs[1]
    ]  # fmt: skip
    return known[max(common)] if common else None


def _a_version(value: str) -> str:
    parse_protocol_version(value)
    return value


Version = Annotated[str, AfterValidator(_a_version)]
Hex = Annotated[str, Field(pattern=NONCE)]


class Auth(BaseModel):
    """The first word of a client, ``AUTH``. An old one says its key here, which nobody looks at:
    it offers no version that is still spoken."""

    model_config = ConfigDict(extra="ignore")

    supported_protocol_versions: list[Version] = Field(
        default_factory=list, max_length=8, description="Those it speaks, like '3.0'"
    )
    nonce: Hex | None = Field(None, description="32 random bytes. Another number every time")


class CortexProof(BaseModel):
    """``AUTH_PROOF``, from Cortex: it knows the key."""

    selected_protocol_version: str = Field(..., description="What is spoken from here on")
    nonce: Hex = Field(..., description="The number of Cortex, for the proof of the client")
    listening_ms: int = Field(
        ..., ge=0, description="For how long it has listened there. Whoever called before that has"
        " reached somebody else",
    )  # fmt: skip
    proof: Hex


class ClientProof(BaseModel):
    """``AUTH_PROOF``, from the client: it knows the key as well."""

    proof: Hex


class ProtocolErrorPayload(BaseModel):
    """Why the two do not understand each other. The connection ends."""

    model_config = ConfigDict(extra="forbid")

    code: Literal["unsupported_protocol", "malformed_protocol"]
    offered_protocol_versions: list[str] = Field(default_factory=list)
    supported_protocol_versions: list[str] = Field(
        default_factory=lambda: list(SUPPORTED_PROTOCOL_VERSIONS)
    )


__all__ = [
    "CURRENT_PROTOCOL_VERSION",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "Auth",
    "ClientProof",
    "CortexProof",
    "ProtocolErrorPayload",
    "negotiate_protocol",
    "parse_protocol_version",
]
