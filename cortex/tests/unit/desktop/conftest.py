"""Every test here runs on real Qt, by day, with motion, and leaves no window behind."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell import mac_native, mistakes
from cortex.apps.desktop_shell.theme.palette import DAY, for_qt, theme
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.ask import Ask, Erase
from cortex.tests.support import desktop
from cortex.tests.support.app import App


@pytest.fixture(autouse=True)
def qt(monkeypatch: pytest.MonkeyPatch) -> Iterator[QApplication]:
    running = desktop.application()
    before, font, colours = set(QApplication.topLevelWidgets()), running.font(), running.palette()
    running.setFont(face("body").font)
    # Whether this very Mac prefers less motion must not decide a test.
    monkeypatch.setattr(mac_native, "prefers_reduced_motion", lambda: False)
    # A test answers faster than anybody can read. Those about that set it themselves.
    monkeypatch.setattr(Ask, "JUST_NOW", 0.0)
    monkeypatch.setattr(Erase, "JUST_NOW", 0.0)
    # Qt prints what goes wrong while it paints or answers a press, and carries on.
    wrong: list[BaseException] = []
    monkeypatch.setattr(sys, "excepthook", lambda _kind, error, _trace: wrong.append(error))
    # The app writes down what goes wrong in a part of it, and carries on as well.
    monkeypatch.setattr(mistakes, "_written", set())
    gone_wrong = mistakes.how_many()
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
    assert mistakes.how_many() == gone_wrong, "a part of the app has failed: the log has more"


@pytest.fixture
def chinese_face() -> None:
    """macOS fetches PingFang where somebody reads Chinese. Elsewhere it goes by the same name for the one
    that its own windows are drawn with, which is wider and has other weights."""

    fonts = Path("/System/Library")
    if not [*fonts.glob("Fonts/PingFang.ttc"), *fonts.glob("AssetsV2/*_Font*/*/AssetData/PingFang.ttc")]:
        pytest.skip("PingFang is not on this Mac")


@pytest.fixture
def meant() -> Iterator[None]:
    """What goes wrong in this test has been planted."""

    before = mistakes.how_many()
    yield
    mistakes._counted[0] = before


Open = Callable[..., App]


@pytest.fixture
def opens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Open]:
    """Opens the whole app, with the real daemon in it."""

    apps: list[App] = []

    def open_it(*, begins: bool = True, **how: object) -> App:
        """The same Mac each time."""

        clock = apps[-1].clock if apps else None
        apps.append(App(tmp_path, monkeypatch, clock=clock, **how))  # type: ignore[arg-type]
        return apps[-1].begins() if begins else apps[-1]

    yield open_it
    for app in apps:
        if not app.is_over:
            app.goes()


@pytest.fixture
def stillness(monkeypatch: pytest.MonkeyPatch) -> None:
    """The person asked macOS for less motion."""

    monkeypatch.setattr(mac_native, "prefers_reduced_motion", lambda: True)
