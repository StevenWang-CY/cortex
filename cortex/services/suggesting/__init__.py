"""What Cortex says, when, and only one thing at a time.

It speaks for four reasons, the rules of :mod:`cortex.services.noticing.rules`, and once a day it may
offer a break. What has to hold besides stands at the top of :mod:`~.suggestions`. If anything of that
does not, Cortex is silent.

========================  ==================================================
:mod:`~.suggestions`      Looks, asks everybody below, offers.
:mod:`~.breaks`           When a break is due.
:mod:`~.gate`             Whether somebody may be spoken to now.
:mod:`~.moment`           Whether they are in the middle of a line.
:mod:`~.writer`           Claude's words for what was noticed, if they can be used.
:mod:`~.card`             The one place where it is shown, and what is pressed there.
:mod:`~.messenger`        Takes a command to the programs, and brings back their reports.
========================  ==================================================

What becomes of an offer is written down by the coordinator in
:mod:`cortex.services.intervention_engine.transaction`. When a reason falls silent because of that,
:mod:`cortex.services.eval.helpfulness` says.
"""

from cortex.services.suggesting.breaks import Breaks
from cortex.services.suggesting.card import Card, Suggestion
from cortex.services.suggesting.gate import Gate
from cortex.services.suggesting.messenger import Messenger
from cortex.services.suggesting.suggestions import Suggestions
from cortex.services.suggesting.writer import ClaudeWriter

__all__ = [
    "Breaks",
    "Card",
    "ClaudeWriter",
    "Gate",
    "Messenger",
    "Suggestion",
    "Suggestions",
]
