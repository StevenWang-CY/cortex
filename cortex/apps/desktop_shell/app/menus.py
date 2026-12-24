"""What stands at the top of the screen while Cortex is in front.

Qt gives every app a menu with its name, for hiding and quitting. Here are the entries that
it leaves out and a Mac app has. None of them takes a key from a window: macOS asks the menu
first, and it does the same as the window would.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QMenuBar

from cortex.apps.desktop_shell import mac_native


def menus(show_settings: Callable[[], None]) -> QMenuBar:
    """Whoever asks for it keeps it: without a window it belongs to nobody."""

    bar = QMenuBar()
    # By their role Qt puts both into the menu with the name of the app, wherever they stand here.
    window = bar.addMenu("Window")
    about = window.addAction("About Cortex")
    about.setMenuRole(QAction.MenuRole.AboutRole)
    about.triggered.connect(lambda _=False: _about())
    settings = window.addAction("Settings…")
    settings.setMenuRole(QAction.MenuRole.PreferencesRole)
    settings.triggered.connect(lambda _=False: show_settings())
    for text, key, does in (
        ("Close", "Ctrl+W", lambda: _in_front(close=True)), ("Minimize", "Ctrl+M", lambda: _in_front(close=False)),
    ):
        entry = window.addAction(text)
        entry.setShortcut(QKeySequence(key))
        entry.triggered.connect(lambda _=False, does=does: does())
    return bar


def _about() -> None:
    """macOS has a window of its own for that, with the name, the mark and the version."""

    kit = mac_native.appkit()
    if kit is not None:
        kit.NSApplication.sharedApplication().orderFrontStandardAboutPanel_(None)


def _in_front(*, close: bool) -> None:
    window = QApplication.activeWindow()
    if window is not None:
        window.close() if close else window.showMinimized()


__all__ = ["menus"]
