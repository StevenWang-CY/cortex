"""Which version of the protocol is spoken, and what a message says about its time."""

from __future__ import annotations

import pytest

from cortex.application.clock import SYSTEM_CLOCK, FakeClock
from cortex.libs.schemas.api import ShutdownResponse
from cortex.libs.schemas.protocol import negotiate_protocol, parse_protocol_version
from cortex.libs.schemas.ws_message import WSMessage
from cortex.libs.schemas.ws_message_types import MessageType


@pytest.mark.parametrize(
    ("offers", "spoken"),
    [
        (["3.0"], "3.0"), (["3.9"], "3.0"), (["2.0", "3.1"], "3.0"), (["3.1", "4.0"], "3.0"),
        (["2.0"], None), (["1.0", "2.9"], None), (["4.0"], None), ([], None),
    ],
)  # fmt: skip
def test_a_newer_client_speaks_as_cortex_does_unless_everything_has_changed(
    offers: list[str], spoken: str | None
) -> None:
    assert negotiate_protocol(offers) == spoken


@pytest.mark.parametrize("nonsense", ["", "3", "3.0.1", "three", "3.", "-3.0", "3.0 "])
def test_a_version_is_two_numbers(nonsense: str) -> None:
    with pytest.raises(ValueError):
        parse_protocol_version(nonsense)


def test_what_one_clock_says_is_worth_nothing_without_the_other() -> None:
    with pytest.raises(ValueError, match="are said together, or not at all"):
        ShutdownResponse(observed_at_unix_ms=1)
    with pytest.raises(ValueError, match="are said together, or not at all"):
        WSMessage(type=MessageType.SETTINGS_SYNC, sent_at_unix_ms=1)


def test_an_answer_says_when_it_was_given_by_both_clocks_and_in_no_other_way() -> None:
    clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=7)
    assert ShutdownResponse.from_clock(clock).model_dump() == {
        "observed_at_unix_ms": 1_900_000_000_000, "observed_at_mono_ns": 7, "boot_id": clock.boot_id,
        "status": "shutting_down",
    }  # fmt: skip
    assert ShutdownResponse().boot_id == SYSTEM_CLOCK.boot_id
