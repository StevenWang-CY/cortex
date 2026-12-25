"""Whatever follows from one request carries the id of that request."""

from __future__ import annotations

from pathlib import Path

from cortex.libs.logging.correlation import (
    correlation_scope,
    get_correlation_id,
    new_correlation_id,
)
from cortex.tests.support.daemon import played
from cortex.tests.support.http import asking


def test_correlation_scope_round_trip() -> None:
    assert get_correlation_id() is None
    with correlation_scope() as cid:
        assert cid.startswith("cid_")
        assert get_correlation_id() == cid
    assert get_correlation_id() is None


def test_correlation_scope_honours_supplied_id() -> None:
    supplied = "cid_deadbeef0000"
    with correlation_scope(supplied) as cid:
        assert cid == supplied
        assert get_correlation_id() == supplied


def test_correlation_scope_nests_cleanly() -> None:
    outer = new_correlation_id()
    inner = new_correlation_id()
    assert outer != inner
    with correlation_scope(outer):
        assert get_correlation_id() == outer
        with correlation_scope(inner):
            assert get_correlation_id() == inner
        # Inner scope restored the outer binding rather than clearing it.
        assert get_correlation_id() == outer
    assert get_correlation_id() is None


async def test_the_name_of_a_request_ends_with_it(tmp_path: Path) -> None:
    async with asking(played(tmp_path)) as http:
        await http.get("/health")
    assert get_correlation_id() is None
