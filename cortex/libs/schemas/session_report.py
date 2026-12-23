"""What is kept of a session: one stay at this Mac, with one goal.

It is written while the session goes on, and once more when it is over. In versions up to
0.6 a session was everything from the start of Cortex to its end. Their files hold more,
among it values from the camera, and still load: names that are not here are ignored.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SuggestionRecord(BaseModel):
    """Something Cortex suggested, and what became of it."""

    id: str = Field(..., max_length=96)
    at: datetime
    title: str = Field(..., max_length=240)
    became: Literal["kept", "undone", "failed", "turned_down", "run_out"] | None = Field(
        None, description="Nothing as long as nobody has decided"
    )
    said: str = Field(
        "", max_length=400,
        description="The last words of its card, if it was agreed to: 'One tab opened, one file "
        "shown.' What a page says about it later is this, so that both say the same",
    )


class BreakRecord(BaseModel):
    """One time the breathing screen was open."""

    started_at: datetime = Field(..., description="When it opened")
    duration_seconds: float = Field(..., ge=0.0, description="How long it was open")
    completed: bool = Field(True, description="It was open until its time was over")


class SessionReport(BaseModel):
    """One stay at this Mac, with one goal."""

    schema_version: int = Field(
        default=1, ge=1, description="1, or nothing at all, in versions up to 0.6. Now it is 2"
    )
    session_id: str
    stay_since: datetime | None = Field(
        None,
        description="When the stay began that this is a part of. A session belongs to the day of"
        " its stay, as the line does, also if it began after four in the morning itself",
    )
    start_time: datetime
    end_time: datetime
    duration_seconds: float = Field(..., description="From the one to the other")
    goal_title: str | None = Field(None, max_length=240, description="In the person's words")

    suggestions: list[SuggestionRecord] = Field(default_factory=list)
    interventions_triggered: int = Field(0, description="How many of them there were")
    interventions_accepted: int = Field(0, description="How many were agreed to")

    breaks_taken: int = 0
    breaks_recommended: int = 0
    break_records: list[BreakRecord] = Field(default_factory=list)

    # Only in versions up to 0.6, which estimated the state somebody was in.
    time_in_flow_seconds: float = 0.0
    time_in_hyper_seconds: float = 0.0
    time_in_hypo_seconds: float = 0.0
    time_in_recovery_seconds: float = 0.0


__all__ = ["BreakRecord", "SessionReport", "SuggestionRecord"]
