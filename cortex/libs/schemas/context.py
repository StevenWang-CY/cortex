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
            "First 16 hex digits of the SHA-256 of the page's address without its #part. The "
            "browser's number for a tab may belong to another page later; this tells."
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
    last_activated_ago_seconds: int | None = Field(
        None,
        description="Seconds since this tab was last the active tab (None if unknown).",
    )


class BrowserContext(BaseModel):
    """The open tabs. A tab is known by its title and its site, never by what it says."""

    active_tab_title: str = Field(..., description="Title of the tab in front")
    active_tab_url: str = Field(..., description="Site of the tab in front")
    all_tabs: list[TabInfo] = Field(default_factory=list, description="Every open tab")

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
