"""What Cortex writes about itself, for whoever looks for a mistake.

Every module writes with ``logging.getLogger(__name__)``. One event is one line: when, how
serious, from which module, for which request, and what. No line names a page, a file or
anything else of the person.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from enum import StrEnum

from cortex.libs.logging.correlation import get_correlation_id

EVERYTHING = "cortex"
"""The logger above all others of Cortex."""


class EventType(StrEnum):
    """Words that somebody may look for in the log, and that therefore stay the same."""

    AUTH_REJECTED = "auth_rejected"
    """Somebody wanted something without the key of this Mac, or with a wrong one."""
    AUTH_TOKEN_ROTATED = "auth_token_rotated"
    """The person has made a new key."""
    RATE_LIMITED = "rate_limited"
    """Somebody asked too often."""


class _Line(logging.Formatter):
    """For people: ``2026-12-24T03:00:00Z INFO cortex.services.parts: The day begins``."""

    def format(self, record: logging.LogRecord) -> str:
        about = get_correlation_id()
        begins = f"{_when(record)} {record.levelname} {record.name}{f' {about}' if about else ''}"
        return f"{begins}: {super().format(record)}"


class _Json(logging.Formatter):
    """For programs: the same as one object."""

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": _when(record), "level": record.levelname, "logger": record.name,
            "message": record.getMessage(),
        }  # fmt: skip
        if about := get_correlation_id():
            line["correlation_id"] = about
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)


def _when(record: logging.LogRecord) -> str:
    at = datetime.fromtimestamp(record.created, UTC)
    return at.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class _Output(logging.StreamHandler):  # type: ignore[type-arg]
    """What was set up here, as opposed to by somebody else."""


def configure_logging(level: str = "INFO", json_format: bool = False) -> None:
    """Write to the output of this process, from this level on. The last call counts.

    An app that writes to a file of its own has set that up before, and goes on with it.
    """

    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(_Output(sys.stdout))
    for handler in root.handlers:
        if isinstance(handler, _Output):
            handler.setFormatter(_Json() if json_format else _Line())
    root.setLevel(level.upper())


def write_more(on: bool) -> None:
    """Have every module of Cortex write down also what is only of use while looking for a
    mistake. Otherwise they go by the level that holds for all."""

    logging.getLogger(EVERYTHING).setLevel(logging.DEBUG if on else logging.NOTSET)


__all__ = ["EventType", "configure_logging", "write_more"]
