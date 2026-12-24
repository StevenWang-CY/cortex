"""What would be sent to Claude: shown first, word for word, and sent once if the person says so."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from cortex.libs.schemas.privacy import (
    ContextPreviewCancellationResponse,
    ContextPreviewConfirmationRequest,
    ContextPreviewConfirmationResponse,
    ContextPreviewRequest,
    ContextPreviewResponse,
    ContextPrivacyStatusResponse,
    CurrentContextPreviewRequest,
)
from cortex.services.api_gateway.reach import Asked, Reach
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.context_broker import (
    ExternalContextDisabledError,
    PreviewAuthorizationError,
    PrivacyAwarePlanner,
    provider_retention_disclosure,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/privacy/context")


async def _claude(reach: Reach) -> PrivacyAwarePlanner:
    client = await reach.claude.ready()
    if not isinstance(client, PrivacyAwarePlanner):
        raise HTTPException(status_code=409, detail="external planning is not enabled")
    return client


@router.get("/status")
async def status(reach: Asked) -> ContextPrivacyStatusResponse:
    """Whether anything could be sent, through whom, and what they keep of it."""

    client = await reach.claude.ready()
    if isinstance(client, PrivacyAwarePlanner):
        return client.privacy_status()
    config = reach.claude.config
    return ContextPrivacyStatusResponse.from_clock(
        reach.clock,
        planner_mode=config.privacy.planner_mode,
        network_allowed_by_configuration=False,
        pending_previews=0,
        provider=config.provider,
        retention=provider_retention_disclosure(config),
    )


@router.post("/preview/current")
async def preview(body: CurrentContextPreviewRequest, reach: Asked) -> ContextPreviewResponse:
    """Prepare a request from what is in front of somebody now, and from what was noticed.

    The desktop sends only what the person has selected and their own note. What the editor and
    the browser say stays in the daemon until the person has read it.
    """

    client = await _claude(reach)
    context = await reach.context()
    if context is None:
        raise HTTPException(status_code=409, detail="Cortex is paused")
    request = ContextPreviewRequest(
        task_context=context, selection=body.selection, extra_context=body.extra_context
    )
    try:
        return await client.preview_external_request(request, facts=reach.noticed())
    except ExternalContextDisabledError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/confirm")
async def confirm(
    body: ContextPreviewConfirmationRequest, reach: Asked
) -> ContextPreviewConfirmationResponse:
    """Send exactly what was shown, once, and give back what Claude wrote."""

    client = await _claude(reach)
    try:
        plan = await client.confirm_external_request(body.preview_id, body.confirmation_phrase)
    except PlannerError as error:
        ours = isinstance(error, (ExternalContextDisabledError, PreviewAuthorizationError))
        raise HTTPException(
            status_code=409 if ours else 503,
            detail={"reason": error.reason, "went": error.went},
        ) from error
    except Exception as error:
        logger.exception("A request to Claude has failed")
        raise HTTPException(status_code=503, detail="external planner request failed") from error
    return ContextPreviewConfirmationResponse.from_clock(
        reach.clock, preview_id=body.preview_id, plan=plan
    )


@router.delete("/preview/{preview_id}")
async def cancel(preview_id: str, reach: Asked) -> ContextPreviewCancellationResponse:
    """What was shown is not to be sent. It is forgotten."""

    if not 20 <= len(preview_id) <= 160 or not preview_id.startswith("ctx_"):
        raise HTTPException(status_code=422, detail="invalid context preview handle")
    client = await _claude(reach)
    return ContextPreviewCancellationResponse.from_clock(
        reach.clock, preview_id=preview_id, cancelled=await client.cancel_preview(preview_id)
    )


__all__ = ["router"]
