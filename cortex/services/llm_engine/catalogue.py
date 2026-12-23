"""Every field there is about somebody's work, and under which choice of theirs it may go.

A field that is collected has a line here, or a test fails. So nothing new can go to Claude
before somebody has thought about it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from cortex.libs.schemas.privacy import ContextClassification, ContextOrigin


@dataclass(frozen=True, slots=True)
class ContextFieldPolicy:
    """What kind of thing a field holds, where it comes from, and which choice covers it."""

    classification: ContextClassification
    origin: ContextOrigin
    selection_key: str | None = None
    """A name in :class:`~cortex.libs.schemas.privacy.ContextSourceSelection`. ``None``: it never
    goes."""


_AGGREGATE: Final = "operational_aggregate"
_NAME: Final = "workspace_metadata"
_CONTENT: Final = "workspace_content"
_Line = ContextFieldPolicy

_EDITOR: Final = {
    "file_path": _Line(_NAME, "editor", "editor_metadata"),
    "visible_range": _Line(_NAME, "editor"),
    "symbol_at_cursor": _Line(_NAME, "editor", "editor_metadata"),
    "diagnostics[].severity": _Line(_NAME, "editor", "editor_metadata"),
    "diagnostics[].message": _Line(_CONTENT, "editor", "editor_content"),
    "diagnostics[].line": _Line(_NAME, "editor", "editor_metadata"),
    "diagnostics[].column": _Line(_NAME, "editor"),
    "diagnostics[].source": _Line(_NAME, "editor"),
    "diagnostics[].code": _Line(_NAME, "editor"),
    "visible_code": _Line(_CONTENT, "editor", "editor_content"),
}
_BROWSER: Final = {
    "active_tab_title": _Line(_NAME, "browser", "browser_metadata"),
    "active_tab_url": _Line(_NAME, "browser"),
    "all_tabs[].tab_id": _Line(_NAME, "browser"),
    "all_tabs[].page": _Line(_NAME, "browser"),
    "all_tabs[].title": _Line(_NAME, "browser", "browser_metadata"),
    "all_tabs[].url": _Line(_NAME, "browser", "browser_metadata"),
    "all_tabs[].tab_type": _Line(_NAME, "browser", "browser_metadata"),
    "all_tabs[].is_active": _Line(_NAME, "browser", "browser_metadata"),
    "all_tabs[].topic_hint": _Line(_NAME, "browser", "browser_metadata"),
    "all_tabs[].last_activated_ago_seconds": _Line(_NAME, "browser"),
    "tab_type_classification": _Line(_AGGREGATE, "browser"),
}

CONTEXT_FIELD_CATALOG: Final[Mapping[str, ContextFieldPolicy]] = MappingProxyType(
    {
        "noticed": _Line(_CONTENT, "daemon", "noticed"),
        "active_app": _Line(_AGGREGATE, "daemon", "workspace_aggregates"),
        "goal": _Line("user_goal", "user", "user_goal"),
        **{f"editor_context.{name}": line for name, line in _EDITOR.items()},
        **{f"browser_context.{name}": line for name, line in _BROWSER.items()},
        "extra_context": _Line(_CONTENT, "user", "extra_context"),
    }
)
"""By the path of the field."""

__all__ = ["CONTEXT_FIELD_CATALOG", "ContextFieldPolicy"]
