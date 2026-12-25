"""What an update takes over of what an older version had kept."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from cortex.services.keeping.updating import COSTS, take_over_costs
from cortex.storage.database import StorageError
from cortex.tests.unit.keeping.conftest import at

NOW = at(14)


async def taken_over(folder: Path) -> list[int]:
    """What was added to the account of today, in millionths of a dollar."""

    added: list[int] = []

    async def add(micros: int) -> None:
        added.append(micros)

    await take_over_costs(add, folder, NOW)
    return added


@pytest.mark.parametrize("wrapped", [True, False])
async def test_what_an_older_version_had_spent_today_is_taken_over_once(
    tmp_path: Path, wrapped: bool
) -> None:
    today = datetime.fromtimestamp(NOW / 1000).date().isoformat()
    days = {today: {"total_usd": 1.2}, "2026-12-01": {"total_usd": 9.0}}
    (tmp_path / COSTS).write_text(json.dumps({"schema_version": 1, "days": days} if wrapped else days))
    assert await taken_over(tmp_path) == [1_200_000]
    assert await taken_over(tmp_path) == []


async def test_what_cannot_be_written_down_is_taken_over_at_the_next_start(tmp_path: Path) -> None:
    today = datetime.fromtimestamp(NOW / 1000).date().isoformat()
    (tmp_path / COSTS).write_text(json.dumps({"days": {today: {"total_usd": 1.2}}}))

    async def full(micros: int) -> None:
        raise StorageError("the disk is full")

    await take_over_costs(full, tmp_path, NOW)
    assert await taken_over(tmp_path) == [1_200_000]


@pytest.mark.parametrize("text", ["", "[]", '{"days": 3}', "{", '{"days": {}}'])
async def test_a_ledger_that_makes_no_sense_has_nothing_in_it(tmp_path: Path, text: str) -> None:
    (tmp_path / COSTS).write_text(text)
    assert await taken_over(tmp_path) == []
