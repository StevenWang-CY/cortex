"""What Cortex says, when, and only one thing at a time.

========================  ==================================================
:mod:`~.suggestions`      Looks, asks everybody below, offers.
:mod:`~.gate`             Whether somebody may be spoken to now.
:mod:`~.breaks`           When a break is due, for those who want to be told.
:mod:`~.writer`           Claude's words for what was noticed, if they can be used.
:mod:`~.card`             The one place where it is shown, and what is pressed there.
:mod:`~.messenger`        Takes a command to the programs, and brings back their reports.
========================  ==================================================

What is worth saying is decided in :mod:`cortex.services.noticing`. What becomes of an
offer is written down by the coordinator in
:mod:`cortex.services.intervention_engine.transaction`.
"""

from cortex.services.suggesting.breaks import Breaks
from cortex.services.suggesting.card import Card, Suggestion
from cortex.services.suggesting.gate import Gate, MacSurroundings
from cortex.services.suggesting.messenger import Messenger
from cortex.services.suggesting.suggestions import Suggestions
from cortex.services.suggesting.writer import ClaudeWriter

__all__ = [
    "Breaks",
    "Card",
    "ClaudeWriter",
    "Gate",
    "MacSurroundings",
    "Messenger",
    "Suggestion",
    "Suggestions",
]
