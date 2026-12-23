"""For whoever runs a study on themselves: what was drawn, what came of it, and what it shows.

numpy is needed for that and for nothing else in the daemon, so it is only loaded by somebody
who asks.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from cortex.libs.schemas.policy import (
    REWARD_VERSION,
    MRTAnalysisRequest,
    MRTAnalysisResponse,
    MRTExportRequest,
    MRTExportResponse,
    PolicyDiagnosticsRequest,
    PolicyDiagnosticsResponse,
    policy_payload_sha256,
)
from cortex.services.api_gateway.reach import Asked, Reach
from cortex.services.eval.policy_diagnostics import generate_daily_policy_diagnostics
from cortex.services.eval.research_policy import (
    RESEARCH_POLICY_NAME,
    RESEARCH_POLICY_VERSION,
)

router = APIRouter()


def _folder(reach: Reach) -> Path:
    return Path(reach.config.storage.path).expanduser().resolve() / "research-exports"


@router.post("/policy/diagnostics")
async def describe_a_day(body: PolicyDiagnosticsRequest, reach: Asked) -> PolicyDiagnosticsResponse:
    """Write down what was decided on one day and what followed. It says nothing about causes."""

    path = await generate_daily_policy_diagnostics(
        reach.decisions, reach.config.storage.path, day=body.day_utc
    )
    written = await asyncio.to_thread(path.read_bytes)
    return PolicyDiagnosticsResponse.from_clock(
        reach.clock, filename=path.name, sha256=hashlib.sha256(written).hexdigest()
    )


@router.post("/research/mrt/export")
async def export(body: MRTExportRequest, reach: Asked) -> MRTExportResponse:
    """Write the draws of the study that runs now into a file. What it is to show was written
    down before it began, and only that study is exported."""

    from cortex.services.eval.research_analysis import ResearchExportError, export_mrt_dataset

    research = reach.config.eval.research
    if not research.enabled or reach.config.eval.policy != "research_randomized":
        raise HTTPException(status_code=409, detail="research_mode_not_enabled")
    expected = research.mrt_specification(
        policy_name=RESEARCH_POLICY_NAME,
        policy_version=RESEARCH_POLICY_VERSION,
        reward_version=REWARD_VERSION,
        proximal_window_seconds=reach.config.eval.outcome.reward_window_seconds,
    )
    if body.specification != expected:
        raise HTTPException(status_code=409, detail="research_specification_mismatch")
    try:
        path = await export_mrt_dataset(
            reach.decisions, expected, _folder(reach), clock=reach.clock
        )
    except ResearchExportError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    written = await asyncio.to_thread(path.read_bytes)
    return MRTExportResponse.from_clock(
        reach.clock,
        filename=path.name,
        sha256=hashlib.sha256(written).hexdigest(),
        specification_sha256=policy_payload_sha256(expected.model_dump(mode="json")),
        row_count=int(json.loads(written).get("row_count", 0)),
    )


@router.post("/research/mrt/analyze")
async def analyze(body: MRTAnalysisRequest, reach: Asked) -> MRTAnalysisResponse:
    """Work out what an exported file shows, and how sure that is, and write a report."""

    from cortex.services.eval.research_analysis import (
        ResearchExportError,
        analyze_mrt_export,
        write_mrt_analysis_report,
    )

    folder = _folder(reach)
    source = (folder / body.filename).resolve()
    if source.parent != folder or not source.is_file():
        raise HTTPException(status_code=404, detail="research_export_not_found")
    report = folder / f"mrt_analysis_{source.stem}.md"
    try:
        result = await asyncio.to_thread(analyze_mrt_export, source)
        await asyncio.to_thread(write_mrt_analysis_report, source, report)
    except ResearchExportError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return MRTAnalysisResponse.from_clock(
        reach.clock,
        source_filename=source.name,
        report_filename=report.name,
        analysis=result.to_dict(),
    )


__all__ = ["router"]
