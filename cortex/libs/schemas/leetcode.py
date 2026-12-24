"""A problem on LeetCode, as its page describes how somebody is getting on with it."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class SubmissionResult(StrEnum):
    """What LeetCode says about a submission, in its words."""

    ACCEPTED = "Accepted"
    WRONG_ANSWER = "Wrong Answer"
    RUNTIME_ERROR = "Runtime Error"
    TIME_LIMIT_EXCEEDED = "Time Limit Exceeded"
    MEMORY_LIMIT_EXCEEDED = "Memory Limit Exceeded"
    OUTPUT_LIMIT_EXCEEDED = "Output Limit Exceeded"
    COMPILE_ERROR = "Compile Error"


class LeetCodeContext(BaseModel):
    """One attempt at a problem, from opening it to leaving it.

    Only what the page says after "Submit" is in here. The code never leaves it, and nobody
    counts how it is written.
    """

    problem_id: str | None = Field(None, description="Its name in the address")
    title: str = Field("", description="Problem title")
    tags: list[str] = Field(default_factory=list, description="Topics LeetCode files it under")
    wrong_answer_count: int = Field(
        0, ge=0, description="Submissions in this attempt that gave a wrong answer or an error"
    )
    last_submission_result: SubmissionResult | None = Field(
        None, description="What was said about the last one"
    )
    accepted: bool = Field(False, description="Whether one was accepted")
