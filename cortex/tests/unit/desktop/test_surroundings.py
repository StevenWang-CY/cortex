"""What ``cortex/tests/conftest.py`` promises every test that opens a window."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtGui import QFont, QFontMetricsF, QGuiApplication

from cortex.apps.desktop_shell import settings


def test_a_pixel_in_a_test_is_a_pixel_in_the_app() -> None:
    """Qt's own offscreen screen has 96 dots to the inch, a Mac 72."""

    assert QGuiApplication.platformName() == "offscreen"
    assert QGuiApplication.primaryScreen().logicalDotsPerInch() == 72
    points = QFont()
    points.setPointSize(13)
    pixels = QFont()
    pixels.setPixelSize(13)
    assert QFontMetricsF(points).height() == QFontMetricsF(pixels).height()


def test_no_test_reads_or_writes_the_preferences_of_this_mac(tmp_path: Path) -> None:
    """The window for settings asks for ``QSettings("Cortex", "Desktop")``, like the app."""

    kept = settings.QSettings("Cortex", "Desktop")
    assert kept.format() is QSettings.Format.IniFormat
    assert Path(kept.fileName()).is_relative_to(os.environ["HOME"])
    kept.setValue("left_by_a_test", 1)
    assert int(QSettings("Cortex", "Desktop").value("left_by_a_test")) == 1
    kept.remove("left_by_a_test")

    own = QSettings(str(tmp_path / "own.ini"), QSettings.Format.IniFormat)
    assert own.fileName() == str(tmp_path / "own.ini"), "a file somebody names is that file"
