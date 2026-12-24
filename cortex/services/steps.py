"""The steps that lead somebody somewhere: to a page, a search, a tab or a line of a file.

A step says what a program would do, in a form that can be carried out and taken back, and what
stands on the button. Nothing is done by making one: the coordinator decides about that, and only
once somebody has agreed. What leads nowhere, an address that is none or a path out of its
repository, raises a ``ValidationError``.
"""

from __future__ import annotations

from cortex.libs.schemas.intervention import SuggestedAction

_LONGEST = 160
"""Letters on a button."""


def open_page(url: str, title: str) -> SuggestedAction:
    """In a tab of its own."""

    return SuggestedAction(action_type="open_url", target=url, label=title[:_LONGEST])


def search(words: str) -> SuggestedAction:
    return SuggestedAction(action_type="search_error", target=words, label=f"Search for {words}")


def go_to_tab(tab: int, *, page: str, title: str, site: str) -> SuggestedAction:
    """One that is open. ``page`` is a fingerprint of its address, by which the browser sees that it
    is still the same."""

    return SuggestedAction(
        action_type="highlight_tab", label=title[:_LONGEST],
        metadata={"tab_id": tab, "page": page, "tab_title": title, "site": site},
    )  # fmt: skip


def show_line(path: str, line: int) -> SuggestedAction:
    """In a window that has this file, by the path that the editor gave."""

    return SuggestedAction(
        action_type="resume_last_active_file", target=f"{path}:{line}", label=a_line(path, line)
    )


def open_file(repository: str, path: str, line: int) -> SuggestedAction:
    """In whichever window has its repository, also if nobody has it open."""

    return SuggestedAction(
        action_type="open_workspace_file", target=path, label=a_line(path, line),
        metadata={"repository": repository, "path": path, "line": line},
    )  # fmt: skip


def a_line(path: str, line: int) -> str:
    """'parser.py, line 40'."""

    name, at = path.replace("\\", "/").rsplit("/", 1)[-1], f", line {line}"
    return f"{name[: _LONGEST - len(at)]}{at}"


__all__ = ["a_line", "go_to_tab", "open_file", "open_page", "search", "show_line"]
