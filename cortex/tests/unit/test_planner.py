"""What is done to a plan before anybody sees it."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.intervention import SuggestedAction
from cortex.services.consent.policy import ConsentPolicy
from cortex.services.intervention_engine.manifest import build_action_manifest
from cortex.services.intervention_engine.planner import (
    OpenTab,
    prepare_plan,
    validate_plan,
)
from cortex.tests.unit.transaction_desk import plan

TABS = [
    OpenTab(id=71, page="0123456789abcdef", title="Inbox", url="https://mail.example.org"),
    OpenTab(
        id=12, page="fedcba9876543210", title="str.split in the docs",
        url="https://me:secret@docs.example.org:8443/library/stdtypes?q=split#str.split",
    ),
]


def go_to(place: int | None, **metadata: Any) -> SuggestedAction:
    return SuggestedAction(
        action_id="tab", action_type="highlight_tab", tab_index=place, label="Go to it",
        metadata=metadata,
    )


def test_a_good_plan_can_be_shown() -> None:
    result, orders = prepare_plan(plan("docs"))
    assert result.is_valid and result.errors == result.warnings == orders == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"headline": "one two three four five six seven eight nine ten a b c d e f"}, "headline"),
        ({"situation_summary": "  "}, "situation_summary"),
        ({"primary_focus": ""}, "primary_focus"),
    ],
)
def test_a_plan_with_a_hole_in_it_is_not_shown(changes: dict[str, str], problem: str) -> None:
    result, _ = prepare_plan(plan("docs", **changes))
    assert not result.is_valid
    assert problem in result.errors[0]


@pytest.mark.parametrize("steps", [[], ["a", "b", "c", "d"]])
def test_there_are_one_to_three_steps(steps: list[str]) -> None:
    with pytest.raises(ValidationError):
        plan("docs", micro_steps=steps)


def test_a_tab_is_named_instead_of_counted() -> None:
    proposal = plan(go_to(1))
    prepare_plan(proposal, tabs=TABS)
    [step] = proposal.suggested_actions
    assert step.tab_index is None
    assert step.metadata == {
        "tab_id": 12, "page": "fedcba9876543210", "tab_title": "str.split in the docs",
        "site": "https://docs.example.org:8443",
    }
    assert build_action_manifest(proposal, consent_policy=ConsentPolicy()).action_count == 1


def test_a_model_cannot_name_a_tab_itself() -> None:
    made_up = {
        "tab_id": 1, "page": "aaaaaaaaaaaaaaaa", "tab_title": "My bank",
        "site": "https://bank.example", "why": "kept",
    }
    proposal = plan(go_to(None, **made_up))
    prepare_plan(proposal, tabs=TABS)
    assert proposal.suggested_actions[0].metadata == {"why": "kept"}
    assert build_action_manifest(proposal, consent_policy=ConsentPolicy()).action_count == 0


@pytest.mark.parametrize(
    ("address", "site"),
    [
        ("https://docs.example.org", "https://docs.example.org"),
        ("chrome://settings/privacy", "chrome://settings"),
        ("about:blank", ""), ("", ""), ("http://[broken", ""),
    ],
)
def test_of_an_address_only_the_site_is_kept(address: str, site: str) -> None:
    assert OpenTab(id=1, page="", title="", url=address).site == site


def test_without_names_a_tab_can_only_be_advice() -> None:
    proposal = plan(go_to(1))
    prepare_plan(proposal, tab_count=2)
    assert build_action_manifest(proposal, consent_policy=ConsentPolicy()).action_count == 0


@pytest.mark.parametrize(("place", "stays"), [(0, True), (1, True), (2, False)])
def test_a_place_that_does_not_exist_is_dropped(place: int, stays: bool) -> None:
    proposal = plan(go_to(place), "docs")
    result, _ = prepare_plan(proposal, tabs=TABS)
    assert result.is_valid
    assert [step.action_id for step in proposal.suggested_actions] == (["tab"] if stays else []) + ["docs"]
    assert any("out of range" in warning for warning in result.warnings) is not stays


def test_a_step_that_promises_to_destroy_something_is_dropped() -> None:
    worst = SuggestedAction(action_id="worst", action_type="start_timer", label="Delete project")
    proposal = plan("docs", worst)
    result, _ = prepare_plan(proposal)
    assert [step.action_id for step in proposal.suggested_actions] == ["docs"]
    assert "destructive" in result.warnings[0]


@pytest.mark.parametrize(
    ("kind", "destroys"),
    [("close_tab", True), ("bookmark_and_close", True), ("group_tabs", False), ("open_url", False)],
)
def test_it_is_the_kind_that_destroys_and_not_the_word(kind: Any, destroys: bool) -> None:
    """A closed tab has lost its history. Opening its address does not bring that back."""

    proposal = plan(
        SuggestedAction(
            action_type=kind, label="Close New Tab",
            target="https://example.org" if kind == "open_url" else "",
        )
    )
    assert proposal.is_destructive is destroys
    assert any("destructive" in warning for warning in validate_plan(proposal).warnings) is destroys
