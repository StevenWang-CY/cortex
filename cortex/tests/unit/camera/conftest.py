"""No test here opens a camera."""

from __future__ import annotations

import pytest

from cortex.services.camera import camera


@pytest.fixture(autouse=True)
def _no_camera_is_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: object, chosen: str | None, now: object) -> None:
        raise AssertionError("a test would have opened the camera of this Mac")

    monkeypatch.setattr(camera.OfThisMac, "device", refuse)
