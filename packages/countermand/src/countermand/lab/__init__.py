"""A laboratory for protocols: run them under crashes, delays and duplicates.

Every run is decided by a :class:`Tape`, so a failure can be replayed exactly
and shortened to the few events that matter.
"""

from countermand.lab.drive import drive
from countermand.lab.explore import (
    Failure,
    Findings,
    Move,
    Story,
    explore,
    play,
    replay,
)
from countermand.lab.tape import Tape, shorten
from countermand.lab.world import (
    Broken,
    Crash,
    Flight,
    Machine,
    Note,
    Weather,
    World,
    lanes,
)

__all__ = [
    "Broken",
    "Crash",
    "Failure",
    "Findings",
    "Flight",
    "Machine",
    "Move",
    "Note",
    "Story",
    "Tape",
    "Weather",
    "World",
    "drive",
    "explore",
    "lanes",
    "play",
    "replay",
    "shorten",
]
