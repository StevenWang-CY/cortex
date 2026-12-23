"""Phase 4c desktop_shell unit tests (P0 §3.13 / §3.15 / §3.20 / §3.25
+ token regeneration smoke).

These tests intentionally avoid spinning up a real Qt event loop or
constructing any QWidget — they exercise the pure-Python helpers that
each desktop feature relies on. The wider Qt-based test
(``cortex/tests/unit/test_desktop_shell.py``) has a pre-existing
PySide6 import issue that is out of scope here.
"""

from __future__ import annotations

import json

# ---------------------------------------------------------------------------
# P0 §3.15 — Cost-pill rendering math (helper extracted from dashboard)
# ---------------------------------------------------------------------------


def _cost_text(cost: float, budget: float, last_value: float = -1.0) -> str:
    """Mirror of the dashboard's text-composition logic."""
    text = "$—" if cost < 0.005 and last_value < 0 else f"${cost:.2f}"
    if budget > 0:
        text = f"{text} / ${budget:.2f}"
    return text


def test_cost_pill_text_initial_empty_state() -> None:
    assert _cost_text(0.0, 0.0, last_value=-1.0) == "$—"


def test_cost_pill_text_under_budget() -> None:
    assert _cost_text(0.42, 1.50) == "$0.42 / $1.50"


def test_cost_pill_text_no_budget() -> None:
    assert _cost_text(2.10, 0.0) == "$2.10"


# ---------------------------------------------------------------------------
# P0 §3.20 — Weekly schedule serialisation round-trip
# ---------------------------------------------------------------------------


def test_weekly_schedule_serialises_as_json() -> None:
    schedule = {
        "monday":    ["on", "on", "on", "off"],
        "tuesday":   ["on", "on", "on", "off"],
        "wednesday": ["on", "on", "on", "off"],
        "thursday":  ["on", "on", "on", "off"],
        "friday":    ["on", "on", "quiet", "off"],
        "saturday":  ["off", "off", "off", "off"],
        "sunday":    ["off", "off", "off", "off"],
    }
    encoded = json.dumps(schedule, separators=(",", ":"))
    decoded = json.loads(encoded)
    assert decoded == schedule
    # Validate slot vocabulary is preserved (the daemon's consumer
    # will reject anything other than these three).
    for slots in decoded.values():
        for slot in slots:
            assert slot in {"on", "quiet", "off"}


# ---------------------------------------------------------------------------
# P0 §3.25 — Color-blind palette runtime swap
# ---------------------------------------------------------------------------


def test_palette_runtime_default() -> None:
    from cortex.apps.desktop_shell.palette_runtime import (
        active_state_color,
        set_active_palette,
    )
    set_active_palette("default")
    # FLOW is the brand terracotta in the default palette.
    assert active_state_color("FLOW") == "#D97757"


def test_palette_runtime_deuteranopia_swap() -> None:
    from cortex.apps.desktop_shell.palette_runtime import (
        active_state_color,
        set_active_palette,
    )
    set_active_palette("deuteranopia")
    # Under deuteranopia FLOW is the blue anchor (#0072B2) — distinct
    # from the danger / orange hue.
    assert active_state_color("FLOW") == "#0072B2"
    assert active_state_color("HYPER") == "#E69F00"
    # Reset so subsequent tests aren't polluted.
    set_active_palette("default")


def test_palette_runtime_unknown_falls_back() -> None:
    from cortex.apps.desktop_shell.palette_runtime import (
        active_palette,
        active_state_color,
        set_active_palette,
    )
    set_active_palette("nonsense")
    assert active_palette() == "default"
    assert active_state_color("FLOW") == "#D97757"


# ---------------------------------------------------------------------------
# Token sync smoke — BRAND_ACCENT_PRESSED + HUD bg tokens land in the
# generated tokens.py.
# ---------------------------------------------------------------------------


def test_tokens_module_exports_brand_accent_pressed() -> None:
    from cortex.apps.desktop_shell import tokens

    assert hasattr(tokens, "BRAND_ACCENT_PRESSED")
    assert tokens.BRAND_ACCENT_PRESSED == "#B45638"


def test_tokens_module_exports_hud_bg_pair() -> None:
    from cortex.apps.desktop_shell import tokens

    assert hasattr(tokens, "HUD_BG_PRIMARY")
    assert hasattr(tokens, "HUD_BG_SECONDARY")
    assert tokens.HUD_BG_PRIMARY[3] == 255  # opaque alpha


def test_tokens_module_exports_palette_variants() -> None:
    from cortex.apps.desktop_shell import tokens

    assert "deuteranopia" in tokens.PALETTE_VARIANTS
    deut = tokens.PALETTE_VARIANTS["deuteranopia"]
    assert deut["FLOW"] != deut["HYPER"]


# ---------------------------------------------------------------------------
# P0 §3.17 — Glossary singleton (tooltip / Concepts dialog source).
# ---------------------------------------------------------------------------


def test_concepts_glossary_has_core_terms() -> None:
    from cortex.apps.desktop_shell import dashboard

    glossary = dashboard._CONCEPTS_GLOSSARY
    for required in ("state", "hr", "hrv", "resp", "strain", "perclos", "sqi"):
        assert required in glossary, f"glossary missing {required!r}"
        # Every entry is a non-empty string so the tooltip is not blank.
        assert isinstance(glossary[required], str)
        assert len(glossary[required]) > 10
    # Variability is shown since 0.6.0 (SDNN qualified against ECG); its
    # entry must say what the number is and must not present it as a stress
    # or health reading.
    hrv = glossary["hrv"].lower()
    assert "sdnn" in hrv or "variation between heartbeats" in hrv
    for claim in ("stress level", "diagnos", "medical"):
        assert claim not in hrv or "not" in hrv


# ---------------------------------------------------------------------------
# P0 §3.16 — action names never imply exact reversibility.
# ---------------------------------------------------------------------------


def test_desktop_does_not_infer_reversibility_from_legacy_action_names() -> None:
    from cortex.apps.desktop_shell.dashboard import _ConsumerTab

    assert _ConsumerTab._DESKTOP_REVERSIBLE_ACTIONS == frozenset()


# ---------------------------------------------------------------------------
# P0 §3.5 — overlay action-type frozensets include the new natives.
# ---------------------------------------------------------------------------


def test_overlay_has_no_direct_native_capability_bypass() -> None:
    from cortex.apps.desktop_shell.overlay import OverlayWindow

    assert OverlayWindow._NATIVE_ACTION_TYPES == frozenset()
    assert OverlayWindow._EDITOR_ACTION_TYPES == frozenset(
        {"resume_last_active_file"}
    )
