"""Answers name only errors that are known, and a message says when it was sent."""

from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.session_history import (
    SessionDetailResponse,
    SessionListResponse,
    TrendsResponse,
)
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.ws_message import WSMessage
from cortex.libs.schemas.ws_message_types import MessageType


def _minimal_report() -> SessionReport:
    now = datetime.now(UTC)
    return SessionReport(
        session_id="abc",
        start_time=now,
        end_time=now,
        duration_seconds=10.0,
    )


def test_a_session_that_does_not_say_in_which_form_it_was_written_is_an_old_one() -> None:
    """Today's say so themselves."""

    assert _minimal_report().schema_version == 1


def test_session_report_schema_version_rejects_zero() -> None:
    with pytest.raises(ValidationError):
        SessionReport(
            schema_version=0,
            session_id="abc",
            start_time=datetime.now(UTC),
            end_time=datetime.now(UTC),
            duration_seconds=10.0,
        )


# ─── SessionDetailResponse.error ───────────────────────────────────────


def test_session_detail_response_handler_not_registered_is_valid() -> None:
    msg = SessionDetailResponse(report=None, error="handler_not_registered")
    assert msg.error == "handler_not_registered"


def test_session_detail_response_rejects_unknown_error() -> None:
    with pytest.raises(ValidationError):
        SessionDetailResponse(report=None, error="random_string")  # type: ignore[arg-type]


# ─── SessionListResponse.error ─────────────────────────────────────────


def test_session_list_response_accepts_documented_errors() -> None:
    for code in (
        "internal",
        "daemon_unavailable",
        "no_cache",
        "invalid_request",
        "handler_not_registered",
    ):
        SessionListResponse(error=code)  # type: ignore[arg-type]


def test_session_list_response_rejects_unknown_error() -> None:
    with pytest.raises(ValidationError):
        SessionListResponse(error="oops")  # type: ignore[arg-type]


# ─── TrendsResponse.error ──────────────────────────────────────────────


def test_trends_response_accepts_documented_errors() -> None:
    for code in (
        "internal",
        "daemon_unavailable",
        "no_cache",
        "invalid_window",
        "handler_not_registered",
    ):
        TrendsResponse(window="week", error=code)  # type: ignore[arg-type]


def test_trends_response_rejects_unknown_error() -> None:
    with pytest.raises(ValidationError):
        TrendsResponse(window="week", error="bogus")  # type: ignore[arg-type]


# ─── WSMessage.timestamp uses epoch seconds ────────────────────────────


def test_ws_message_timestamp_is_unix_epoch_seconds() -> None:
    """The default factory now stamps wall-clock seconds. Verify it's
    within a couple of seconds of ``time.time()`` rather than the
    much smaller process-uptime number ``time.monotonic`` would return.
    """
    before = time.time()
    msg = WSMessage(type=MessageType.STATE_UPDATE)
    after = time.time()
    # Allow some slop for slow CI; the point is to distinguish epoch
    # seconds (~1.7e9 today) from monotonic (~hundreds at most).
    assert before - 1 <= msg.timestamp <= after + 1
    assert msg.timestamp > 1_000_000_000.0  # well beyond any monotonic uptime
