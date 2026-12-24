"""A session says in which form it was written down, and a message when it was sent."""

from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.ws_message import WSMessage
from cortex.libs.schemas.ws_message_types import MessageType


def _report(**more: int) -> SessionReport:
    now = datetime.now(UTC)
    return SessionReport(
        session_id="abc", start_time=now, end_time=now, duration_seconds=10.0, **more
    )


def test_a_session_that_does_not_say_in_which_form_it_was_written_is_an_old_one() -> None:
    """Today's say so themselves."""

    assert _report().schema_version == 1
    with pytest.raises(ValidationError):
        _report(schema_version=0)


def test_a_message_says_when_it_was_sent_by_the_clock_on_the_wall() -> None:
    before = time.time_ns() // 1_000_000
    message = WSMessage(type=MessageType.STATE_UPDATE)
    assert before <= message.sent_at_unix_ms <= time.time_ns() // 1_000_000
