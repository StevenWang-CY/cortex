"""What somebody is with, from what macOS and the programs say.

macOS says which program has the keyboard. Of a browser or an editor that is too little: somebody
who reads in it all day may be with one thing or with fifty. So only its own word counts, which
says the page or the file. It comes a moment later, or never, if Cortex is not connected to it.
"""

from __future__ import annotations

from typing import NamedTuple

from cortex.libs.schemas.context import FileInFront, TabInfo
from cortex.services.estimate import is_read, role_of_page, role_of_program
from cortex.services.estimate.fronts import Role
from cortex.services.noticing.about import is_about

_PASS_BY = frozenset(
    {
        # Cortex itself, as an app and from its source.
        "com.cortex.daemon",
        "org.python.python",
        # What macOS puts in front for a moment.
        "com.apple.ScreenSaver.Engine",
        "com.apple.SecurityAgent",
        "com.apple.Spotlight",
        "com.apple.UserNotificationCenter",
        "com.apple.WindowManager",
        "com.apple.controlcenter",
        "com.apple.coreservices.uiagent",
        "com.apple.dock",
        "com.apple.loginwindow",
        "com.apple.notificationcenterui",
        "com.apple.systemuiserver",
    }
)


class With(NamedTuple):
    """One thing. ``None`` is something of which nobody can tell what it is."""

    thing: str | None
    role: Role = "work"
    reading: bool = False
    told: bool = False
    """It has said itself what is in it. Of any other nobody knows more than which program it is."""


SOMETHING = With(None, reading=True)
"""A browser or an editor that does not say what is in it."""


def passes_by(program: str) -> bool:
    """Whether it is only in front between two things. Whoever is there is still with the last."""

    return program in _PASS_BY


def a_program(program: str, goal: str) -> With:
    """``program`` is empty if macOS cannot tell."""

    role = _for_them(role_of_program(program), program.rpartition(".")[2], goal)
    return With(program or None, role, is_read(program))


def a_page(tab: TabInfo, goal: str) -> With:
    """The site is the thing, and never the title: that changes with every message. A new tab, a
    local file and a page of the browser itself have none, and nobody can tell what they are. Of
    letters, money and health the browser says neither, and only that such a page is there."""

    if not tab.url and not tab.title:
        return With("letters, money or health", _for_them("aside", "mail", goal), True, told=True)
    if not tab.url:
        return SOMETHING
    return With(tab.url, _for_them(role_of_page(tab.tab_type, tab.url), tab.title, goal), True, told=True)


def _for_them(role: Role, name: str, goal: str) -> Role:
    """A lecture about their goal is no aside, and neither is Mail for whoever wants to answer
    mails."""

    return "work" if role == "aside" and is_about(name, goal) else role


def a_file(file: FileInFront, window: str) -> With:
    """The repository, or else this window: it has one folder open, nearly always."""

    return With(file.repository or f"window:{window}", told=True)


__all__ = ["SOMETHING", "With", "a_file", "a_page", "a_program", "passes_by"]
