"""Architectural seams that keep WP10 decomposition from regressing."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DASHBOARD = ROOT / "cortex/apps/desktop_shell/dashboard.py"


def test_views_depend_on_presentation_models() -> None:
    dashboard_tree = ast.parse(DASHBOARD.read_text(encoding="utf-8"))
    assert any(
        isinstance(node, ast.ImportFrom)
        and node.module == "cortex.apps.desktop_shell.view_models"
        for node in ast.walk(dashboard_tree)
    )
    assert "DesktopMessageRouter" in (
        ROOT / "cortex/apps/desktop_shell/main.py"
    ).read_text(encoding="utf-8")
    assert "DesktopMessageRouter" in (
        ROOT / "cortex/apps/desktop_shell/controller.py"
    ).read_text(encoding="utf-8")
