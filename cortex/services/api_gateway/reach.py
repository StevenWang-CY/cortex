"""Whom the routes can ask. The daemon hands this over when it builds the application."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from cortex.application.clock import Clock
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.context import TaskContext
from cortex.services.api_gateway.websocket_server import WebSocketServer
from cortex.services.claude import Claude
from cortex.services.eval.policy_repository import PolicyRepository
from cortex.services.llm_engine.facts import Facts
from cortex.services.macs import Macs
from cortex.storage.database import SQLiteDatabase
from cortex.storage.maintenance import Erased, StorageMaintenance
from cortex.storage.whole_copy import WholeCopy


@dataclass(frozen=True, slots=True)
class Reach:
    config: CortexConfig
    clock: Clock
    is_ready: Callable[[], bool]
    """Everything has begun."""
    quit: Callable[[], None]
    """Ends Cortex a moment later, so that whoever has asked gets an answer."""
    server: WebSocketServer
    database: SQLiteDatabase
    maintenance: StorageMaintenance
    copy: WholeCopy
    macs: Macs
    erase_everything: Callable[[bool], Awaitable[Erased]]
    """Here, in browsers and editors, and on every linked Mac if that is asked for."""
    claude: Claude
    context: Callable[[], Awaitable[TaskContext | None]]
    """What somebody has in front of them now, or nothing while Cortex is paused."""
    noticed: Callable[[], Facts | None]
    """What the card shows now."""
    decisions: PolicyRepository
    """What a study has drawn, and what came of it."""


def _reach(request: Request) -> Reach:
    reach: Reach = request.app.state.reach
    return reach


Asked = Annotated[Reach, Depends(_reach)]
"""A route that needs somebody has a parameter ``reach: Asked``."""


__all__ = ["Asked", "Reach"]
