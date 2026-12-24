"""How far somebody is on a page they learn from, as the browser tells it.

The browser keeps that. Cortex offers the latest of these pages to go on with, and writes none of
it down.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ActivitySummary(BaseModel):
    """One page, however often somebody was on it."""

    content_id: str = Field(..., description="Canonical URL identifier")
    platform: str = Field(..., description="Platform name (youtube, bilibili, leetcode, etc.)")
    content_type: str = Field(
        ...,
        description="Content type: video, article, code_problem, documentation, "
        "course_lecture, notebook, pdf, slides, general",
    )
    title: str = Field(..., description="Page/video title")
    url: str = Field(..., description="Full URL for navigation")
    position_description: str = Field(
        "", description='Human-readable position, e.g. "32:48 / 1:15:22" or "65% read"'
    )
    duration_spent_s: float = Field(0, ge=0, description="Total accumulated dwell time in seconds")
    last_visited: float = Field(..., description="Epoch milliseconds of last visit")
    completion_pct: float = Field(0, ge=0, le=100, description="Completion percentage")
