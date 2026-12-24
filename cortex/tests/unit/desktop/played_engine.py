"""The line to a daemon that a test plays. It says what it is told to, and remembers what it hears."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QObject, Signal

from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.views.now import Running
from cortex.libs.schemas.ws_message_types import MessageType


class PlayedEngine(QObject):
    stands = Signal(object)
    heard = Signal(str, object, object)

    def __init__(self) -> None:
        super().__init__()
        self.standing = Standing("running")
        self.there = True
        self.said: list[tuple[str, dict[str, Any]]] = []
        self.names: list[tuple[str | None, str | None]] = []

    def say(
        self, about: MessageType, payload: Mapping[str, Any], *, name: str | None = None,
        answers: str | None = None,
    ) -> bool:
        if self.there:
            self.said.append((about.value, dict(payload)))
            self.names.append((name, answers))
        return self.there

    def is_(self, running: Running) -> None:
        self.standing = Standing(running)
        self.stands.emit(self.standing)

    def tells(self, about: str, said: Mapping[str, Any], question: str | None = None) -> None:
        self.heard.emit(about, dict(said), question)


__all__ = ["PlayedEngine"]
