"""What the camera can tell of somebody who works, for whoever has switched that on, and what can be
learned from what they say themselves.

======================  ====================================================
:mod:`~.watching`       When the camera opens, and when it closes again.
:mod:`~.sight`          What was seen, word by word, and what follows from it.
:mod:`~.screens`        Which way they look when they look at a screen.
:mod:`~.question`       When they are asked how the last half hour was.
:mod:`~.usual`          What is usual for them of what the camera reads.
:mod:`~.halves`         What was measured in such a half hour, as numbers.
:mod:`~.learning`       What their answers have taught so far, and what that says of now.
:mod:`~.learner`        How that is learned, and when it has proven itself. Arithmetic alone.
======================  ====================================================

A picture becomes a few numbers in :mod:`cortex.services.camera`. Here they become minutes and days
of one person, and stay on this Mac.
"""

from cortex.services.watching.halves import Halves
from cortex.services.watching.learning import Learning, Taught
from cortex.services.watching.question import Question
from cortex.services.watching.sight import SeenNow, Sight
from cortex.services.watching.usual import KINDS, Usual, known
from cortex.services.watching.watching import Standing, Watching

__all__ = [
    "KINDS",
    "Halves",
    "Learning",
    "Question",
    "SeenNow",
    "Sight",
    "Standing",
    "Taught",
    "Usual",
    "Watching",
    "known",
]
