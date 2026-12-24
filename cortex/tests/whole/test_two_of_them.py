"""Somebody opens Cortex, and it runs already."""

from __future__ import annotations

import signal
from pathlib import Path

import pytest

from cortex.tests.support.program import Home
from cortex.tests.whole.conftest import Opens


def test_the_second_one_brings_the_first_to_the_front_and_goes(opens: Opens) -> None:
    first = opens().ready()
    second = opens(ports=first.ports)
    assert second.ends(within=20) == 0
    assert first.health()["ready"], "and nothing has happened to that one"
    first.send(signal.SIGTERM)
    # In the log are both, for they have one home.
    assert first.ends(within=15) == 0
    assert "Cortex runs already, as" in first.log and "Cortex daemon stopped" in first.log


@pytest.mark.parametrize(("planted", "told"), [
    (["macOS names nobody who listens"], "Another account of this Mac has it open."),
    ([], "It does not answer."),
])
def test_one_with_another_key_stays_and_somebody_is_told(
    opens: Opens, tmp_path: Path, planted: list[str], told: str
) -> None:
    """That of another account has another home, and lets nobody in who comes from here. If it
    belongs to this one it is an earlier version, and does not even know what it is asked."""

    first = opens().ready()
    second = opens(*planted, at=Home(tmp_path / "with another key"), hand=True, ports=first.ports)
    second.reads(told)
    second.reads(told, "menu")
    second.does("menu", "Quit Cortex")
    assert second.ends(within=15) == 0
    assert first.health()["ready"]
    first.send(signal.SIGTERM)
    assert first.ends(within=15) == 0
    assert first.in_order() == []
