"""What can be seen at one moment."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from cortex.libs.schemas.context import EditorContext, TabInfo, TaskContext
from cortex.libs.schemas.leetcode import LeetCodeContext

WORKING = 60.0
"""Seconds since the last key or movement. Longer ago, and nobody can say that
somebody is still working on what they have in front of them."""

PRESENT = 10 * 60.0
"""Seconds since then for which somebody may still be reading or watching."""

LONGEST_GAP = 45.0
"""Seconds between two looks. What went on in a longer gap, nobody has seen, and it
does not count."""

Front = Literal["editor", "browser", "other"]


@dataclass(frozen=True, slots=True)
class Fault:
    """An error the editor has found."""

    message: str
    line: int
    source: str = ""
    """Who found it: ``ts``, ``Pylance``, ``rustc``."""
    code: str = ""
    """What they call it: ``2322``, ``reportArgumentType``, ``E0382``."""

    @property
    def in_full(self) -> str:
        """"line 88 (Pyright, reportCallIssue): 'str' object is not callable", on one line."""

        by = ", ".join(part for part in (self.source, self.code) if part)
        return f"line {self.line}{by and f' ({by})'}: {' '.join(self.message.split())}"


@dataclass(frozen=True, slots=True)
class File:
    """The file in front, and the lines of it in sight."""

    path: str
    first: int
    last: int
    faults: tuple[Fault, ...] = ()

    @property
    def name(self) -> str:
        return self.path.replace("\\", "/").rsplit("/", 1)[-1]

    @property
    def line(self) -> int:
        """The one in the middle of the window."""

        return max(1, (self.first + self.last) // 2)


@dataclass(frozen=True, slots=True)
class Page:
    """A tab, and the page in it. Of its address only the site is known."""

    tab: int
    digest: str
    title: str
    site: str
    kind: str

    @property
    def host(self) -> str:
        return (urlsplit(self.site).hostname or "").removeprefix("www.")


@dataclass(frozen=True, slots=True)
class Going:
    """How it goes for them, as far as anybody can tell. It makes a rule quicker or slower,
    and is never what a rule goes by."""

    deep: bool = False
    """They have been with one thing for a while."""
    hard: bool = False
    """They said, not long ago, that it is hard going."""
    failed: float | None = None
    """When something they had started failed last, a test or a build, on the clock of the looks."""
    worked: float = 0.0
    """Seconds of work since they last had a break."""
    rested: float = 0.0
    """Seconds for which that break had lasted. 0 if nobody knows of one."""


@dataclass(frozen=True, slots=True)
class Look:
    at: float
    """Seconds on a clock that is never set and goes on while the Mac sleeps."""
    working: bool
    present: bool
    front: Front = "other"
    file: File | None = None
    """In front of the editor, even while another program is in front of that."""
    page: Page | None = None
    """In front of the browser, likewise."""
    pages: tuple[Page, ...] = ()
    goal: str = ""
    attempt: LeetCodeContext | None = None
    """At a problem on LeetCode, if that is the page in front."""
    going: Going = Going()
    time: Callable[[float], str] = lambda at: ""
    """A moment on that clock, as somebody reads it on the wall: "9:03". Empty if nobody says it."""


def look_at(
    context: TaskContext,
    *,
    at: float,
    idle: float | None,
    goal: str = "",
    attempt: LeetCodeContext | None = None,
    going: Going = Going(),
    time: Callable[[float], str] = lambda at: "",
) -> Look:
    """Take what the editor and the browser have reported.

    ``idle`` is the time in seconds since the last key or movement, or ``None`` if
    nobody can tell. Then nobody counts as being there.
    """

    editor, browser = context.editor_context, context.browser_context
    pages = _pages(browser.all_tabs) if browser else ()
    return Look(
        at=at,
        working=idle is not None and idle < WORKING,
        present=idle is not None and idle < PRESENT,
        front=_FRONTS.get(context.active_app, "other"),
        file=file_in(editor) if editor and editor.file_path else None,
        page=_in_front(browser.active_tab_title, browser.all_tabs, pages) if browser else None,
        pages=pages,
        goal=" ".join(goal.split()),
        attempt=attempt,
        going=going,
        time=time,
    )


_FRONTS: dict[str, Front] = {"vscode": "editor", "chrome": "browser"}


def file_in(editor: EditorContext) -> File:
    first, last = editor.visible_range
    return File(
        path=editor.file_path,
        first=first,
        last=last,
        faults=tuple(
            Fault(found.message, found.line, found.source or "", found.code or "")
            for found in editor.diagnostics
            if found.severity == "error"
        ),
    )


def _pages(tabs: Sequence[TabInfo]) -> tuple[Page, ...]:
    """Without a digest of its address a tab cannot be found again later. And of letters, money and
    health the browser only says that such a page is there. No rule has anything to say about it."""

    return tuple(
        Page(tab.tab_id, tab.page, tab.title, tab.url, tab.tab_type)
        for tab in tabs
        if tab.page and tab.tab_id >= 0 and (tab.title or tab.url)
    )


def _in_front(title: str, tabs: Sequence[TabInfo], pages: Sequence[Page]) -> Page | None:
    """Every window has a tab in front. This is the one the browser calls active."""

    active = {tab.tab_id for tab in tabs if tab.is_active}
    fits = [page for page in pages if page.tab in active and page.title == title]
    return fits[0] if len(fits) == 1 else None
