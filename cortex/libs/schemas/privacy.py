"""What somebody has agreed to who lets Claude be asked without showing them each request first."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Standing(BaseModel):
    """They have said "Go ahead" to an example that they had in front of them, and it covers what that
    one was. What becomes of it is decided in :mod:`cortex.services.llm_engine.standing`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    given_at: int = Field(..., ge=0, description="Unix milliseconds")
    code: bool = Field(
        ..., description="The code in sight may go along. What Cortex noticed goes in any case"
    )
    revision: str = Field(
        ..., min_length=1, max_length=64, description="Of the list that says what belongs to both"
    )
    receiver: str = Field(
        ..., min_length=1, max_length=120,
        description="Who gets it and where it is worked on, in the words that they have read",
    )  # fmt: skip
    days: int = Field(..., ge=0, description="So long it is kept there at most, as they have read")


__all__ = ["Standing"]
