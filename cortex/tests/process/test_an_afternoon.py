"""Two Macs, a relay and a browser, killed by chance in the middle of whatever somebody does.

``CORTEX_PROCESS_SECONDS=1800 CORTEX_PROCESS_SEED=7 pytest cortex/tests/process`` goes on for longer,
and elsewhere.
"""

from __future__ import annotations

import os
from pathlib import Path

from cortex.tests.process.afternoon import Afternoon, tell
from cortex.tests.process.macs import macs_at_a_relay

SECONDS = float(os.environ.get("CORTEX_PROCESS_SECONDS", "15"))
SEED = int(os.environ.get("CORTEX_PROCESS_SEED", "1"))


async def test_whatever_is_killed_nothing_is_lost_and_nothing_done_twice(tmp_path: Path) -> None:
    async with macs_at_a_relay(tmp_path, "Mac Studio", "MacBook") as (relay, macs):
        story = Afternoon(relay, macs, SEED)
        try:
            await story.goes_on(SECONDS)
        except Exception as error:
            raise AssertionError(f"seed {SEED}: {error}\n{tell(story)}") from error
        print(tell(story).splitlines()[0])
        for mac in macs:
            assert "Traceback" not in mac.log, mac.log[-3000:]
    assert story.rounds > 1 and story.kills.total()
