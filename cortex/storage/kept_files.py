"""The files in which something about somebody is kept, besides the database.

Erasing goes by this list, and so does the copy of everything. So whatever can be erased is in
the copy, and nothing is erased that nobody could have taken along.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from pathlib import Path
from types import MappingProxyType

_OF_SESSIONS = (
    "chronotype/model.json",
    "chronotype/scheduler_state.json",
    "chronotype/daily/*.json",
    "handovers/*.md",
)
"""What versions up to 0.6 worked out from the sessions. It goes with them, and with what was
learned."""

_IN_STORAGE: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "sessions": (
            "sessions/session_*.json",
            "sessions/session_*.jsonl",
            "sessions/session_*.md",
            *_OF_SESSIONS,
        ),
        "derived": (
            # Versions up to 0.6 measured somebody with the camera and kept that.
            "calibration/active.json",
            "calibration/profiles/*.json",
            "calibration/demo_profiles/*.json",
            "baselines/default.json",
            "baselines/baseline_*.json",
            "projects/*.yaml",
            *_OF_SESSIONS,
        ),
        # What was concluded from what a study has drawn goes with it.
        "policy": (
            "policy_log/*.jsonl",
            "research-exports/*",
            "reports/policy_diagnostics_*.md",
            "reports/causal_*.md",
            "reports/legacy_policy_diagnostics_*.md",
        ),
        "consent": ("consent_overrides.json",),
    }
)
_AMONG_SETTINGS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "derived": (
            "goals.json",
            # When somebody sent versions up to 0.6 away, and what they wrote about them.
            "dismissal_model.json",
            "quiet_mode_history.json",
            "feedback/*.json",
        ),
    }
)


def kept_files(
    kinds: Collection[str], *, storage_root: Path, settings_root: Path | None
) -> dict[str, Path]:
    """Those that are there, by the name they have in their folder."""

    found: dict[str, Path] = {}
    for folder, patterns in ((storage_root, _IN_STORAGE), (settings_root, _AMONG_SETTINGS)):
        if folder is None:
            continue
        for kind in kinds:
            for pattern in patterns.get(kind, ()):
                found.update((str(path.relative_to(folder)), path) for path in folder.glob(pattern))
    return dict(sorted(found.items()))


__all__ = ["kept_files"]
