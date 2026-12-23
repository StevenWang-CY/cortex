"""The tray, the dashboard and the windows for settings, setup and connections."""

from __future__ import annotations

import socket
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell import connections, onboarding
from cortex.apps.desktop_shell.dashboard import DashboardWindow, HRTracePlot
from cortex.apps.desktop_shell.settings import SettingsDialog
from cortex.apps.desktop_shell.tray import CortexTrayIcon
from cortex.libs.utils import macos_notifications
from cortex.scripts import install_native_host


@pytest.fixture(autouse=True)
def nothing_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """No preference from an earlier test, and no secret from this Mac."""

    kept = QSettings("Cortex", "Desktop")
    assert kept.format() is QSettings.Format.IniFormat, "these would be somebody's own preferences"
    kept.clear()
    monkeypatch.setattr("cortex.libs.utils.secrets.get_password_safe", lambda *_a, **_k: None)


# -- the tray ---------------------------------------------------------------


def test_a_tray_that_is_starting_claims_no_connection(qt: QApplication) -> None:
    tray = CortexTrayIcon(qt)
    tray.set_connected(True)
    tray.set_starting()
    assert "Status: Starting…" in [action.text() for action in tray.contextMenu().actions()]
    assert tray.toolTip() == "Cortex — Starting…"


# -- the dashboard ----------------------------------------------------------


def estimate(state: str) -> dict[str, Any]:
    return {
        "state": state, "status": "estimated", "confidence": 0.8, "scores": {},
        "signal_quality": {}, "dwell_seconds": 0, "reasons": [],
    }


def test_the_timeline_has_a_line_for_each_change_and_none_for_the_same_again() -> None:
    dashboard = DashboardWindow()
    for state in ("FLOW", "FLOW", "HYPER", "HYPER", "FLOW"):
        dashboard.update_state(estimate(state))
    lines = dashboard._advanced._timeline_text.text().splitlines()
    assert [line.split()[1] for line in lines] == ["FLOW", "HYPER", "FLOW"]


def test_undo_is_offered_only_for_what_a_receipt_proves() -> None:
    dashboard = DashboardWindow()
    button = dashboard._consumer._restore_pill
    undone: list[str] = []
    dashboard.undo_action_requested.connect(lambda which: undone.append(which))

    dashboard.apply_intervention_applied({
        "intervention_id": "claimed", "action_type": "close_tab",
        "mutations_applied_count": 1, "is_reversible": True,
    })
    assert button.isHidden(), "somebody says so, and nobody has checked it"

    def tell(state: str, *receipts: dict[str, Any]) -> None:
        dashboard.apply_intervention_transaction_state(
            {"intervention_id": "proven", "state": state, "receipt_results": list(receipts)}
        )

    receipt = {"action_id": "open-1", "status": "succeeded", "reversible": True}
    tell("applied", receipt)
    assert not button.isHidden()
    tell("restored")
    assert button.isHidden(), "it is undone already"
    tell("applied", receipt)
    button.click()
    assert undone == ["proven"] and button.isHidden()


def test_the_trace_shows_the_last_two_minutes() -> None:
    plot = HRTracePlot()
    for beat in range(200):
        plot.add_value(70 + beat / 10)
    assert plot.value_range() == pytest.approx((73.0, 94.9)), "the first eighty are gone"


# -- settings ---------------------------------------------------------------


def test_settings_begin_with_their_defaults() -> None:
    chosen = SettingsDialog().get_settings()
    expected = {
        "webcam_enabled": True, "interventions_enabled": True, "sensitivity": 3,
        "cooldown_seconds": 60, "quiet_mode": False, "llm_mode": "bedrock",
    }
    assert {name: chosen[name] for name in expected} == expected


@pytest.mark.parametrize(("sensitivity", "threshold"), [(1, 0.95), (3, 0.85), (5, 0.75)])
def test_more_sensitive_means_a_lower_threshold(sensitivity: int, threshold: float) -> None:
    dialog = SettingsDialog()
    dialog._sensitivity_slider.setValue(sensitivity)
    assert dialog.get_settings()["entry_threshold"] == pytest.approx(threshold)


def test_each_provider_sends_its_own_mode() -> None:
    dialog = SettingsDialog()
    modes = []
    for index in range(dialog._llm_backend.count()):
        dialog._llm_backend.setCurrentIndex(index)
        modes.append(dialog.get_settings()["llm_mode"])
    assert modes == ["bedrock", "vertex", "direct", "rule_based"]


# -- setup ------------------------------------------------------------------


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> onboarding.OnboardingWindow:
    monkeypatch.setattr(onboarding, "onboarding_state_path", lambda: tmp_path / "state.json")
    monkeypatch.setattr(onboarding, "check_camera_permission", lambda: False)
    monkeypatch.setattr(onboarding, "check_accessibility_permission", lambda: False)
    monkeypatch.setattr(onboarding, "_detect_continuity_camera", lambda: False)
    window = onboarding.OnboardingWindow()
    window._permission_timer.stop()
    return window


