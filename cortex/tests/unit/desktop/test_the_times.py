"""How long the end may take: the times of everybody who waits for it, beside one another."""

from __future__ import annotations

from cortex.apps.desktop_shell.app import engine, life
from cortex.apps.desktop_shell.views import errands
from cortex.libs.utils import daemon_process
from cortex.services import runtime_daemon


def test_nobody_is_cut_off_who_still_has_time() -> None:
    """What was pressed last is still done, Cortex hears what was said last, and then it puts things
    away. The program waits for all of that, and whoever has asked for the end, a browser or macOS,
    waits for the program."""

    assert errands._A_MOMENT + engine._LAST_WORDS + runtime_daemon.ENDS_WITHIN <= life.WITHIN
    assert life.WITHIN + life._A_MOMENT < daemon_process.ENDS_WITHIN == 20
