"""How undivided somebody's time is, and what is hard going for them.

=====================  =================================================================
:mod:`~.estimate`      The one object that everybody else tells and asks.
:mod:`~.fronts`        What was in front, what it belonged to, and when anybody was there.
:mod:`~.roles`         What programs and pages are to somebody who works.
:mod:`~.focus`         How undivided five minutes were, and pieces of time with one thing.
:mod:`~.hard`          What can be pointed at, and for how long somebody's own word holds.
:mod:`~.told`          What was measured and what the person said, read together.
:mod:`~.rows`          What is kept of it.
:mod:`~.weeks`         What somebody's days have in common.
:mod:`~.numbers`       What was measured, and in which data.
=====================  =================================================================

It chooses when something is said and which fact is worth a line, and starts nothing. It
stays on this Mac, and is forgotten with the day it belongs to.
"""

from cortex.services.estimate.estimate import Away, Estimate, Now, Unknown
from cortex.services.estimate.hard import (
    Answer,
    Fact,
    FailedAttempts,
    Said,
    SameError,
    called,
    words,
)
from cortex.services.estimate.roles import is_read, role_of_page, role_of_program
from cortex.services.estimate.rows import Rows
from cortex.services.estimate.told import Five, Hard, Piece, Told
from cortex.services.estimate.weeks import Usual

__all__ = [
    "Answer",
    "Away",
    "Estimate",
    "Fact",
    "FailedAttempts",
    "Five",
    "Hard",
    "Now",
    "Piece",
    "Rows",
    "Said",
    "SameError",
    "Told",
    "Unknown",
    "Usual",
    "called",
    "is_read",
    "role_of_page",
    "role_of_program",
    "words",
]
