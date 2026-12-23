"""What the randomised study writes down, exports and analyses.

A decision point is something that was noticed and that nothing spoke against saying.
Chance decides whether it is said, and both the draw and what came of it are kept in a
form that anybody with the seed can check. Without a study there are no such records.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cortex.libs.schemas.temporal import DualClockModel

PolicyArm = Literal["no_action", "suggest_only"]
DeliveryStatus = Literal["delivered", "not_delivered", "not_applicable"]
OutcomeWindowStatus = Literal["pending", "finalized", "censored"]

REWARD_VERSION = "journal-v3"
"""What a decision came to, as one number: from what the journal says became of the
suggestion, and from how many errors were left. Another definition is another version."""


def canonical_policy_json(value: object) -> str:
    """Return the sole canonical representation used by policy digests."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def policy_payload_sha256(value: object) -> str:
    return hashlib.sha256(canonical_policy_json(value).encode("utf-8")).hexdigest()


class PolicyContextSnapshot(BaseModel):
    """What was known when chance decided. It names nothing that was on the screen."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["policy-context/4.0"] = "policy-context/4.0"
    rule: str = Field(..., min_length=1, max_length=32, description="What had noticed it")
    tab_count: int = Field(..., ge=0, le=10_000)
    error_count: int = Field(..., ge=0, le=100_000)
    hour_utc: int = Field(..., ge=0, le=23)


class PolicyDecisionRecord(BaseModel):
    """One draw, complete, and written down before anything is said."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["policy-decision/3.0"] = "policy-decision/3.0"
    decision_id: UUID = Field(default_factory=uuid4)
    decision_point_id: UUID
    session_id: str = Field(..., min_length=1, max_length=128)
    policy_name: str = Field(..., min_length=1, max_length=64)
    policy_version: str = Field(..., min_length=1, max_length=64)
    policy_mode: Literal["research_randomized"] = "research_randomized"
    policy_state_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    context: PolicyContextSnapshot
    eligible: Literal[True] = True
    available: Literal[True] = True
    availability_reason: str = Field(
        "noticed_and_nothing_against_it", min_length=1, max_length=160
    )
    feasible_arms: tuple[Literal["no_action"], Literal["suggest_only"]] = (
        "no_action",
        "suggest_only",
    )
    propensities: dict[PolicyArm, float]
    selected_arm: PolicyArm
    selected_probability: float = Field(..., gt=0.0, lt=1.0)
    supports_ope: Literal[True] = True
    randomization_id: UUID
    random_seed_hex: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    random_counter: int = Field(..., ge=0)
    research_study_id: str = Field(..., pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
    research_study_epoch: str = Field(..., pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
    research_consent_version: str = Field(..., pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    research_specification_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    reward_version: str = Field(REWARD_VERSION, min_length=1, max_length=64)
    occurred_at_unix_ms: int = Field(..., ge=0)
    occurred_at_mono_ns: int = Field(..., ge=0)
    boot_id: UUID

    @model_validator(mode="after")
    def _the_draw_can_be_checked(self) -> PolicyDecisionRecord:
        if tuple(self.propensities) != self.feasible_arms:
            raise ValueError("propensities must cover exactly the arms, in their order")
        if any(not 0.0 < value < 1.0 for value in self.propensities.values()):
            raise ValueError("every arm needs a chance")
        if not math.isclose(sum(self.propensities.values()), 1.0, abs_tol=1e-9):
            raise ValueError("propensities must sum to one")
        chance = self.propensities[self.selected_arm]
        if not math.isclose(self.selected_probability, chance, abs_tol=1e-12):
            raise ValueError("selected_probability does not match the logged propensity")
        return self


class PolicyDeliveryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["policy-delivery/2.0"] = "policy-delivery/2.0"
    decision_id: UUID
    status: DeliveryStatus
    delivered_at_unix_ms: int | None = Field(None, ge=0)
    intervention_id: str | None = Field(None, max_length=128)
    reason: str = Field(..., min_length=1, max_length=160)

    @model_validator(mode="after")
    def _delivery_is_consistent(self) -> PolicyDeliveryRecord:
        if self.status == "delivered" and (
            self.delivered_at_unix_ms is None or not self.intervention_id
        ):
            raise ValueError("delivered records require time and intervention id")
        if self.status != "delivered" and self.delivered_at_unix_ms is not None:
            raise ValueError("non-deliveries cannot have a delivered timestamp")
        return self


class PolicyRewardRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["policy-reward/3.0"] = "policy-reward/3.0"
    decision_id: UUID
    reward_version: str = Field(..., min_length=1, max_length=64)
    value: float = Field(..., ge=-1.0, le=1.0)
    finalized_at_unix_ms: int = Field(..., ge=0)
    components: dict[str, float | str | bool | None]


class MRTStudySpecification(BaseModel):
    """Prespecified two-arm MRT analysis contract embedded in every export."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["mrt-spec/1.0"] = "mrt-spec/1.0"
    study_id: str = Field(..., pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
    study_epoch: str = Field(..., pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
    consent_version: str = Field(..., pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    policy_name: str = Field(..., min_length=1, max_length=64)
    policy_version: str = Field(..., min_length=1, max_length=64)
    action_catalog: tuple[
        Literal["no_action", "suggest_only"], Literal["no_action", "suggest_only"]
    ]
    reward_version: str = Field(..., min_length=1, max_length=64)
    proximal_window_seconds: int = Field(..., ge=30, le=86_400)
    estimand: Literal["marginal_proximal_effect_suggest_only_vs_no_action"] = (
        "marginal_proximal_effect_suggest_only_vs_no_action"
    )
    eligibility_rule: str = Field(..., min_length=1, max_length=500)
    availability_rule: str = Field(..., min_length=1, max_length=500)
    missing_outcome_rule: str = Field(..., min_length=1, max_length=500)
    contamination_rule: str = Field(..., min_length=1, max_length=500)
    cluster_key: Literal["session_id"] = "session_id"
    bootstrap_samples: int = Field(1_000, ge=200, le=100_000)
    analysis_seed: int = Field(..., ge=0, le=2**63 - 1)

    @field_validator("action_catalog")
    @classmethod
    def _catalog_has_control_first(
        cls,
        value: tuple[
            Literal["no_action", "suggest_only"],
            Literal["no_action", "suggest_only"],
        ],
    ) -> tuple[Literal["no_action", "suggest_only"], Literal["no_action", "suggest_only"]]:
        if value != ("no_action", "suggest_only"):
            raise ValueError("the first supported MRT epoch is fixed to no_action/suggest_only")
        return value


class PolicyDiagnosticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day_utc: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("day_utc")
    @classmethod
    def _day_is_real_iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            parsed = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("day_utc must be a real ISO calendar date") from exc
        if parsed.isoformat() != value:
            raise ValueError("day_utc must use canonical YYYY-MM-DD form")
        return value


class PolicyDiagnosticsResponse(DualClockModel):
    filename: str = Field(..., pattern=r"^policy_diagnostics_\d{4}-\d{2}-\d{2}\.md$")
    sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    report_kind: Literal["descriptive_policy_diagnostics"] = "descriptive_policy_diagnostics"
    causal_claim: Literal[False] = False


class MRTExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    specification: MRTStudySpecification
    confirmation: Literal["EXPORT CONSENTED RESEARCH DATA"]


class MRTExportResponse(DualClockModel):
    filename: str = Field(..., pattern=r"^mrt_[A-Za-z0-9._-]+\.json$")
    sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    specification_sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    row_count: int = Field(..., ge=0)


class MRTAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(..., pattern=r"^mrt_[A-Za-z0-9._-]+\.json$")


class MRTAnalysisResponse(DualClockModel):
    source_filename: str
    report_filename: str
    analysis: dict[str, Any]


__all__ = [
    "DeliveryStatus",
    "MRTAnalysisRequest",
    "MRTAnalysisResponse",
    "MRTExportRequest",
    "MRTExportResponse",
    "MRTStudySpecification",
    "OutcomeWindowStatus",
    "PolicyArm",
    "PolicyContextSnapshot",
    "PolicyDecisionRecord",
    "PolicyDeliveryRecord",
    "PolicyDiagnosticsRequest",
    "PolicyDiagnosticsResponse",
    "PolicyRewardRecord",
    "REWARD_VERSION",
    "canonical_policy_json",
    "policy_payload_sha256",
]
