"""What the editor and the browser say they have in front of them."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Diagnostic(BaseModel):
    """Code diagnostic (error, warning, info) from editor."""

    severity: Literal["error", "warning", "info", "hint"] = Field(
        ..., description="Diagnostic severity level"
    )
    message: str = Field(..., description="Diagnostic message text")
    line: int = Field(..., ge=1, description="Line number (1-indexed)")
    column: int = Field(0, ge=0, description="Column number (0-indexed)")
    source: str | None = Field(None, description="Source of diagnostic (e.g., 'typescript')")
    code: str | None = Field(None, description="Diagnostic code (e.g., 'TS2322')")


class EditorContext(BaseModel):
    """Context from VS Code or other editor."""

    file_path: str = Field(..., description="Path to current file")
    visible_range: tuple[int, int] = Field(
        ..., description="Start and end lines of visible range"
    )
    symbol_at_cursor: str | None = Field(
        None, description="Current function/class/symbol name"
    )
    diagnostics: list[Diagnostic] = Field(
        default_factory=list, description="Errors/warnings in current file"
    )
    visible_code: str = Field("", description="Code visible in viewport")

    @property
    def error_count(self) -> int:
        """Count of error-level diagnostics."""
        return sum(1 for d in self.diagnostics if d.severity == "error")


class TabInfo(BaseModel):
    """Information about a browser tab."""

    tab_id: int = Field(-1, description="Chrome runtime tab ID for action targeting")
    page: str = Field(
        "",
        max_length=64,
        description=(
            "First 16 hex digits of the SHA-256 of the page's address. The browser's "
            "number for a tab may belong to another page later; this tells."
        ),
    )
    title: str = Field(..., description="Tab title")
    url: str = Field(..., description="Tab URL")
    tab_type: Literal[
        "documentation",
        "ai_assistant",
        "reference",
        "paper",
        "pdf",
        "stackoverflow",
        "search",
        "code_host",
        "learning_platform",
        "video_platform",
        "communication",
        "goal_relevant",
        "educational",
        "video",
        "entertainment",
        "distraction",
        "social",
        "other",
    ] = Field("other", description="Classified tab type")
    is_active: bool = Field(False, description="Whether this is the active tab")
    topic_hint: str = Field("", description="Extracted topic/query from tab title")
    last_activated_ago_seconds: int | None = Field(
        None,
        description="Seconds since this tab was last the active tab (None if unknown).",
    )


class BrowserContext(BaseModel):
    """The open tabs. A tab is known by its title and its site, never by what it says."""

    active_tab_title: str = Field(..., description="Title of the tab in front")
    active_tab_url: str = Field(..., description="Site of the tab in front")
    all_tabs: list[TabInfo] = Field(default_factory=list, description="Every open tab")
    tab_type_classification: dict[str, int] = Field(
        default_factory=dict, description="How many tabs there are of each kind"
    )

    @property
    def tab_count(self) -> int:
        return len(self.all_tabs)


class FileInFront(BaseModel):
    """The file that somebody has in front of them in an editor."""

    repository: str = Field(
        "", max_length=200, description="'github.com/owner/name'. Empty if it is in none"
    )
    path: str = Field(..., max_length=1_024, description="Inside the repository, if there is one")


class InFront(BaseModel):
    """``IN_FRONT``: what is in front of somebody from now on, in this browser or editor.

    It is said when that changes, and never by the clock. With nothing in it the window is
    not in front any more, or shows something that is nobody's business.
    """

    tab: TabInfo | None = Field(None, description="In a browser: what it says of each tab")
    file: FileInFront | None = Field(None, description="In an editor")

    @property
    def nothing(self) -> bool:
        return self.tab is None and self.file is None


class StepOver(BaseModel):
    """``STEP``: a step of the work is over in the editor that has the keyboard.

    Somebody has saved a file themselves, or something they had started has ended, well or
    not. An editor says so in that moment and never later, at most once a second, and does
    not mention which file or which command it was.
    """

    what: Literal["saved", "ended", "failed"]


class TaskContext(BaseModel):
    """What somebody has in front of them, as far as programs have told."""

    active_app: Literal["vscode", "chrome", "other"] = Field(
        ..., description="The program that has the keyboard"
    )
    goal: str = Field("", description="What they said they are working on")
    editor_context: EditorContext | None = Field(
        None, description="The file in front of the editor, if it answered"
    )
    browser_context: BrowserContext | None = Field(
        None, description="The tabs of the browser, if it answered"
    )

    @property
    def total_errors(self) -> int:
        """Errors in the file in front of the editor."""

        return self.editor_context.error_count if self.editor_context else 0

    def to_llm_context(self) -> str:
        """The same as text, for a prompt. Tabs have the numbers of their places."""

        parts = [f"In front: {_IN_FRONT[self.active_app]}"]
        if self.goal:
            parts.append(f"Goal: {self.goal}")
        if (editor := self.editor_context) is not None:
            parts.append(f"File: {editor.file_path}")
            if editor.symbol_at_cursor:
                parts.append(f"At: {editor.symbol_at_cursor}")
            errors = [found for found in editor.diagnostics if found.severity == "error"]
            parts += [f"Error in line {found.line}: {found.message}" for found in errors[:3]]
            if editor.visible_code:
                parts.append(f"Code in sight:\n{editor.visible_code}")
        if (browser := self.browser_context) is not None:
            shown = _select_tabs_for_llm(browser.all_tabs)
            for place, tab in shown:
                front = ", in front" if tab.is_active else ""
                topic = f" ({tab.topic_hint})" if tab.topic_hint else ""
                parts.append(f"Tab {place} [{tab.tab_type}{front}]: {tab.title}{topic}, {tab.url}")
            if len(browser.all_tabs) > len(shown):
                parts.append(f"And {len(browser.all_tabs) - len(shown)} more tabs")
        return "\n".join(parts)


_IN_FRONT = {"vscode": "the editor", "chrome": "the browser", "other": "another program"}


_TAB_TYPE_PRIORITY: dict[str, int] = {
    "goal_relevant": 0,
    "documentation": 0,
    "ai_assistant": 1,
    "reference": 2,
    "paper": 3,
    "pdf": 4,
    "stackoverflow": 5,
    "code_host": 6,
    "learning_platform": 7,
    "educational": 7,
    "search": 8,
    "video_platform": 9,
    "video": 9,
    "communication": 10,
    "other": 11,
    "social": 12,
    "distraction": 13,
    "entertainment": 13,
}


def llm_visible_tab_indices(tabs: list[TabInfo], *, max_tabs: int = 30) -> frozenset[int]:
    """The numbers of the tabs that ``to_llm_context`` shows.

    A plan that names another one names a tab the model could not see.
    """

    return frozenset(index for index, _tab in _select_tabs_for_llm(tabs, max_tabs=max_tabs))


def _select_tabs_for_llm(tabs: list[TabInfo], *, max_tabs: int = 30) -> list[tuple[int, TabInfo]]:
    """Each tab with its place. Of too many the most telling: those in front, then one of
    every site, and the kinds first that somebody works with."""

    placed = list(enumerate(tabs))
    if len(tabs) <= max_tabs:
        return placed

    def by_kind(item: tuple[int, TabInfo]) -> int:
        return _TAB_TYPE_PRIORITY.get(item[1].tab_type, 7)

    front: list[tuple[int, TabInfo]] = []
    first: list[tuple[int, TabInfo]] = []
    again: list[tuple[int, TabInfo]] = []
    sites: set[str] = set()
    for place, tab in sorted(placed, key=lambda item: not item[1].is_active):
        site = tab.url.partition("//")[2].partition("/")[0] or tab.url
        kind = front if tab.is_active else again if site in sites else first
        kind.append((place, tab))
        sites.add(site)
    return (front + sorted(first, key=by_kind) + sorted(again, key=by_kind))[:max_tabs]
