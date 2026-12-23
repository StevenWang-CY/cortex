"""What a window up to 0.6 has kept by itself. The daemon takes it over once. No Qt."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any, Final


def _yes(kept: Any) -> bool:
    return kept.lower() in ("true", "1", "yes") if isinstance(kept, str) else bool(kept)


def _table(kept: Any) -> dict[str, Any]:
    return dict(json.loads(kept) if isinstance(kept, str) else kept)


OLDER: Final[Mapping[str, Callable[[Any], Any] | None]] = {
    "input_telemetry_enabled": _yes, "interventions_enabled": _yes,
    "cooldown_seconds": int, "daily_llm_budget_usd": float, "weekly_schedule": _table,
    "llm_mode": str, "llm_planner_mode": str, "external_context_enabled": _yes,
    "llm_context_consent_revision": str,
    "debug_capture": _yes, "debug_rppg": _yes, "debug_state": _yes, "debug_llm": _yes,
    # Nothing of what these chose exists any more.
    "webcam_enabled": None, "sensitivity": None, "entry_threshold": None, "quiet_mode": None,
    "quiet_duration_minutes": None, "llm_context_sources": None,
    "enable_auto_distraction_block": None, "auto_distraction_block_preset": None,
    "auto_distraction_block_custom_domains": None, "enable_os_notifications": None,
    "palette_variant": None,
}
"""Its names, and how each is read. The preferences give back some of them as text."""


def older_choices(kept: Mapping[str, Any]) -> dict[str, Any]:
    """What was chosen there. Whatever cannot be read was not."""

    found = {}
    for name, read in OLDER.items():
        if read is not None and kept.get(name) is not None:
            try:
                found[name] = read(kept[name])
            except (TypeError, ValueError):
                continue
    return found


__all__ = ["OLDER", "older_choices"]
