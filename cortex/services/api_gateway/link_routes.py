"""Linking Macs, as the desktop asks for it.

One route for each thing that can be pressed on the page "Your Macs". The answer only says that it
was done or has begun: how it looks then comes as ``MACS_VIEW``, to every window. What came to
nothing is answered with ``409`` and a sentence for the person.

No key and no code is ever in an address, an answer or the log.
"""

from __future__ import annotations

from collections.abc import Awaitable

from fastapi import APIRouter, HTTPException

from cortex.libs.schemas.link import (
    Answer,
    Done,
    GiveKey,
    Rename,
    Share,
    ShowCode,
    SpeakApart,
    Unlink,
    UseCode,
)
from cortex.services.api_gateway.reach import Asked
from cortex.services.macs import Refused

router = APIRouter(prefix="/link")


async def _done(press: Awaitable[None]) -> Done:
    try:
        await press
    except Refused as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    return Done()


@router.post("/code")
async def show_code(body: ShowCode, reach: Asked) -> Done:
    return await _done(reach.macs.show_code(body.relay or "", body.door_key or ""))


@router.post("/code/hide")
async def hide_code(reach: Asked) -> Done:
    return await _done(reach.macs.hide_code())


@router.post("/answer")
async def answer(body: Answer, reach: Asked) -> Done:
    return await _done(reach.macs.answer(body.yes))


@router.post("/join")
async def join(body: UseCode, reach: Asked) -> Done:
    return await _done(reach.macs.join(body.relay, body.code))


@router.post("/join/stop")
async def stop_joining(reach: Asked) -> Done:
    return await _done(reach.macs.stop_joining())


@router.post("/name")
async def rename(body: Rename, reach: Asked) -> Done:
    return await _done(reach.macs.rename(body.label))


@router.post("/unlink")
async def unlink(body: Unlink, reach: Asked) -> Done:
    return await _done(reach.macs.unlink(body.mac))


@router.post("/leave")
async def leave(reach: Asked) -> Done:
    return await _done(reach.macs.leave())


@router.post("/share")
async def share(body: Share, reach: Asked) -> Done:
    return await _done(reach.macs.share(body.what, body.on))


@router.post("/apart")
async def speak_apart(body: SpeakApart, reach: Asked) -> Done:
    return await _done(reach.macs.speak_apart(body.on))


@router.post("/door")
async def use_door_key(body: GiveKey, reach: Asked) -> Done:
    return await _done(reach.macs.use_door_key(body.door_key))


@router.post("/retry")
async def retry(reach: Asked) -> Done:
    return await _done(reach.macs.retry())


__all__ = ["router"]
