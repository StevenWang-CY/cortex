"""The program from its first moment to its last.

Cortex runs in it, and so the two begin and end together. Closing a window ends nothing. To
quit takes the time Cortex needs to put things away, and no longer than somebody would wait.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QEventLoop, QObject, QSettings, QSocketNotifier, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.app import over_http
from cortex.apps.desktop_shell.app.engine import Daemon, Engine, Standing
from cortex.apps.desktop_shell.app.pages import Shared
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.app.windows import Windows
from cortex.apps.desktop_shell.font_assets import install_application_fonts
from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.views.claude.keychain import Drawer, Keychain
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.now import this_moment
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.this_mac import Mac as Installed
from cortex.apps.desktop_shell.views.programs.this_mac import ThisMac
from cortex.apps.desktop_shell.views.settings.kept import Preferences, open_store
from cortex.libs.config.settings import CortexConfig, get_config
from cortex.libs.schemas.realtime import MacNews
from cortex.libs.utils.daemon_process import PortTaken
from cortex.libs.utils.platform import is_own_home

logger = logging.getLogger(__name__)

WITHIN: Final = 20.0
"""Seconds to put everything away. Cortex takes fifteen at most."""
_A_MOMENT: Final = 2.0
_BEFORE_SLEEP: Final = 2.5
"""Seconds that the lid is held open. Cortex takes two at most."""
_A_SECOND: Final = 1000


@dataclass(frozen=True, slots=True)
class Outside:
    """What the app finds outside of itself. A test brings its own of each."""

    config: CortexConfig
    settings: QSettings
    """Where Qt keeps what an app remembers."""
    daemon: Callable[[], Daemon] | None = None
    keys: Drawer | None = None
    installed: Installed | None = None
    now: Callable[[], int] = this_moment
    """In Unix milliseconds."""


class Life(QObject):
    """One for the program."""

    def __init__(self, outside: Outside, end: Callable[[], None]) -> None:
        """``end`` is called once everything has been put away, and ends the program."""

        super().__init__()
        self._outside, self._end = outside, end
        self._begun = self._leaving = False
        self.engine = Engine(outside.daemon)
        self._cortex = cortex = Presenter(self.engine)
        errands = Errands(self)
        self._kept = Preferences(outside.settings)
        self._errands = errands
        self.windows = Windows(Shared(
            cortex=cortex, config=outside.config,
            store=open_store(outside.settings, cortex.change),
            programs=Programs(outside.installed or ThisMac(), _put_on_the_clipboard, errands=errands),
            keys=outside.keys or Keychain(), errands=errands, kept=self._kept,
            start=self.start, quit=self.quit, now=outside.now,
        ))  # fmt: skip
        self.engine.stands.connect(self._stand)
        self._too_long = QTimer(self, singleShot=True, interval=round(1000 * WITHIN))
        self._too_long.timeout.connect(self._go)
        self._lid_is_open = QEventLoop(self)
        self._for_so_long = QTimer(self, singleShot=True, interval=round(1000 * _BEFORE_SLEEP))
        self._for_so_long.timeout.connect(self._lid_is_open.quit)

    # -- the beginning ------------------------------------------------------

    def begins(self, *, at_login: bool = False) -> None:
        """The mark comes at once, and the window for somebody who has opened it. Cortex begins
        beside that."""

        if self._begun:
            return
        self._begun = True
        self.windows.menu.show()
        if not at_login and not self.windows.show_first_day():
            self.windows.show()
        if os.environ.get("CORTEX_HEADLESS_STARTUP") == "1":
            self.windows.build_all()
        # What is on the screen by now is drawn before the work begins that takes a while.
        QTimer.singleShot(0, self, self.start)

    def comes_back(self) -> None:
        self.windows.show()

    def show_settings(self) -> None:
        self.windows.show("settings")

    def start(self) -> None:
        if not self._leaving:
            self.engine.start()

    def _stand(self, now: Standing) -> None:
        if self._leaving:
            if now.running == "stopped":
                self._go_soon()
        elif isinstance(now.trouble, PortTaken) and now.trouble.cortex:
            self._look_for_the_other()

    def _look_for_the_other(self) -> None:
        """Cortex runs already. If it has a window, that comes to the front and this one goes. If
        it has none, the words are there already."""

        self._errands.run(
            self, partial(over_http.show_the_window, self._outside.config),
            lambda there: self.quit() if there else None, lambda _: None,
        )

    # -- the Mac itself -----------------------------------------------------

    def hear(self, news: MacNews, *, waits: bool) -> None:
        """Something has happened to this Mac, or is about to. If macOS ``waits``, this comes back
        once Cortex has done what it wanted to do before."""

        done = False

        def end() -> None:
            nonlocal done
            done = True
            self._lid_is_open.quit()

        self._cortex.tell_of_this_mac(news, end)
        if waits and not done:
            self._for_so_long.start()
            self._lid_is_open.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            self._for_so_long.stop()

    # -- the end ------------------------------------------------------------

    def quit(self) -> None:
        """End Cortex, and then this program. To ask for it again changes nothing."""

        if self._leaving:
            return
        self._leaving = True
        logger.info("Cortex is to quit")
        self.windows.make_way()
        self._too_long.start()
        self.engine.stop()
        if self.engine.is_gone(0):
            self._go_soon()

    def _go_soon(self) -> None:
        """Whoever has asked for it is answered first."""

        QTimer.singleShot(0, self, self._go)

    def _go(self) -> None:
        if not self.engine.is_gone(_A_MOMENT):
            logger.error("Cortex has not ended within %.0f s, and is ended now", WITHIN)
            _flush()
            os._exit(1)
        self._too_long.stop()
        self._kept.written()
        self._end()


# -- the program -------------------------------------------------------------


class _Asks(QObject):
    """Qt's own question whether the program is to end. It comes from Qt's menu where macOS asks
    nobody else, and from whoever calls ``QApplication.quit``."""

    def __init__(self, quit: Callable[[], None], parent: QObject) -> None:
        super().__init__(parent)
        self._quit = quit

    @called_by_qt
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() is QEvent.Type.Quit:
            self._quit()
            return True
        return False


class _Signals(QObject):
    """``kill``, Control-C, and the daemon when a browser wants Cortex to quit.

    Python calls its own handlers only when it is its turn, and while nothing happens in the
    windows that is never. So the signal is written into a socket, and Qt wakes up for that.
    """

    def __init__(self, quit: Callable[[], None], parent: QObject) -> None:
        super().__init__(parent)
        self._quit = quit
        # Nobody else holds them. If Python closed one, that would look like a signal.
        self._ours, self._theirs = socket.socketpair()
        for end in (self._ours, self._theirs):
            end.setblocking(False)
        signal.set_wakeup_fd(self._theirs.fileno(), warn_on_full_buffer=False)
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, lambda *_: None)
        self._heard = QSocketNotifier(self._ours.fileno(), QSocketNotifier.Type.Read, self)
        self._heard.activated.connect(self._read)

    def _read(self) -> None:
        if {signal.SIGINT, signal.SIGTERM} & set(self._ours.recv(64)):
            self._quit()


def preferences() -> QSettings:
    """What the windows remember between two starts. A home that was made up gets a file in it, or
    a trial would read and change what somebody has chosen in their own."""

    if is_own_home():
        return QSettings("Cortex", "Desktop")
    return QSettings(str(Path.home() / "Library" / "Preferences" / "Cortex.ini"), QSettings.Format.IniFormat)


def run() -> int:
    """The whole program. Comes back with its exit code, unless macOS has waited for its end."""

    mac = None
    if mac_native.is_macos() and "QT_QPA_PLATFORM" not in os.environ:
        from cortex.apps.desktop_shell.app.mac import Mac

        mac = Mac()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Cortex")
    app.setOrganizationName("Cortex")
    app.setQuitOnLastWindowClosed(False)
    install_application_fonts()
    app.setFont(face("body").font)

    def end() -> None:
        if mac is not None:
            mac.may_go_on()
        app.exit(0)

    life = Life(Outside(get_config(), preferences()), end)
    if mac is not None:
        mac.asks(life)
    app.installEventFilter(_Asks(life.quit, app))
    _Signals(life.quit, app)
    # Should macOS say nothing, it is somebody who wants to see it.
    QTimer.singleShot(_A_SECOND if mac is not None else 0, life, life.begins)
    logger.info("startup.ready name=qt_event_loop")
    return int(app.exec())


def _put_on_the_clipboard(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


def _flush() -> None:
    for handler in logging.getLogger().handlers:
        handler.flush()


__all__ = ["Life", "Outside", "run"]
