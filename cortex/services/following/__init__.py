"""What somebody is with: who tells the estimate of focus and strain, and what comes of it.

=====================  =================================================================
:mod:`~.following`     Tells the estimate what is in front, that somebody is there, and what
                       is hard going.
:mod:`~.in_front`      What counts as one thing: a repository, a site, a program.
:mod:`~.names`         Digests in the place of names.
:mod:`~.glances`       When a glance of the camera is worth it, to see whether they are there.
:mod:`~.places`        Where somebody has been in the last hours.
:mod:`~.silent`        How long they were in programs that do not say what is in them.
:mod:`~.onward`        What they can go on with, and where they want to begin tomorrow.
:mod:`~.before`        When they were on this goal before.
:mod:`~.pages`         The three pages of the desktop that are told while they are seen.
:mod:`~.letters`       What the desktop says about all this.
=====================  =================================================================
"""

from cortex.services.following.before import LastOnIt
from cortex.services.following.following import Following
from cortex.services.following.glances import Glances
from cortex.services.following.letters import AboutFocus
from cortex.services.following.names import Names
from cortex.services.following.onward import Onward, WhyNot
from cortex.services.following.pages import CameraPage, FocusPage, Pages, SpokenPage
from cortex.services.following.places import Places
from cortex.services.following.silent import Silent

__all__ = [
    "AboutFocus",
    "CameraPage",
    "FocusPage",
    "Following",
    "Glances",
    "LastOnIt",
    "Names",
    "Onward",
    "Pages",
    "Places",
    "Silent",
    "SpokenPage",
    "WhyNot",
]
