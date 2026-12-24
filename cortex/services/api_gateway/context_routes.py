"""What would be sent to Claude: shown first, word for word, and sent once if the person says so.

Each answer is the document that the window draws, also if there is nothing to show. The words that
say why are in there as well.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter
from fastapi import Path as InPath

from cortex.libs.schemas.privacy import (
    ContextPreviewConfirmationRequest,
    CurrentContextPreviewRequest,
)
from cortex.libs.schemas.views import RequestView
from cortex.services.api_gateway.reach import Asked

router = APIRouter(prefix="/privacy/context")

Name = Annotated[str, InPath(min_length=20, max_length=160, pattern="^ctx_")]


@router.post("/preview/current")
async def preview(body: CurrentContextPreviewRequest, reach: Asked) -> RequestView:
    """Prepare a request from what is in front of somebody now, and from what was noticed.

    The desktop sends only what the person has selected and their own note. What the editor and
    the browser say stays in the daemon until the person has read it.
    """

    return await reach.asking.show(
        body.selection, facts=None if body.about else reach.noticed(), note=body.extra_context,
        about=body.about, example=body.example,
    )  # fmt: skip


@router.post("/confirm")
async def confirm(body: ContextPreviewConfirmationRequest, reach: Asked) -> RequestView:
    """Send exactly what was shown, once. The answer is what came of it."""

    return await reach.asking.send(body.preview_id, body.confirmation_phrase)


@router.delete("/preview/{name}")
async def close(name: Name, reach: Asked) -> RequestView:
    """What was shown is not to be sent, or somebody has seen what came of it. It is forgotten."""

    return await reach.asking.close(name)


__all__ = ["router"]
