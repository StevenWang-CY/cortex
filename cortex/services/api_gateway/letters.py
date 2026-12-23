"""What a client may say, and who hears it.

For every kind of message there is one line in a table: what has to be in it, from whom it
may come, and who takes it. A message that is not in the table, comes from somebody else or
has the wrong content is dropped here, and nobody behind has to look twice.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from cortex.libs.logging.correlation import correlation_scope
from cortex.libs.ports.clients import Kind
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.services.api_gateway.line import Line

logger = logging.getLogger(__name__)

Content = TypeVar("Content", bound=BaseModel)

ANYBODY: tuple[Kind, ...] = ("desktop", "chrome", "edge", "vscode")


class Anything(BaseModel):
    """The one who takes it looks at the content."""

    model_config = ConfigDict(extra="allow")

    @property
    def said(self) -> dict[str, Any]:
        return dict(self.model_extra or {})


@dataclass(frozen=True, slots=True)
class Letter(Generic[Content]):
    """One kind of message. ``answers`` is what goes back, if it is a question."""

    content: type[Content]
    take: Callable[[Line, Content], Awaitable[BaseModel | None]]
    whose: tuple[Kind, ...] = ANYBODY
    answers: MessageType | None = None


Table = Mapping[MessageType, Letter[Any]]


class Letters:
    """Opens what comes in, and hands it on."""

    def __init__(self, table: Table) -> None:
        self._table = table

    async def take(
        self, line: Line, about: MessageType, payload: Mapping[str, Any], question: str | None
    ) -> None:
        letter = self._table.get(about)
        if letter is None:
            logger.debug("Nobody here takes %s", about.value)
            return
        if line.kind not in letter.whose:
            logger.warning("%s may not say %s", line.kind, about.value)
            return
        try:
            content = letter.content.model_validate(dict(payload))
        except ValidationError as error:
            # Not what it said: that may name a page or a file.
            logger.warning(
                "%s from %s makes no sense (%d mistakes)",
                about.value, line.kind, error.error_count(),
            )  # fmt: skip
            self._apologize(line, letter, question, "it makes no sense")
            return
        try:
            with correlation_scope(question):
                answer = await letter.take(line, content)
        except Exception:
            logger.exception("%s could not be carried out", about.value)
            self._apologize(line, letter, question, "it could not be carried out")
            return
        if letter.answers is not None and answer is not None:
            line.say(letter.answers.value, answer.model_dump(mode="json"), answers=question)

    @staticmethod
    def _apologize(line: Line, letter: Letter[Any], question: str | None, why: str) -> None:
        """Whoever has asked something is told that there is no answer."""

        if letter.answers is not None:
            error = {"code": "no_answer", "detail": why}
            line.say(MessageType.ERROR.value, error, answers=question)


__all__ = ["ANYBODY", "Anything", "Letter", "Letters", "Table"]
