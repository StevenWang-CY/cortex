"""Which version of the protocol is spoken, and what a message says about its time."""

from __future__ import annotations

import json

import pytest

from cortex.libs.schemas.api import ShutdownResponse
from cortex.libs.schemas.protocol import negotiate_protocol
from cortex.libs.schemas.ws_message import WSMessage
from cortex.libs.schemas.ws_message_types import MessageType


def test_minor_versions_negotiate_down_without_crossing_major() -> None:
    assert negotiate_protocol(["2.9"]) == "2.0"
    assert negotiate_protocol(["1.8"]) == "1.0"
    assert negotiate_protocol(["3.0"]) is None
    assert negotiate_protocol(["not-a-version"]) is None


def test_legacy_envelope_never_invents_monotonic_provenance() -> None:
    legacy = WSMessage.from_json(json.dumps({
        "type": "STATE_UPDATE",
        "payload": {},
        "timestamp": 123.5,
    }))
    assert legacy.schema_version == "1.0"
    assert legacy.protocol_version == "1.0"
    assert legacy.sent_at_unix_ms == 123_500
    assert legacy.sent_at_mono_ns == 0
    assert legacy.boot_id.int == 0


def test_partial_dual_clock_metadata_fails_closed() -> None:
    with pytest.raises(ValueError, match="must be supplied together"):
        ShutdownResponse(observed_at_unix_ms=1)

    with pytest.raises(ValueError, match="must be supplied together"):
        WSMessage(type=MessageType.SETTINGS_SYNC, sent_at_unix_ms=1)
