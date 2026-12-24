"""What Cortex opens outside its own windows: a page, a folder, a place in System Settings."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.bootstrap import log_folder

NEWEST: Final = "https://github.com/StevenWang-CY/cortex/releases/latest"
"""Where the newest Cortex is to be had."""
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


def show_in_the_finder(what: Path) -> None:
    """In the folder it is in, and marked there."""

    kit = mac_native.appkit() if mac_native.qt_draws_through_appkit() else None
    if kit is not None:
        kit.NSWorkspace.sharedWorkspace().selectFile_inFileViewerRootedAtPath_(str(what), "")
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(what.parent)))


def show_log() -> None:
    """The folder with what Cortex writes about itself."""

    QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_folder())))


__all__ = [
    "NEWEST", "show_camera_access", "show_in_the_finder", "show_log", "show_page", "show_the_clock",
]
