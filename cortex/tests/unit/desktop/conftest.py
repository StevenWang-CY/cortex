"""Every test here runs on real Qt, by day, with motion, and leaves no window behind."""

from __future__ import annotations

import sys
from collections.abc import Iterator

import pytest
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.theme.palette import DAY, for_qt, theme
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.tests.support import desktop


@pytest.fixture(autouse=True)
def qt(monkeypatch: pytest.MonkeyPatch) -> Iterator[QApplication]:
    running = desktop.application()
    before, font, colours = set(QApplication.topLevelWidgets()), running.font(), running.palette()
    running.setFont(face("body").font)
    # Whether this very Mac prefers less motion must not decide a test.
    monkeypatch.setattr(mac_native, "prefers_reduced_motion", lambda: False)
    # A test answers faster than anybody can read. Those about that set it themselves.
    monkeypatch.setattr(Ask, "JUST_NOW", 0.0)
    # Qt prints what goes wrong while it paints or answers a press, and carries on.
    wrong: list[BaseException] = []
    monkeypatch.setattr(sys, "excepthook", lambda _kind, error, _trace: wrong.append(error))
    theme().show("day")
    # The test before may have given the program its own colours back.
    running.setPalette(for_qt(DAY))
    yield running
    desktop.close_all(but=before)
    # The next window must not open under the pointer.
    QCursor.setPos(running.primaryScreen().geometry().bottomRight())
    theme().show(None)
    running.setFont(font)
    running.setPalette(colours)
    if wrong:
        raise ExceptionGroup("while Qt was running", [err for err in wrong if isinstance(err, Exception)])


@pytest.fixture
def stillness(monkeypatch: pytest.MonkeyPatch) -> None:
    """The person asked macOS for less motion."""

    monkeypatch.setattr(mac_native, "prefers_reduced_motion", lambda: True)
