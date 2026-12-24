"""An error of ours in the middle of what Qt does ends nothing, and is told once."""

from __future__ import annotations

import logging
import subprocess
import sys

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QLayout, QWidget

from cortex.apps.desktop_shell import bootstrap, qt_calls
from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.tests.support.desktop import picture, shown

pytestmark = pytest.mark.usefixtures("meant")


class Broken(QWidget):
    """Nothing in it works."""

    def __init__(self) -> None:
        super().__init__()
        self.tried = 0

    @called_by_qt
    def paintEvent(self, event: object) -> None:  # noqa: N802
        self.tried += 1
        raise AttributeError("planted")

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        raise AttributeError("planted")

    @called_by_qt
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        raise AttributeError("planted")

    @called_by_qt
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        raise AttributeError("planted")


@pytest.fixture
def written(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    """What the app itself writes down about it."""

    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(qt_calls, "_TOLD", set())
    bootstrap._write_down_what_nobody_catches()
    caplog.set_level(logging.CRITICAL)
    return caplog


def test_it_is_written_down_once_for_each_place(written: pytest.LogCaptureFixture) -> None:
    broken = Broken()
    broken.setFixedHeight(40)
    window = shown(broken)
    for _ in range(3):
        broken.update()
        picture(window)
    assert broken.tried > 2, "it was asked again and again"
    told = [record for record in written.records if record.exc_info]
    places = {record.exc_info[2].tb_next.tb_frame.f_code.co_name for record in told}  # type: ignore[union-attr,index]
    assert len(told) == len(places) and "paintEvent" in places


def test_qt_gets_an_answer_that_does_no_harm(written: pytest.LogCaptureFixture) -> None:
    broken = Broken()
    assert (broken.sizeHint(), broken.heightForWidth(100), broken.hasHeightForWidth()) == (QSize(), 0, False)


def test_every_kind_of_answer_that_qt_wants_is_there(written: pytest.LogCaptureFixture) -> None:
    """Whoever writes one that is not finds out when the module is loaded."""

    @called_by_qt
    def expandingDirections(self: QLayout) -> Qt.Orientation:  # noqa: N802
        raise AttributeError("planted")

    assert expandingDirections(None) == Qt.Orientation(0)  # type: ignore[arg-type]
    with pytest.raises(KeyError):

        @called_by_qt
        def cursor(self: QWidget) -> Qt.CursorShape:
            raise AttributeError("planted")


EVERY_ONE = """
import faulthandler, sys
faulthandler.dump_traceback_later(290, exit=True)
import cortex.tests.conftest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from cortex.apps.desktop_shell import qt_calls
from cortex.scripts import desktop_gallery
from cortex.tests.support.desktop import application, pump
from cortex.tests.support.overrides import overrides

application()
told = set()
sys.excepthook = lambda kind, error, trace: told.add(str(error))

def broken(name, does):
    def planted(*args, **kwargs):
        raise AttributeError(name)
    planted.__annotations__ = does.__wrapped__.__annotations__
    return qt_calls.called_by_qt(planted)

scenes = {scene.name: scene.build for scene in desktop_gallery.scenes()}
# What a layout holds can only be told truly. Qt goes through it until there is no more.
names = {name for _, name, _ in overrides()} - {"itemAt", "takeAt"}
# Shiboken may still call a function that a class has had, so all of them stay.
alive = []
for name in sorted(names):
    kept = [(owner, does) for owner, one, does in overrides() if one == name]
    for owner, does in kept:
        alive.append(broken(name, does))
        setattr(owner, name, alive[-1])
    qt_calls._TOLD.clear()
    for wanted in sys.argv[1:]:
        window = scenes[wanted]()
        window.show()
        window.activateWindow()
        pump()
        window.resize(700, 520)
        window.grab()
        for key in (Qt.Key.Key_Tab, Qt.Key.Key_Tab, Qt.Key.Key_Down, Qt.Key.Key_Escape):
            QTest.keyClick(window.focusWidget() or window, key)
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=window.rect().center())
        pump()
        window.close()
        window.deleteLater()
        pump()
    for owner, does in kept:
        setattr(owner, name, does)
    print(name, name in told)
print("alive")
"""


def test_the_program_outlives_an_error_in_any_of_them() -> None:
    """In a process of its own, for what goes wrong here ends it. Each of Qt's names in turn is
    broken in every class that has it, while windows with all kinds of parts are used."""

    ran = subprocess.run(
        [sys.executable, "-c", EVERY_ONE, "suggestion, why", "today, writing another goal",
         "setup, browser and editor", "interruptions, by the keyboard", "all days, some days"],
        capture_output=True, text=True, timeout=300,
    )  # fmt: skip
    told = dict(line.split() for line in ran.stdout.splitlines()[:-1])
    assert ran.returncode == 0 and ran.stdout.endswith("alive\n"), ran.stderr[-2000:]
    for name in ("paintEvent", "resizeEvent", "sizeHint", "heightForWidth", "setGeometry", "keyPressEvent"):
        assert told[name] == "True", f"{name} was asked, and has told of its error"
