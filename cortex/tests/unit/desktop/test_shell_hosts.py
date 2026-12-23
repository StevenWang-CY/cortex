"""The two programs that own the windows: one beside the daemon, one around it."""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from websockets.sync.server import ServerConnection, serve

from cortex.apps.desktop_shell import controller, main
from cortex.apps.desktop_shell.dashboard import DashboardWindow
from cortex.tests.support.desktop import until

# -- talking to the daemon --------------------------------------------------


class Daemon:
    """The other end of the socket. It writes down what it hears."""

    def __init__(self) -> None:
        self.heard: list[dict[str, Any]] = []
        self._line: ServerConnection | None = None
        self._server = serve(self._listen, "127.0.0.1", 0)
        self.port: int = self._server.socket.getsockname()[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def _listen(self, line: ServerConnection) -> None:
        self._line = line
        for frame in line:
            self.heard.append(json.loads(frame))

    def say(self, frame: str) -> None:
        assert self._line is not None
        self._line.send(frame)

    def leave(self) -> None:
        if self._line is not None:
            self._line.close()
        self._server.shutdown()


@pytest.fixture
def daemon() -> Iterator[Daemon]:
    there = Daemon()
    yield there
    there.leave()


@pytest.fixture
def bridge(daemon: Daemon) -> Iterator[main.WebSocketBridge]:
    here = main.WebSocketBridge(port=daemon.port)
    here.start()
    until(lambda: len(daemon.heard) >= 2)
    yield here
    here._running = False
    daemon.leave()
    assert here._thread is not None
    here._thread.join(timeout=10)


def test_it_proves_who_it_is_before_it_says_anything_else(
    daemon: Daemon, bridge: main.WebSocketBridge
) -> None:
    assert [frame["type"] for frame in daemon.heard] == ["AUTH", "IDENTIFY"]
    assert daemon.heard[0]["payload"] == {"auth_token": bridge._auth_token}


def test_the_order_to_stop_carries_the_token(
    daemon: Daemon, bridge: main.WebSocketBridge
) -> None:
    """Without it the daemon refuses, and the camera goes on behind a window that says it stopped."""

    bridge.send_shutdown()
    until(lambda: len(daemon.heard) == 3)
    assert daemon.heard[2]["type"] == "SHUTDOWN"
    assert daemon.heard[2]["payload"] == {"auth_token": bridge._auth_token} and bridge._auth_token


@pytest.mark.parametrize(
    ("kind", "signal", "payload"),
    [
        ("STATE_UPDATE", "state_updated", {"state": "FLOW", "confidence": 0.9}),
        ("INTERVENTION_TRIGGER", "intervention_triggered", {"intervention_id": "one"}),
        (
            "INTERVENTION_TRANSACTION_STATE", "intervention_transaction_state",
            {"intervention_id": "one", "state": "applied", "receipt_results": []},
        ),
        (
            "CALIBRATION_UPDATE_FAILED", "calibration_update_failed",
            {"profile_id": "one", "previous_calibration_unchanged": True},
        ),
    ],
)
def test_what_the_daemon_says_reaches_the_windows_and_noise_does_not(
    kind: str, signal: str, payload: dict[str, Any], daemon: Daemon, bridge: main.WebSocketBridge
) -> None:
    heard: list[dict[str, Any]] = []
    getattr(bridge, signal).connect(lambda said: heard.append(said))
    daemon.say("not json {{{{")
    daemon.say(json.dumps({"type": "UNKNOWN", "payload": {}}))
    daemon.say(json.dumps({"type": kind, "payload": payload, "sequence": 1}))
    until(lambda: bool(heard))
    assert heard == [payload]


def test_without_a_connection_nothing_is_sent_and_a_calibration_hears_so() -> None:
    bridge = main.WebSocketBridge()
    bridge.send_shutdown()
    bridge.send_quiet_mode_toggle("pause")
    assert bridge.send_calibration_reload("profile-1", "a" * 64) is False


# -- calibration ------------------------------------------------------------


class Runner:
    def __init__(self, committed: str) -> None:
        self._committed = committed
        self.outcome: list[tuple[str, str]] = []

    def is_committed_profile_active(self, profile: str) -> bool:
        return profile == self._committed

    def mark_applied(self, profile: str) -> None:
        self.outcome.append(("applied", profile))

    def mark_failed(self, reason: str) -> None:
        self.outcome.append(("failed", reason))


@pytest.mark.parametrize(
    ("committed", "outcome", "warned"),
    [
        ("profile-1", [("applied", "profile-1")], []),
        ("another", [("failed", "no answer")], ["no answer"]),
    ],
)
def test_a_lost_answer_is_settled_by_what_is_really_in_use(
    committed: str, outcome: list[tuple[str, str]], warned: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told: list[str] = []
    monkeypatch.setattr(main.QMessageBox, "warning", lambda _over, _title, text: told.append(text))
    app, runner = main.CortexApp(), Runner(committed)
    app._calibration_runner = runner
    app._pending_calibration_profile_id = "profile-1"
    app._on_calibration_update_failed({"profile_id": "profile-1", "message": "no answer"})
    assert runner.outcome == outcome and told == warned
    assert app._calibration_runner is None


def test_a_calibration_without_a_camera_is_a_failure_somebody_sees() -> None:
    app, dashboard = main.CortexApp(), DashboardWindow()
    app._bridge, app._dashboard = main.WebSocketBridge(), dashboard
    progress: list[str] = []
    app._bridge.calibration_progress.connect(lambda said: progress.append(said["status"]))
    app._on_calibration_simulation_fallback()
    assert progress == ["failed"]
    assert dashboard._toast is not None and not dashboard._toast.isHidden()
    assert dashboard._toast.mode == "error"


# -- the first run, and every start -----------------------------------------


@pytest.mark.parametrize(
    ("module", "host"), [(main, main.CortexApp), (controller, controller.CortexAppController)]
)
def test_the_first_run_ends_at_the_dashboard_and_does_not_come_back(
    module: ModuleType, host: type, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "AppKit", None)  # nothing comes to the front of this Mac
    marker = tmp_path / "Cortex" / "onboarding_complete"
    monkeypatch.setattr(module, "onboarding_marker_path", lambda: marker)
    app, seen = host(), []
    app._dashboard = SimpleNamespace(
        show=lambda: seen.append("dashboard"), raise_=lambda: None, activateWindow=lambda: None
    )
    app._onboarding = SimpleNamespace(hide=lambda: seen.append("first run hides"))
    app._complete_onboarding()
    assert seen == ["first run hides", "dashboard"] and marker.is_file()


def test_the_log_is_set_up_before_there_is_anything_to_log(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    class App:
        def __init__(self) -> None:
            order.append("app")

        def run(self) -> int:
            order.append("run")
            return 0

    monkeypatch.setattr(main, "configure_logging", lambda **_: order.append("log"))
    monkeypatch.setattr(main, "CortexApp", App)
    monkeypatch.setattr(sys, "argv", ["cortex"])
    with pytest.raises(SystemExit) as ended:
        main.main()
    assert order == ["log", "app", "run"] and ended.value.code == 0
