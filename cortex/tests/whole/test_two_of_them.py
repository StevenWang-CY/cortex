"""Somebody opens Cortex, and it runs already."""

from __future__ import annotations

import signal
from pathlib import Path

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


def test_that_of_another_account_stays_and_somebody_is_told(opens: Opens, tmp_path: Path) -> None:
    """It has another home, and so another key: it lets nobody in who comes from here."""

    first = opens().ready()
    second = opens(at=Home(tmp_path / "of somebody else"), hand=True, ports=first.ports)
    second.reads("Another account of this Mac has it open.")
    second.reads("Another account of this Mac has it open.", "menu")
    second.does("menu", "Quit Cortex")
    assert second.ends(within=15) == 0
    assert first.health()["ready"]
    first.send(signal.SIGTERM)
    assert first.ends(within=15) == 0
    assert first.in_order() == []
