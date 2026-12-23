"""RAISE_DASHBOARD reaches the desktop shell in both of its modes.

The daemon broadcast it to the desktop (a tap on a macOS banner, the
browser's "Open Cortex" through ``POST /dashboard/raise``) and neither
desktop routing table had an entry, so the request was dropped.
"""

from __future__ import annotations

import json

import pytest
from PySide6.QtWidgets import QApplication

from cortex.libs.schemas.ws_message_types import MessageType


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_websocket_mode_bridge_emits_a_raise_request(app: QApplication) -> None:
    from cortex.apps.desktop_shell.main import WebSocketBridge

    bridge = WebSocketBridge()
    raised: list[bool] = []
    bridge.raise_dashboard_requested.connect(lambda: raised.append(True))

    frame = json.dumps(
        {
            "type": MessageType.RAISE_DASHBOARD.value,
            "payload": {"target": None},
            "sequence": 7,
            "target_client_types": ["desktop"],
        }
    )
    assert bridge._message_router.dispatch_json(frame) is True
    app.processEvents()
    assert raised == [True]

    # A frame addressed to another client type is not the desktop's to act on.
    other = json.dumps(
        {
            "type": MessageType.RAISE_DASHBOARD.value,
            "payload": {"target": None},
            "sequence": 8,
            "target_client_types": ["chrome"],
        }
    )
    bridge._message_router.dispatch_json(other)
    app.processEvents()
    assert raised == [True]


def test_in_process_bridge_emits_a_raise_request(app: QApplication) -> None:
    from cortex.apps.desktop_shell.controller import DaemonBridge

    bridge = DaemonBridge()
    raised: list[bool] = []
    bridge.raise_dashboard_requested.connect(lambda: raised.append(True))
    bridge.on_raise_dashboard({"target": None})
    app.processEvents()
    assert raised == [True]
