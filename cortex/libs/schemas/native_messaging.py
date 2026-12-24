"""What the browser may ask ``CortexNativeHost`` for, and what it is answered.

A question names its command and nothing else that the host could be made to act on: no path,
no program. Anything that is not in here is refused. An answer names the command again, or it
is an error that says what was wrong.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError


class _Exactly(BaseModel):
    """These fields and no others."""

    model_config = ConfigDict(extra="forbid")


# -- questions ---------------------------------------------------------------


class LaunchMessage(_Exactly):
    """Start Cortex, unless it runs."""

    command: Literal["launch"]


class StopMessage(_Exactly):
    command: Literal["stop"]


class StatusMessage(_Exactly):
    """Whether it runs."""

    command: Literal["status"]


class GetKeyMessage(_Exactly):
    """The key of this Mac, which an extension cannot read by itself. One of version 0.6 asks for it
    by another name and gets none, because it would show it to whoever listens where Cortex does."""

    command: Literal["get_key"]


class RaiseDashboardMessage(_Exactly):
    """Bring the desktop app to the front."""

    command: Literal["raise_dashboard"]
    target: str = Field(..., max_length=64, description="The page to show")


NativeMessage = Annotated[
    LaunchMessage | StopMessage | StatusMessage | GetKeyMessage | RaiseDashboardMessage,
    Field(discriminator="command"),
]


# -- answers -----------------------------------------------------------------


class LaunchResponse(_Exactly):
    command: Literal["launch"]
    status: Literal["launched", "already_running", "timeout", "error"]
    error: str | None = Field(default=None, max_length=4096)


class StopResponse(_Exactly):
    command: Literal["stop"]
    status: Literal["stopped", "error"]
    error: str | None = Field(default=None, max_length=4096)


class DaemonStatusResponse(_Exactly):
    command: Literal["status"]
    status: Literal["running", "stopped"]


class GetKeyResponse(_Exactly):
    command: Literal["get_key"]
    status: Literal["ok"]
    key: str = Field(min_length=32, max_length=1024, pattern=r"^[0-9a-f]+$")


class RaiseDashboardResponse(_Exactly):
    command: Literal["raise_dashboard"]
    status: Literal["ok"]
    http_status: int = Field(ge=100, le=599)


class NativeErrorResponse(_Exactly):
    command: Literal["error"]
    status: Literal["error"] = "error"
    request_command: str | None = Field(default=None, max_length=64)
    error: str = Field(min_length=1, max_length=4096)
    detail: str | None = Field(default=None, max_length=8192)


NativeHostResponse = Annotated[
    LaunchResponse
    | StopResponse
    | DaemonStatusResponse
    | GetKeyResponse
    | RaiseDashboardResponse
    | NativeErrorResponse,
    Field(discriminator="command"),
]

_QUESTION: TypeAdapter[NativeMessage] = TypeAdapter(NativeMessage)
_ANSWER: TypeAdapter[NativeHostResponse] = TypeAdapter(NativeHostResponse)


class NotUnderstood(ValueError):
    """Its first word is a name for the extension, and the rest says more to a developer."""

    def __init__(self, why: str, detail: str = "") -> None:
        super().__init__(why)
        self.why = why
        self.detail = detail


def read_native_message(raw: bytes) -> NativeMessage:
    """Raises :class:`NotUnderstood`."""

    try:
        return _QUESTION.validate_json(raw)
    except ValidationError as error:
        said = "; ".join(
            f"{'.'.join(map(str, mistake['loc'])) or 'it'}: {mistake['msg']}"
            for mistake in error.errors(include_input=False, include_url=False)
        )
        raise NotUnderstood("invalid_message", said) from error


def validate_native_response(answer: Any) -> NativeHostResponse:
    """An answer that the extension will understand. Raises if it is none."""

    return _ANSWER.validate_python(answer)


__all__ = [
    "DaemonStatusResponse",
    "GetKeyMessage",
    "GetKeyResponse",
    "LaunchMessage",
    "LaunchResponse",
    "NativeErrorResponse",
    "NativeHostResponse",
    "NativeMessage",
    "NotUnderstood",
    "RaiseDashboardMessage",
    "RaiseDashboardResponse",
    "StatusMessage",
    "StopMessage",
    "StopResponse",
    "read_native_message",
    "validate_native_response",
]
