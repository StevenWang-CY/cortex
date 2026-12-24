"""An update in the middle of a day does not fill up the limit of that day."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from cortex.services.keeping.spending import spent_before_the_update
from cortex.tests.unit.keeping.conftest import at

NOW = at(14)


@pytest.mark.parametrize("wrapped", [True, False])
def test_what_an_older_version_had_spent_today_is_found(tmp_path: Path, wrapped: bool) -> None:
    today = datetime.fromtimestamp(NOW / 1000).date().isoformat()
    days = {today: {"total_usd": 1.2}, "2026-12-01": {"total_usd": 9.0}}
    ledger = tmp_path / "cost_ledger.json"
    ledger.write_text(json.dumps({"schema_version": 1, "days": days} if wrapped else days))
    assert spent_before_the_update(ledger, NOW) == 1_200_000


@pytest.mark.parametrize("text", ["", "[]", '{"days": 3}', "{", '{"days": {}}'])
def test_a_ledger_that_makes_no_sense_has_nothing_in_it(tmp_path: Path, text: str) -> None:
    ledger = tmp_path / "cost_ledger.json"
    ledger.write_text(text)
    assert spent_before_the_update(ledger, NOW) == 0


def test_there_may_be_none(tmp_path: Path) -> None:
    assert spent_before_the_update(tmp_path / "cost_ledger.json", NOW) == 0
