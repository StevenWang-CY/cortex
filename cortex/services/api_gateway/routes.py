"""What can be asked of Cortex over HTTP.

Everything a person does comes in over the socket. Here are the questions and requests that
fit one answer: whether Cortex is well, what is stored, and that it is to quit.
"""

from __future__ import annotations

import asyncio
import errno
import logging
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from cortex import __version__
from cortex.libs.auth import load_token_or_none, rotate_token
from cortex.libs.auth.greeting import NONCE, OVER_HTTP, Greeting, address, new_nonce
from cortex.libs.schemas.api import (
    AnotherKeyResponse,
    DashboardRaiseRequest,
    DashboardRaiseResponse,
    HealthResponse,
    KeyProofResponse,
    ShutdownResponse,
)
from cortex.libs.schemas.storage import (
    DayDeleteRequest,
    StorageCopyResponse,
    StorageDeleteRequest,
    StorageDeleteResponse,
    StorageStatusResponse,
)
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.api_gateway.reach import Asked, Reach
from cortex.services.erasing import StillThere
from cortex.services.presentation.words import count
from cortex.storage.database import StorageCapacityError, StorageError
from cortex.storage.maintenance import ActiveInterventionDataError, Erased

logger = logging.getLogger(__name__)

_SOME_OF_IT = "Some of it is still there. Cortex tries again at its next start."

# Whatever is defined on ``router`` needs the key of this Mac, by the way app.py mounts it.
# Only what anybody may ask is on ``health_router``.
router = APIRouter()
health_router = APIRouter()


@health_router.get("/health")
async def health(request: Request, reach: Asked) -> HealthResponse:
    """Whether Cortex is there, and works.

    Anybody on this Mac may ask, as often as they like. So it is answered from memory. How the
    database is doing is what somebody with the key was told the last time.
    """

    known = reach.maintenance.last_health_report
    in_trouble = reach.database.last_error is not None or (known is not None and known.degraded)
    return HealthResponse.from_clock(
        reach.clock,
        status="healthy" if reach.is_ready() and not in_trouble else "unhealthy",
        ready=reach.is_ready(),
        version=__version__,
        uptime_seconds=(reach.clock.monotonic_ns() - request.app.state.began) / 1_000_000_000,
        ws_listening=reach.server.is_running,
        store_degraded=in_trouble,
        storage=known,
    )


@health_router.get("/key/proof")
async def key_proof(
    request: Request, reach: Asked, nonce: Annotated[str, Query(pattern=NONCE)]
) -> KeyProofResponse:
    """Prove that this is Cortex, to somebody who is about to show the key. They ask first, on the
    connection on which they will show it, and send a number that they have made up."""

    key = load_token_or_none()
    if key is None:
        raise HTTPException(status_code=503, detail="There is no key.")
    host, port = request.scope["server"]
    greeting = Greeting(OVER_HTTP, nonce, new_nonce(), address(host, port), reach.server.listening_ms())
    return KeyProofResponse(
        nonce=greeting.cortex_nonce, listening_ms=greeting.listening_ms,
        proof=greeting.proof(key, "cortex"),
    )  # fmt: skip


@router.post("/shutdown")
async def shutdown(reach: Asked) -> ShutdownResponse:
    """Quit. The answer goes out first."""

    logger.info("Somebody asked over HTTP that Cortex quits")
    reach.quit()
    return ShutdownResponse.from_clock(reach.clock, status="shutting_down")


@router.post("/dashboard/raise")
async def raise_dashboard(
    reach: Asked, body: DashboardRaiseRequest | None = None
) -> DashboardRaiseResponse:
    """Bring the window of the desktop app to the front, if there is one."""

    target = body.target if body is not None else None
    windows = reach.server.connected("desktop")
    for window in windows:
        window.say(MessageType.RAISE_DASHBOARD.value, {"target": target})
    return DashboardRaiseResponse.from_clock(reach.clock, raised=bool(windows), target=target)


@router.post("/key/another")
async def another_key(reach: Asked) -> AnotherKeyResponse:
    """Make another key. Whoever is connected has come in with the old one, and has to come back."""

    try:
        await asyncio.to_thread(rotate_token)
    except OSError as error:
        logger.error("There is no other key: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="It could not be saved.") from error
    return AnotherKeyResponse.from_clock(
        reach.clock, sent_away=await reach.server.ask_for_the_key_again()
    )


# -- what is stored ---------------------------------------------------------


@router.get("/storage/status")
async def storage_status(reach: Asked) -> StorageStatusResponse:
    """How the database is doing, looked at just now, and how long what is in it is kept."""

    return StorageStatusResponse.from_clock(
        reach.clock,
        storage=await reach.maintenance.health(),
        retention_days=dict(reach.maintenance.retention_days),
    )


@router.post("/storage/copy")
async def storage_copy(reach: Asked) -> StorageCopyResponse:
    """Make a copy of everything, for whoever asks to move it to where the person wants it."""

    try:
        copy = await reach.copy.make()
    except (OSError, StorageError) as error:
        logger.error("No copy of everything could be made: %s", type(error).__name__)
        why = "There is no room for it on this Mac." if _is_full(error) else "It could not be made."
        raise HTTPException(status_code=503, detail=why) from error
    return StorageCopyResponse.from_clock(
        reach.clock, filename=copy.name, bytes_written=copy.stat().st_size
    )


def _is_full(error: Exception) -> bool:
    return isinstance(error, StorageCapacityError) or (
        isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT)
    )


@router.post("/storage/delete")
async def storage_delete(body: StorageDeleteRequest, reach: Asked) -> StorageDeleteResponse:
    """Erase what was asked for, and say what may be left outside.

    Whoever wants everything gone means the browser and the editor too, and perhaps the other
    Macs. They are asked last, because what they keep is needed as long as something can still
    be taken back.
    """

    try:
        if "all" in body.scopes:
            erased = await reach.erase_everything(body.everywhere)
        else:
            erased = await reach.maintenance.erase(body.scopes)
    except ActiveInterventionDataError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return _what_became_of_it(erased, reach)


@router.post("/storage/delete/day")
async def storage_delete_day(body: DayDeleteRequest, reach: Asked) -> StorageDeleteResponse:
    """Erase one day, on this Mac and on all that are linked with it, and say what may be left. Of
    today that is what has happened until now."""

    try:
        erased = await reach.erase_a_day(body.day)
    except ActiveInterventionDataError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except StorageError as error:
        logger.error("A day could not be erased: %s", type(error).__name__)
        some_of_it = isinstance(error, StillThere)
        why = _SOME_OF_IT if some_of_it else "Nothing was erased, because nothing can be written down now."
        raise HTTPException(status_code=503, detail=why) from error
    return _what_became_of_it(erased, reach)


def _what_became_of_it(erased: Erased, reach: Reach) -> StorageDeleteResponse:
    may_stay = (*erased.may_stay, *_not_quite_gone(erased))
    return StorageDeleteResponse.from_clock(
        reach.clock, deleted_counts=erased.counts, vacuumed=erased.vacuumed, may_stay=may_stay
    )


def _not_quite_gone(erased: Erased) -> Iterator[str]:
    if left := erased.counts.get("files_not_removed"):
        yield f"{count(left, 'file').capitalize()} could not be removed."
        yield "Cortex tries again at its next start."
    if not erased.vacuumed:
        yield "Traces of it may still be in Cortex’s own file, which could not be written anew."


__all__ = ["health_router", "router"]
