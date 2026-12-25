"""Programs that are connected, for the tests of whoever talks to them."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from cortex.libs.ports.clients import Kind
from cortex.libs.schemas.views import SuggestionView

Answer = Callable[[Mapping[str, Any]], Mapping[str, Any]]


@dataclass
class FakeClient:
    """Writes down what it is told, and answers what a test says it answers."""

    id: str
    kind: Kind
    heard: list[tuple[str, Mapping[str, Any]]] = field(default_factory=list)
    answers: dict[str, Answer] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)
    open: bool = True
    program: str = ""
    since: int = 0

    def say(self, what: str, payload: Mapping[str, Any], *, answers: str | None = None) -> None:
        self.heard.append((what, payload))

    async def ask(
        self, what: str, payload: Mapping[str, Any] | None = None, *, within: float
    ) -> Mapping[str, Any]:
        self.asked.append(what)
        answer = self.answers.get(what)
        return {} if answer is None else answer(payload or {})

    def told(self, what: str) -> list[Mapping[str, Any]]:
        return [payload for name, payload in self.heard if name == what]

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self.heard]


class FakeClients:
    """Those that are there. The latest one comes first."""

    def __init__(self, *there: FakeClient) -> None:
        self.there = list(there)

    def connected(self, *kinds: Kind) -> Sequence[FakeClient]:
        return [client for client in reversed(self.there) if not kinds or client.kind in kinds]

    def comes(self, client: FakeClient) -> FakeClient:
        self.there.append(client)
        return client

    def goes(self, client: FakeClient) -> None:
        self.there.remove(client)
        client.open = False


def desktop() -> FakeClient:
    return FakeClient("shell", "desktop")


def browser(name: str = "browser_1", kind: Kind = "chrome") -> FakeClient:
    return FakeClient(name, kind)


def editor(name: str = "editor_1") -> FakeClient:
    return FakeClient(name, "vscode")


def card_of(client: FakeClient) -> SuggestionView:
    """The document it was shown last."""

    return SuggestionView.model_validate(client.told("SUGGESTION_VIEW")[-1])
