"""What those hear who listen, for the tests of a view."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.apps.desktop_shell.ui import text


def everything_read_out(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """All that the system is asked to read out from now on, in its order."""

    said: list[str] = []

    class VoiceOver:
        def isActive(self) -> bool:  # noqa: N802
            return True

        def updateAccessibility(self, event: Any) -> None:  # noqa: N802
            said.append(event.message())

    monkeypatch.setattr(text, "QAccessible", VoiceOver())
    return said
