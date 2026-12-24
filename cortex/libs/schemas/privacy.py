"""What a window and the daemon say to each other about a request to Claude.

The daemon prepares a request and shows it, word for word, under a name that is good for one
sending. The window shows it to the person, and says whether they have confirmed it, thrown it
away, or left it lying there. Nothing else can make the daemon send anything.

What the person has in front of them, and the name of a request, are in these messages and in no
text that Python makes of them: a log would keep it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from cortex.libs.config.settings import TERMS, ProviderId, Terms
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.temporal import DualClockModel

CONTEXT_DISCLOSURE_REVISION = TERMS
CONTEXT_SEND_CONFIRMATION = "SEND PREVIEWED CONTEXT ONCE"

ContextClassification = Literal[
    "operational_aggregate",
    "user_goal",
    "workspace_metadata",
    "workspace_content",
]
ContextOrigin = Literal[
    "daemon",
    "editor",
    "browser",
    "user",
]
DisclosureDisposition = Literal["included", "omitted", "redacted"]

class ContextSourceSelection(BaseModel):
    """What the person lets go along with one request. Everything is off at first."""

    noticed: bool = Field(False, description="What a rule has noticed, in its own words")
    workspace_aggregates: bool = Field(False, description="Which program is in front")
    user_goal: bool = False
    editor_metadata: bool = False
    editor_content: bool = False
    browser_metadata: bool = False
    extra_context: bool = Field(False, description="The note they wrote themselves")


class Standing(BaseModel):
    """Somebody has said "Go ahead": Claude may be asked without showing them each request first.

    They said it to a request that they had in front of them, and it covers what that one was: these
    kinds, as the list defined them then, for whoever was to get it. What becomes of it is decided in
    :mod:`cortex.services.llm_engine.standing`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    given_at: int = Field(..., ge=0, description="Unix milliseconds")
    kinds: ContextSourceSelection = Field(
        ..., description="What may go along. Never a note: there is nobody to write one"
    )
    revision: str = Field(
        ..., min_length=1, max_length=64,
        description="Of the list that says what belongs to each kind",
    )  # fmt: skip
    receiver: str = Field(
        ..., min_length=1, max_length=120,
        description="Who gets it and where it is worked on, in the words that they have read",
    )  # fmt: skip

    @field_validator("kinds")
    @classmethod
    def _without_a_note(cls, kinds: ContextSourceSelection) -> ContextSourceSelection:
        if kinds.extra_context:
            raise ValueError("Nobody is there to write a note")
        return kinds


class ContextFieldDisclosure(BaseModel):
    """What became of one field in a request."""

    field_path: str = Field(..., min_length=1, max_length=160)
    classification: ContextClassification
    origin: ContextOrigin
    disposition: DisclosureDisposition
    redaction_count: int = Field(default=0, ge=0)
    value_preview: str = Field(default="", max_length=512, repr=False)


class ProviderRetentionDisclosure(BaseModel):
    """Who gets a request, and how long they keep it, as far as they say so themselves."""

    provider: ProviderId
    destination: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="Who gets it and where in the world it is worked on, for a person",
    )
    configured_mode: Literal[
        "unverified",
        "provider_default",
        "zero_data_retention_contract",
    ]
    summary: str = Field(..., min_length=1, max_length=1200)
    documentation_url: HttpUrl
    verified_on: str = Field(
        ...,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="When somebody last looked whether they still say so",
    )


class ContextPreviewRequest(BaseModel):
    """What there is, and what of it may go. The daemon makes one from its own memory."""

    task_context: TaskContext = Field(..., repr=False)
    selection: ContextSourceSelection = Field(default_factory=ContextSourceSelection)
    extra_context: str = Field(default="", max_length=20_000, repr=False)


class CurrentContextPreviewRequest(BaseModel):
    """What a window may ask for: a request made of what is open now.

    Only the choice of the person and their note come from the window. What the editor and the
    browser have said stays in the daemon.
    """

    selection: ContextSourceSelection = Field(default_factory=ContextSourceSelection)
    extra_context: str = Field(default="", max_length=2_000, repr=False)
    about: str = Field(
        default="", max_length=128,
        description="The suggestion on the card that it is about. Empty: somebody asks of themselves",
    )
    example: bool = Field(
        default=False, description="It is not to go. Somebody wants to say 'Go ahead' to it"
    )


class ContextPreviewResponse(DualClockModel):
    """A request to read, and the name under which it can be sent once."""

    disclosure_revision: Terms = TERMS
    preview_id: str = Field(..., min_length=20, max_length=160, repr=False)
    request_digest: str = Field(..., min_length=64, max_length=64)
    expires_at_unix_ms: int = Field(..., ge=0)
    confirmation_phrase: Literal["SEND PREVIEWED CONTEXT ONCE"] = "SEND PREVIEWED CONTEXT ONCE"
    provider: ProviderId
    model: str = Field(..., min_length=1, max_length=200, description="Its name for a person")
    retention: ProviderRetentionDisclosure
    selection: ContextSourceSelection
    outbound_context: TaskContext = Field(..., repr=False)
    outbound_user_prompt: str = Field(
        ...,
        max_length=24_000,
        repr=False,
        description="Every word that would go. Exactly these are sent",
    )
    field_disclosures: list[ContextFieldDisclosure] = Field(max_length=128)
    redaction_count: int = Field(default=0, ge=0)
    omitted_field_count: int = Field(default=0, ge=0)
    outbound_utf8_bytes: int = Field(..., ge=0, le=96_000)
    same_words_as_before: bool = Field(
        False,
        description="These are, letter for letter, the words that were shown last about the same",
    )
    costs_at_most_usd: float | None = Field(
        None, ge=0, description="What this request can cost. Usually it is a small part of that"
    )


class ContextPreviewConfirmationRequest(BaseModel):
    """Send what was shown under this name. The name is used up, whatever comes of it."""

    preview_id: str = Field(..., min_length=20, max_length=160, repr=False)
    confirmation_phrase: Literal["SEND PREVIEWED CONTEXT ONCE"]
