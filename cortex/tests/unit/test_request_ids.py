"""An id that a caller chooses is echoed and logged, so it has to look like one."""

from __future__ import annotations

from pathlib import Path

import pytest

from cortex.services.api_gateway.request_ids import (
    MAX_CORRELATION_ID_LENGTH,
    sanitize_correlation_id,
)
from cortex.tests.support.daemon import played
from cortex.tests.support.http import asking


@pytest.mark.parametrize(
    "good", ["cid_3f9a1b2c8d0e", "ask_1", "a.b:c-d_e", "a" * MAX_CORRELATION_ID_LENGTH]
)
def test_what_looks_like_an_id_is_taken(good: str) -> None:
    assert sanitize_correlation_id(good) == good


@pytest.mark.parametrize(
    "bad", ["", "two words", "a\nline", "a" * (MAX_CORRELATION_ID_LENGTH + 1), None, 12]
)
def test_anything_else_is_not(bad: object) -> None:
    assert sanitize_correlation_id(bad) is None


async def test_over_http_a_new_one_takes_its_place(tmp_path: Path) -> None:
    async with asking(played(tmp_path)) as http:

        async def echoed(chosen: str | None) -> str:
            headers = {} if chosen is None else {"X-Cortex-Request-ID": chosen}
            return (await http.get("/health", headers=headers)).headers["X-Cortex-Request-ID"]

        assert await echoed("cid-ok_1.2:3") == "cid-ok_1.2:3"
        for unfit in (None, "x" * 5000, "bad id\twith-control"):
            assert (await echoed(unfit)).startswith("cid_")


async def test_a_page_that_a_browser_lets_ask_can_read_the_name(tmp_path: Path) -> None:
    async with asking(played(tmp_path)) as http:
        answer = await http.get("/health", headers={"Origin": "http://localhost:3000"})
    assert answer.headers["Access-Control-Expose-Headers"] == "X-Cortex-Request-ID"
