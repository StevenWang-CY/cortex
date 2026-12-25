"""Which kinds of change somebody may agree to on this Mac.

A press on a button is consent to exactly what the button says, and Cortex begins
nothing by itself. So there are no degrees: a kind of change may be offered here, or it
may not.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

KINDS: Mapping[str, int] = MappingProxyType(
    {
        "open_url": 3,
        "search_error": 2,
        "highlight_tab": 1,
        "resume_last_active_file": 3,
        "open_workspace_file": 3,
    }
)
"""Every kind of change there is. ``intervention_engine/manifest.py`` says who makes it.

The number is the level of consent that versions up to 0.6 asked for. It is still a part
of every manifest, and decides nothing.
"""


class ConsentPolicy:
    """What is allowed here: every kind of change, until the person switches one off."""

    def __init__(self, switched_off: Iterable[str] = ()) -> None:
        self.switched_off = frozenset(switched_off)

    def allows(self, kind: str) -> bool:
        return kind in KINDS and kind not in self.switched_off


__all__ = ["KINDS", "ConsentPolicy"]
