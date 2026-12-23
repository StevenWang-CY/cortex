"""Exporting a finished epoch, and analysing nothing but the export."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import EvalConfig
from cortex.libs.schemas.policy import (
    REWARD_VERSION,
    MRTStudySpecification,
    PolicyContextSnapshot,
    PolicyDiagnosticsRequest,
    canonical_policy_json,
    policy_payload_sha256,
)
from cortex.services.eval.policy_diagnostics import generate_daily_policy_diagnostics
from cortex.services.eval.policy_repository import PolicyRepository
from cortex.services.eval.research_analysis import (
    ResearchExportError,
    analyze_mrt_export,
    export_mrt_dataset,
)
from cortex.services.eval.research_policy import (
    RESEARCH_POLICY_NAME,
    RESEARCH_POLICY_VERSION,
    ResearchPolicySettings,
    ResearchRandomizedPolicy,
)
from cortex.storage.database import SQLiteDatabase

STUDY = EvalConfig.model_validate(
    {
        "policy": "research_randomized",
        "research": {
            "enabled": True,
            "study_id": "does-speaking-help",
            "study_epoch": "epoch-1",
            "consent_version": "consent-1",
            "seed_hex": "cd" * 32,
            "bootstrap_samples": 200,
            "analysis_seed": 73,
        },
    }
)


def specification(window: int = 60) -> MRTStudySpecification:
    return STUDY.research.mrt_specification(
        policy_name=RESEARCH_POLICY_NAME,
        policy_version=RESEARCH_POLICY_VERSION,
        reward_version=REWARD_VERSION,
        proximal_window_seconds=window,
    )


class Epoch:
    """Decisions in a database, each with its outcome."""

    def __init__(self, folder: Path, clock: FakeClock) -> None:
        self.clock = clock
        self.database = SQLiteDatabase(folder / "cortex.sqlite3", clock=clock)
        self.repository = PolicyRepository(self.database, clock=clock)
        self.policy = ResearchRandomizedPolicy(
            ResearchPolicySettings(
                study_id="does-speaking-help",
                study_epoch="epoch-1",
                consent_version="consent-1",
                seed_hex="cd" * 32,
                specification_sha256=policy_payload_sha256(specification().model_dump(mode="json")),
            ),
            clock=clock,
        )

    async def decides(self) -> None:
        context = PolicyContextSnapshot(
            rule="adrift", tab_count=2, error_count=1, hour_utc=9,
        )
        decision, state = self.policy.draw(uuid4(), session="session-1", context=context)
        await self.repository.record_decision(
            decision, reward_window_seconds=60, policy_state=state
        )
        self.clock.advance(wall_ms=60_000, monotonic_ns=60_000_000_000)
        await self.repository.finalize(decision.decision_id, final_snapshot={"error_count": 0})


@pytest.fixture
def clock() -> FakeClock:
    # 23:30 in London, and half past one in the morning two hours further east.
    late = datetime(2026, 9, 3, 23, 30, tzinfo=UTC)
    return FakeClock(wall_unix_ms=int(late.timestamp() * 1000), mono_ns=1_000_000_000)


# -- exporting --------------------------------------------------------------


async def test_an_export_is_written_once_and_never_changed(
    tmp_path: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    epoch = Epoch(tmp_path, clock)
    await epoch.decides()
    monkeypatch.setattr("cortex.services.eval.research_analysis.uuid4", lambda: UUID(int=0xE08))
    exported = await export_mrt_dataset(
        epoch.repository, specification(), tmp_path / "exports", clock=clock
    )
    document = json.loads(exported.read_text(encoding="utf-8"))
    assert document["row_count"] == document["included_row_count"] == 1
    assert document["specification"]["action_catalog"] == ["no_action", "suggest_only"]
    assert exported.with_suffix(".json.sha256").exists()
    before = exported.read_bytes()
    with pytest.raises(ResearchExportError, match="already exists"):
        await export_mrt_dataset(epoch.repository, specification(), tmp_path / "exports", clock=clock)
    assert exported.read_bytes() == before
    await epoch.database.close()


async def test_nobody_can_lay_down_afterwards_how_it_is_analysed(
    tmp_path: Path, clock: FakeClock
) -> None:
    epoch = Epoch(tmp_path, clock)
    await epoch.decides()
    changed = specification().model_copy(update={"analysis_seed": 10})
    with pytest.raises(ResearchExportError, match="not bound"):
        await export_mrt_dataset(epoch.repository, changed, tmp_path / "exports", clock=clock)
    await epoch.database.close()


# -- analysing --------------------------------------------------------------


def _written(path: Path, *, effect: float, sessions: int = 30, points: int = 12) -> None:
    """An export in which speaking is known to help by ``effect``."""

    random = np.random.default_rng(41)
    rows: list[dict[str, object]] = []
    for session in range(sessions):
        usual = 0.1 + float(random.normal(0.0, 0.03))
        for point in range(points):
            spoken = bool(random.integers(0, 2))
            reward = usual + effect * spoken + float(random.normal(0.0, 0.03))
            rows.append(
                {
                    "decision_id": f"d-{session}-{point}",
                    "session_id": f"session-{session}",
                    "selected_arm": "suggest_only" if spoken else "no_action",
                    "behavior_propensities": {"no_action": 0.5, "suggest_only": 0.5},
                    "reward": max(-1.0, min(1.0, reward)),
                    "analysis_included": True,
                }
            )
    laid_down = specification().model_dump(mode="json")
    text = canonical_policy_json(
        {
            "schema_version": "mrt-export/1.0",
            "export_id": str(uuid4()),
            "generated_at_unix_ms": 1_900_000_000_000,
            "specification": laid_down,
            "specification_sha256": policy_payload_sha256(laid_down),
            "row_count": len(rows),
            "rows": rows,
        }
    )
    path.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()
    path.with_suffix(path.suffix + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")


def test_an_effect_that_is_there_is_found(tmp_path: Path) -> None:
    export = tmp_path / "mrt.json"
    _written(export, effect=0.32)
    result = analyze_mrt_export(export)
    assert result.effect == pytest.approx(0.32, abs=0.025)
    assert result.confidence_interval_95 is not None
    low, high = result.confidence_interval_95
    assert low < 0.32 < high
    assert (result.cluster_count, result.bootstrap_samples >= 100) == (30, True)
    assert result.treatment_probability_min == result.treatment_probability_max == 0.5


def test_no_effect_is_not_found(tmp_path: Path) -> None:
    export = tmp_path / "mrt.json"
    _written(export, effect=0.0)
    result = analyze_mrt_export(export)
    assert result.confidence_interval_95 is not None
    low, high = result.confidence_interval_95
    assert low < 0.0 < high


def test_an_export_that_was_changed_is_not_analysed(tmp_path: Path) -> None:
    export = tmp_path / "mrt.json"
    _written(export, effect=0.1)
    export.write_text(export.read_text(encoding="utf-8").replace("0.5", "0.6", 1), encoding="utf-8")
    with pytest.raises(ResearchExportError, match="checksum"):
        analyze_mrt_export(export)


# -- counting ---------------------------------------------------------------


async def test_the_report_of_a_day_counts_and_claims_nothing(tmp_path: Path, clock: FakeClock) -> None:
    epoch = Epoch(tmp_path, clock)
    await epoch.decides()
    here = await generate_daily_policy_diagnostics(
        epoch.repository, tmp_path, day="2026-09-04", tz=timezone(timedelta(hours=2))
    )
    text = here.read_text(encoding="utf-8")
    assert here.name == "policy_diagnostics_2026-09-04.md"
    assert "Decision points: 1" in text
    assert "does not estimate a causal effect" in text
    there = await generate_daily_policy_diagnostics(epoch.repository, tmp_path, day="2026-09-04")
    assert "Decision points: 0" in there.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="ISO calendar date"):
        await generate_daily_policy_diagnostics(epoch.repository, tmp_path, day="../../export")
    await epoch.database.close()


def test_a_day_has_to_be_one() -> None:
    with pytest.raises(ValueError, match="real ISO"):
        PolicyDiagnosticsRequest(day_utc="2026-02-30")
