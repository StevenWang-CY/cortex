"""A plan has one to three steps, and each of them says what to do next."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.intervention import InterventionPlan


def _plan(steps: object) -> InterventionPlan:
    return InterventionPlan.model_validate(
        {
            "level": "overlay_only", "situation_summary": "It broke", "headline": "It broke here",
            "primary_focus": "parser.py", "micro_steps": steps, "ui_plan": {},
        }
    )  # fmt: skip


def test_a_step_is_what_it_says() -> None:
    """Whoever writes a plan may give just that."""

    said = ["Read the error", "Open the function"]
    for steps in (said, [{"text": text} for text in said]):
        assert [step.text for step in _plan(steps).micro_steps] == said


@pytest.mark.parametrize("steps", [[], ["one", "two", "three", "four"], [""], ["x" * 201], [{}]])
def test_there_are_one_to_three_of_them_and_none_says_nothing(steps: object) -> None:
    with pytest.raises(ValidationError):
        _plan(steps)
