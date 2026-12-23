"""Tests for Cortex v2.0 schemas."""

from __future__ import annotations

import pytest

from cortex.libs.schemas.intervention import (
    ErrorAnalysis,
    InterventionPlan,
    UIPlan,
)

# ---------------------------------------------------------------------------
# InterventionPlan — causal_explanation and consent_level
# ---------------------------------------------------------------------------

class TestInterventionPlan:
    @pytest.fixture
    def plan(self):
        return InterventionPlan(
            level="overlay_only",
            situation_summary="User is overwhelmed with 20 tabs",
            headline="Focus on one thing",
            primary_focus="Current task",
            micro_steps=["Close unrelated tabs"],
            ui_plan=UIPlan(),
            causal_explanation="HR elevated + 20 tabs + thrashing_score 0.8",
            consent_level="preview",
        )

    def test_causal_explanation_field(self, plan):
        assert "HR elevated" in plan.causal_explanation

    def test_consent_level_field(self, plan):
        assert plan.consent_level == "preview"

    def test_consent_level_values(self):
        for level in ("observe", "suggest", "preview", "reversible_act", "autonomous_act"):
            plan = InterventionPlan(
                level="overlay_only",
                situation_summary="summary",
                headline="headline",
                primary_focus="focus",
                micro_steps=["step"],
                ui_plan=UIPlan(),
                consent_level=level,
            )
            assert plan.consent_level == level

    def test_trigger_url_defaults_none(self, plan):
        """C3 (audit): trigger_url is a new optional field; absent on a
        plan the daemon hasn't stamped it on."""
        assert plan.trigger_url is None

    def test_trigger_url_roundtrips(self):
        """C3: the daemon stamps the active-tab URL; surfaces read it back
        through model_dump/validate unchanged."""
        plan = InterventionPlan(
            level="overlay_only",
            situation_summary="summary",
            headline="headline",
            primary_focus="focus",
            micro_steps=["step"],
            ui_plan=UIPlan(),
            trigger_url="https://news.example.com/article",
        )
        blob = plan.model_dump(mode="json")
        assert blob["trigger_url"] == "https://news.example.com/article"
        restored = InterventionPlan.model_validate(blob)
        assert restored.trigger_url == "https://news.example.com/article"


# ---------------------------------------------------------------------------
# ErrorAnalysis extended fields
# ---------------------------------------------------------------------------

class TestErrorAnalysis:
    def test_extended_fields_exist(self):
        ea = ErrorAnalysis(
            error_type="import",
            root_cause="Module not found",
            failing_abstraction="numpy.linalg",
            symbol_location="model.py:42",
            root_cause_category="missing_import",
            minimal_edit="pip install numpy",
        )
        assert ea.failing_abstraction == "numpy.linalg"
        assert ea.symbol_location == "model.py:42"
        assert ea.root_cause_category == "missing_import"
        assert ea.minimal_edit == "pip install numpy"

    def test_root_cause_category_literals(self):
        valid_categories = [
            "type_mismatch", "null_reference", "missing_import", "logic_error",
            "api_misuse", "concurrency", "config", "other",
        ]
        for cat in valid_categories:
            ea = ErrorAnalysis(
                error_type="test",
                root_cause="test",
                root_cause_category=cat,
            )
            assert ea.root_cause_category == cat

    def test_defaults(self):
        ea = ErrorAnalysis(error_type="syntax", root_cause="typo")
        assert ea.failing_abstraction == ""
        assert ea.symbol_location == ""
        assert ea.root_cause_category == "other"
        assert ea.minimal_edit == ""
