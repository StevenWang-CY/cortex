"""The envelope of every message: what is about, when it was said, and what it answers."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.ws_message import WSMessage
from cortex.libs.schemas.ws_message_types import MessageType


def test_construct_with_string_literal() -> None:
    msg = WSMessage(type="STATE_UPDATE", payload={"state": "FLOW"})
    assert msg.type == "STATE_UPDATE"
    assert isinstance(msg.type, str)


def test_construct_with_enum_member() -> None:
    msg = WSMessage(type=MessageType.STATE_UPDATE, payload={})
    assert msg.type == "STATE_UPDATE"
    assert isinstance(msg.type, str)


def test_unknown_type_rejected() -> None:
    """A name that nobody knows is noticed where it is written."""
    with pytest.raises(ValidationError):
        WSMessage(type="STAT_UPDATE", payload={})  # typo


def test_a_message_is_read_as_it_was_written() -> None:
    original = WSMessage(
        type=MessageType.SUGGESTION_VIEW,
        payload={"headline": "Focus on one thing"},
        sequence=10,
        correlation_id="cid_abc",
        target_client_types=["chrome", "vscode"],
        source_client_type="daemon",
    )
    assert WSMessage.from_json(original.to_json()) == original


def test_default_payload_is_empty_dict() -> None:
    msg = WSMessage(type=MessageType.SHUTDOWN)
    assert msg.payload == {}


def test_unknown_keys_are_ignored() -> None:
    """A newer client may say more than is known here."""
    raw = json.dumps(
        {
            "type": "STATE_UPDATE",
            "payload": {},
            "sequence": 0,
            "future_field": "ignored",
        }
    )
    msg = WSMessage.from_json(raw)
    assert not hasattr(msg, "future_field")
