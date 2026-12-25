"""When there is something worth saying, and what Cortex could do about it.

Four rules watch what happens on the screen. None of them guesses how a person
feels, and none speaks unless there is one step it could take for them that can be
taken back. They run on this Mac and send nothing anywhere.

======================  ====================================================
:mod:`~.look`           What can be seen at one moment.
:mod:`~.rules`          What is worth saying about it.
:mod:`~.pages`          Which official page explains an error or an algorithm.
:mod:`~.about`          Whether a goal, a title and a page speak of the same.
:mod:`~.noticing`       Asks the rules, says nothing twice, writes the plan.
======================  ====================================================

Whether the person may be spoken to at all is not decided here. Somebody who may
not be disturbed now is told later, if it is still true then.
"""

from cortex.services.noticing.look import File, Going, Look, file_in, look_at
from cortex.services.noticing.noticing import Noticing, as_plan
from cortex.services.noticing.rules import HardGoing, Noticed, Question

__all__ = [
    "File", "Going", "HardGoing", "Look", "Noticed", "Noticing", "Question", "as_plan", "file_in",
    "look_at",
]  # fmt: skip
