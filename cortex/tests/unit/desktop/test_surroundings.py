"""What ``cortex/tests/conftest.py`` promises every test that opens a window."""

from __future__ import annotations

import os
import pwd
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QFont, QFontMetricsF, QGuiApplication

from cortex.apps.desktop_shell.app import at_login, life
from cortex.libs.utils.platform import is_own_home


def test_a_pixel_in_a_test_is_a_pixel_in_the_app() -> None:
    """Qt's own offscreen screen has 96 dots to the inch, a Mac 72."""

    assert QGuiApplication.platformName() == "offscreen"
    assert QGuiApplication.primaryScreen().logicalDotsPerInch() == 72
    points = QFont()
    points.setPointSize(13)
    pixels = QFont()
    pixels.setPixelSize(13)
    assert QFontMetricsF(points).height() == QFontMetricsF(pixels).height()


def test_a_home_that_was_made_up_has_preferences_of_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """macOS keeps preferences by account, whatever ``HOME`` says. A trial of the real program,
    in a process where nothing is replaced, would change what somebody has chosen."""

    monkeypatch.setenv("HOME", str(tmp_path))
    kept = life.preferences()
    assert kept.format() is QSettings.Format.IniFormat and Path(kept.fileName()).is_relative_to(tmp_path)
    assert not is_own_home() and at_login.now() is None, "nor does it open when somebody logs in"
    monkeypatch.setenv("HOME", pwd.getpwuid(os.getuid()).pw_dir)
    assert is_own_home()


def test_no_test_reads_or_writes_the_preferences_of_this_mac(tmp_path: Path) -> None:
    """Whoever asks for ``QSettings("Cortex", "Desktop")`` in a test gets a file."""

    kept = life.QSettings("Cortex", "Desktop")
    assert kept.format() is QSettings.Format.IniFormat
    assert Path(kept.fileName()).is_relative_to(os.environ["HOME"])
    kept.setValue("left_by_a_test", 1)
    assert int(QSettings("Cortex", "Desktop").value("left_by_a_test")) == 1
    kept.remove("left_by_a_test")

    own = QSettings(str(tmp_path / "own.ini"), QSettings.Format.IniFormat)
    assert own.fileName() == str(tmp_path / "own.ini"), "a file somebody names is that file"
