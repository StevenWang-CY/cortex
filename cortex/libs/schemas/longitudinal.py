"""What the days of the last weeks had in common.

It is computed from the reports of the sessions. Older files hold more, among them values
from the camera. Names that are not here are ignored, so they still load.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class HourlyOverloadRate(BaseModel):
    """Overload rate for a specific hour of day."""
    hour: int = Field(..., ge=0, le=23, description="Hour of day (0-23)")
    overload_rate: float = Field(0.0, ge=0.0, le=1.0, description="Fraction of time in overload")
    sample_count: int = Field(0, ge=0, description="Number of samples for this hour")


class TaskOverloadPattern(BaseModel):
    """Overload pattern for a specific task type or repo."""
    pattern_key: str = Field(..., description="Task type, repo name, or website domain")
    overload_rate: float = Field(0.0, ge=0.0, le=1.0, description="Fraction of time in overload")
    correlation: Literal["trigger", "recovery", "neutral"] = Field(
        "neutral", description="Whether this pattern triggers or aids recovery"
    )


class DailyBaseline(BaseModel):
    """One day, summed up."""
    record_date: date = Field(..., description="Date of this baseline")
    peak_overload_hours: list[int] = Field(
        default_factory=list, description="Hours with highest overload"
    )
    total_flow_minutes: float = Field(0.0, ge=0.0, description="Total minutes in FLOW state")
    total_hyper_minutes: float = Field(0.0, ge=0.0, description="Total minutes in HYPER state")
    session_count: int = Field(0, ge=0, description="Number of work sessions")
    interventions_count: int = Field(0, ge=0, description="Number of interventions triggered")
    interventions_accepted: int = Field(0, ge=0, description="Number of interventions accepted")


class ChronotypeModel(BaseModel):
    """The days of the window, and the patterns in them."""
    baselines: list[DailyBaseline] = Field(
        default_factory=list,
        description=(
            "Internal aggregator state — UI must read "
            "``TrendsResponse.daily`` instead. The chronotype model "
            "stores the full window the aggregator considered (e.g. 90 "
            "days) while ``TrendsResponse.daily`` is windowed to the "
            "caller's requested span (week/month). Cross-reading from "
            "``baselines`` will show entries outside the requested "
            "window and break the dashboard's date-bar math."
        ),
    )
    hourly_patterns: list[HourlyOverloadRate] = Field(
        default_factory=list, description="Per-hour overload patterns"
    )
    task_patterns: list[TaskOverloadPattern] = Field(
        default_factory=list, description="Per-task/repo overload patterns"
    )
    last_updated: datetime | None = Field(None, description="When model was last updated")
    window_days: int = Field(30, ge=7, le=90, description="Number of days in analysis window")
