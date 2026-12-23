"""Checks what a model has written before anybody sees it.

A plan is a proposal and may advise anything. What is dropped here would mislead
the person, or point at a tab nobody can be sure of. What of the rest can be agreed
to is decided in ``manifest.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from cortex.libs.schemas.intervention import (
    AdapterCommand,
    InterventionPlan,
    SuggestedAction,
    ValidationResult,
)

logger = logging.getLogger(__name__)

_DESTRUCTIVE_WORDS = ("discard", "delete project", "delete file")


@dataclass(frozen=True, slots=True)
class OpenTab:
    """What names a tab. Its place in the row changes with every other tab."""

    id: int
    """The browser's number for it. Later it may belong to another page."""
    page: str
    """A digest of its address, made by the browser, which tells nobody the address."""
    title: str
    """What the page calls itself, which may be anything."""
    url: str
    """Its address as far as the browser tells it. No more than the site is kept."""

    @property
    def site(self) -> str:
        """``https://docs.example.org``, or nothing if its address names no site."""

        try:
            parts = urlsplit(self.url)
        except ValueError:
            return ""
        return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}" if parts.netloc else ""


def prepare_plan(
    plan: InterventionPlan,
    *,
    tab_count: int | None = None,
    tabs: Sequence[OpenTab] | None = None,
) -> tuple[ValidationResult, list[AdapterCommand]]:
    """Clean a plan up in place, and say whether it can be shown.

    ``tabs`` are those the model was told about, in the same order. Without them no
    tab can be named, and ``tab_count`` only tells which places exist. The list is
    always empty: a planner cannot order anything.
    """

    dropped = sanitize_plan_actions(plan, tab_count=tab_count if tabs is None else len(tabs))
    name_tabs(plan, tabs or ())
    result = validate_plan(plan)
    result.warnings.extend(dropped)
    return result, []


def name_tabs(plan: InterventionPlan, tabs: Sequence[OpenTab]) -> None:
    """Say which tab is meant instead of where it was.

    Only the browser can name a tab. A name that a model has written is thrown
    away.
    """

    for action in plan.suggested_actions:
        if action.action_type != "highlight_tab":
            continue
        kept = {
            key: value
            for key, value in action.metadata.items()
            if key not in ("tab_id", "page", "tab_title", "site")
        }
        place = action.tab_index
        if place is not None and place < len(tabs):
            tab = tabs[place]
            kept |= {"tab_id": tab.id, "page": tab.page, "tab_title": tab.title, "site": tab.site}
        action.metadata = kept
        action.tab_index = None


def sanitize_plan_actions(plan: InterventionPlan, *, tab_count: int | None = None) -> list[str]:
    """Drop actions that point nowhere or promise to destroy something.

    Returns what was dropped. With ``tab_count`` unknown no place in the row of tabs
    can be checked, so every action that names one goes.
    """

    warnings = []
    kept = []
    for action in plan.suggested_actions:
        problem = _problem(action, tab_count)
        if problem is None:
            kept.append(action)
        else:
            warnings.append(f"dropped action {action.action_id}: {problem}")
            logger.warning("%s", warnings[-1])
    plan.suggested_actions = kept
    return warnings


def _problem(action: SuggestedAction, tab_count: int | None) -> str | None:
    place = action.tab_index
    if place is not None and tab_count is None:
        return f"tab_index={place} cannot be validated because tab_count is unknown"
    if place is not None and tab_count is not None and not 0 <= place < tab_count:
        return f"tab_index {place} out of range"
    if any(word in action.label.lower() for word in _DESTRUCTIVE_WORDS):
        return "destructive label content"
    return None


def validate_plan(plan: InterventionPlan) -> ValidationResult:
    """Say what is wrong with a plan. Only errors keep it from being shown."""

    errors: list[str] = []
    warnings: list[str] = []

    words = len(plan.headline.split())
    if words > 15:
        errors.append(f"headline has {words} words (max 15)")
    steps = len(plan.micro_steps)
    if steps < 1:
        errors.append("must have at least 1 micro_step")
    elif steps > 3:
        errors.append(f"has {steps} micro_steps (max 3)")
    if not plan.situation_summary.strip():
        errors.append("situation_summary is empty")
    if not plan.primary_focus.strip():
        errors.append("primary_focus is empty")
    if plan.level not in {"overlay_only", "simplified_workspace", "guided_mode"}:
        errors.append(f"invalid level '{plan.level}'")

    if plan.is_destructive:
        warnings.append("plan contains destructive actions (presentation-only)")
    warnings.extend(
        f"action {action.action_id} has empty label"
        for action in plan.suggested_actions
        if not action.label
    )
    if len(plan.suggested_actions) > 10:
        warnings.append(f"excessive suggested_actions ({len(plan.suggested_actions)})")
    return ValidationResult(is_valid=not errors, errors=errors, warnings=warnings)


__all__ = [
    "AdapterCommand",
    "OpenTab",
    "ValidationResult",
    "name_tabs",
    "prepare_plan",
    "sanitize_plan_actions",
    "validate_plan",
]
