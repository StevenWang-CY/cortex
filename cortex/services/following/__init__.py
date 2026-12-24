"""What somebody is with: who tells the estimate of focus and strain, and what comes of it.

=====================  =================================================================
:mod:`~.following`     Tells the estimate what is in front, that somebody is there, and what
                       is hard going.
:mod:`~.in_front`      What counts as one thing: a repository, a site, a program.
:mod:`~.names`         Digests in the place of names.
:mod:`~.glances`       When a glance of the camera is worth it, to see whether they are there.
:mod:`~.places`        Where somebody has been in the last hours.
:mod:`~.onward`        What they can go on with, and where they want to begin tomorrow.
:mod:`~.before`        When they were last on the goal of today.
:mod:`~.findings`      What the last weeks have in common, once a week.
:mod:`~.pages`         The two pages of the desktop that are told while they are seen.
:mod:`~.letters`       What the desktop says about all this.
=====================  =================================================================
"""

from cortex.services.following.before import LastOnIt
from cortex.services.following.findings import Findings
from cortex.services.following.following import Following
from cortex.services.following.glances import Glances
from cortex.services.following.letters import AboutFocus
from cortex.services.following.onward import Onward, WhyNot
from cortex.services.following.pages import FocusPage, Pages, SpokenPage
from cortex.services.following.places import Places

__all__ = [
    "AboutFocus",
    "Findings",
    "FocusPage",
    "Following",
    "Glances",
    "LastOnIt",
    "Onward",
    "Pages",
    "Places",
    "SpokenPage",
    "WhyNot",
]