def test_notifications_are_set_up_only_when_macos_allows_them(
    setup: onboarding.OnboardingWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    allowed = [False, True]
    monkeypatch.setattr(
        macos_notifications, "send_intervention_notification", lambda **_: allowed.pop(0)
    )

    def done() -> bool:
        steps = onboarding.OnboardingState.load(tmp_path / "state.json").completed_steps
        return "macos_notifications" in steps

    button, status = setup._notif_btn_ref, setup._notif_status_ref
    button.click()
    assert not done() and status.text() == "Notifications unavailable"
    assert button.isVisibleTo(setup) and button.isEnabled() and button.text() == "Try again"

    button.click()
    assert done() and status.text() == "Notifications enabled"
    assert not button.isVisibleTo(setup), "what is done is not a button"

    # macOS asks the person after it has answered the app. This is their answer.
    monkeypatch.setitem(macos_notifications._auth_state, "granted", False)
    setup._recheck_notification_auth()
    assert not done() and button.isVisibleTo(setup)


# -- connections ------------------------------------------------------------


Verified = SimpleNamespace


@pytest.fixture
def panel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[connections.ConnectionsPanel]:
    """No browser is looked for, opened or changed."""

    monkeypatch.setattr(connections, "_probe_bridge", lambda _app: (False, False, ""))
    monkeypatch.setattr(connections, "canonical_app_path", lambda: tmp_path / "Cortex.app")
    monkeypatch.setattr(connections.ConnectionsPanel, "_daemon_reachable", lambda *_a, **_k: False)
    monkeypatch.setattr(install_native_host, "install", lambda **_: True)
    monkeypatch.setattr(
        connections.subprocess, "run", lambda *_a, **_k: pytest.fail("nothing may be opened")
    )
    yield connections.ConnectionsPanel()


@pytest.mark.parametrize(
    ("name", "browser"), [("Chrome", "Google Chrome"), ("Edge", "Microsoft Edge")]
)
def test_only_the_chosen_browser_is_changed_and_no_answer_is_no_connection(
    panel: connections.ConnectionsPanel, name: str, browser: str,
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed: list[dict[str, Any]] = []
    monkeypatch.setattr(
        install_native_host, "install", lambda **asked: installed.append(asked) or True
    )
    monkeypatch.setattr(
        install_native_host, "verify_browser_installation",
        lambda which: Verified(ok=False, error=f"{which} does not answer"),
    )
    panel._connect_browser(name, "chrome://extensions")
    assert installed == [
        {"project_root": str(tmp_path / "Cortex.app"), "target_browsers": (browser,)}
    ]
    status = panel.status_for(name)
    assert status["rows"]["bridge"] is False and status["tone"] == "danger"
    assert f"{browser} does not answer" in status["note"]


def test_after_connecting_the_person_is_told_what_only_they_can_do(
    panel: connections.ConnectionsPanel, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    extension = tmp_path / "Cortex.app/Contents/Resources/browser_extension_chrome"
    extension.mkdir(parents=True)
    opened: list[list[str]] = []
    monkeypatch.setattr(
        install_native_host, "verify_browser_installation",
        lambda _which: Verified(ok=True, error=None),
    )
    monkeypatch.setattr(
        connections.subprocess, "run",
        lambda command, **_: opened.append(command) or Verified(returncode=0, stdout="", stderr=""),
    )
    panel._connect_browser("Chrome", "chrome://extensions")
    assert opened == [["/usr/bin/open", "-a", "Google Chrome", "chrome://extensions"]]
    assert QApplication.clipboard().text() == str(extension)
    status = panel.status_for("Chrome")
    steps = " ".join(status["steps"])
    assert status["rows"]["bridge"] is True and status["rows"]["extension"] is None
    assert "Cmd+Shift+G" in steps and "Cmd+Q" in steps


def test_what_is_missing_is_named_one_by_one(
    panel: connections.ConnectionsPanel, monkeypatch: pytest.MonkeyPatch
) -> None:
    verified: list[str] = []
    panel.connection_verified.connect(lambda name: verified.append(name))
    monkeypatch.setattr(
        install_native_host, "verify_browser_installation",
        lambda _which: Verified(ok=False, extension_ids=(), error="the host does not answer"),
    )
    panel._verify_browser_connection("Chrome")
    status = panel.status_for("Chrome")
    assert status["rows"] == {"bridge": False, "extension": False, "daemon": False}
    steps = " ".join(status["steps"])
    assert "Connect Chrome" in steps and "Start a session" in steps
    assert "the host does not answer" in steps and verified == []


def test_the_daemon_is_there_when_somebody_listens() -> None:
    panel = connections.ConnectionsPanel.__new__(connections.ConnectionsPanel)
    with socket.create_server(("127.0.0.1", 0)) as listening:
        port = listening.getsockname()[1]
        assert panel._daemon_reachable(port=port)
    assert not panel._daemon_reachable(port=port)
