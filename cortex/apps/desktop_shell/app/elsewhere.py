"""What Cortex opens outside its own windows: a page, a folder, a place in System Settings."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from cortex.apps.desktop_shell.bootstrap import log_folder

_CAMERA: Final = "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera"
_CLOCK: Final = "x-apple.systempreferences:com.apple.Date-Time-Settings.extension"


def show_page(address: str) -> None:
    """In whichever browser this person uses."""

    QDesktopServices.openUrl(QUrl(address))


def show_camera_access() -> None:
    """Where macOS keeps who may use the camera."""

    show_page(_CAMERA)


def show_the_clock() -> None:
    """Where macOS keeps the date and the time."""

    show_page(_CLOCK)


def show_log() -> None:
    """The folder with what Cortex writes about itself."""

    QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_folder())))


__all__ = ["show_camera_access", "show_log", "show_page", "show_the_clock"]
