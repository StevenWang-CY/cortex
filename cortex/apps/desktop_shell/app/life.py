"""The program from its first moment to its last.

Cortex runs in it, and so the two begin and end together. Closing a window ends nothing. To
quit takes the time Cortex needs to put things away, and no longer than somebody would wait.

Nothing that goes wrong with a window keeps Cortex from beginning, or this program from ending.

Somebody who opens it looks at a screen without it until all of this is loaded. So what is not
needed for the first picture is loaded by whoever needs it first, inside of a function.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QEventLoop, QObject, QSettings, QSocketNotifier, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell import mac_native, mistakes
from cortex.apps.desktop_shell.app import elsewhere
from cortex.apps.desktop_shell.app.engine import Daemon, Engine, Standing
from cortex.apps.desktop_shell.app.pages import Shared
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.app.windows import Windows
from cortex.apps.desktop_shell.bootstrap import has_log
from cortex.apps.desktop_shell.font_assets import install_application_fonts
from cortex.apps.desktop_shell.mistakes import apart
from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.views.claude.keychain import Drawer, Keychain
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.now import Trouble, this_moment
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.this_mac import Mac as Installed
from cortex.apps.desktop_shell.views.programs.this_mac import ThisMac
from cortex.apps.desktop_shell.views.settings.kept import Preferences, open_store
from cortex.apps.desktop_shell.views.settings.size import SIZES, chosen_size
from cortex.libs.config.settings import CortexConfig, get_config
from cortex.libs.schemas.realtime import MacNews
from cortex.libs.utils.platform import is_own_home
from cortex.services.keeping.local_time import this_mac

logger = logging.getLogger(__name__)

WITHIN: Final = 18.0
"""Seconds from the wish to quit until this program is gone, whatever happens. What was pressed last
gets one, Cortex hears for two what was said last, and takes fifteen at most to put things away.
Whoever has asked for it, a browser or macOS, waits for twenty."""
_A_MOMENT: Final = 1.0
_DRAWN_WITHIN: Final = 300
"""Milliseconds. If macOS has not wanted a picture by then, nobody waits for it."""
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
    clock: Callable[[], int] = this_moment
    """In Unix milliseconds."""
    ends_within: Callable[[float], object] = lambda seconds: None
    """From now on this process does not live longer than that. A test does."""


class Life(QObject):
    """One for the program."""

    def __init__(self, outside: Outside, end: Callable[[bool], object]) -> None:
        """``end`` is called once everything has been put away, and ends the program. It hears
        whether all of that went well."""

        super().__init__()
        self._outside, self._end = outside, end
        self._begun = self._leaving = self._gone = False
        self._waits_for_another = False
        """Another Cortex is quitting so that this one can begin."""
        self._before_the_end = True, 0
        """Whether Cortex had ended already when somebody quit, and what had gone wrong by then."""
        self._database = Path(outside.config.storage.path).expanduser() / outside.config.storage.sqlite_filename
        self.engine = Engine(outside.daemon, self._which)
        self._cortex = cortex = Presenter(self.engine)
        errands = Errands(self)
        self._kept = Preferences(outside.settings)
        self._errands = errands
        self._programs = Programs(outside.installed or ThisMac(), _put_on_the_clipboard, errands=errands)
        self.windows = Windows(Shared(
            cortex=cortex, config=outside.config,
            store=open_store(outside.settings, cortex.change),
            programs=self._programs,
            keys=outside.keys or Keychain(), errands=errands, kept=self._kept,
            remedy=self.remedy, clock=outside.clock,
        ))  # fmt: skip
        self.engine.stands.connect(self._stand)
        self._at_the_latest = QTimer(self, singleShot=True, interval=_DRAWN_WITHIN)
        self._at_the_latest.timeout.connect(self.start)
        self._lid_is_open = QEventLoop(self)
        self._for_so_long = QTimer(self, singleShot=True, interval=round(1000 * _BEFORE_SLEEP))
        self._for_so_long.timeout.connect(self._lid_is_open.quit)

    # -- the beginning ------------------------------------------------------

    def begins(self, *, at_login: bool = False) -> None:
        """The mark comes at once, and the window for somebody who has opened it. Cortex begins
        as soon as that is drawn: to load all of it would only keep the picture waiting."""

        if self._begun:
            return
        self._begun = True
        # First of all, for whatever becomes of the windows, Cortex begins.
        self._at_the_latest.start()
        has_mark = self.windows.show_the_mark()
        if not (at_login and has_mark):
            self.windows.show()
        if os.environ.get("CORTEX_HEADLESS_STARTUP") == "1":
            apart(self.windows.build_all)
        waits = [window for window in self.windows.built if window.isVisible()]
        for window in waits:
            window.installEventFilter(self)
        self._at_the_latest.start(_DRAWN_WITHIN if waits else 0)

    @called_by_qt
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """The first picture."""

        if event.type() is QEvent.Type.Paint:
            watched.removeEventFilter(self)
            if self._at_the_latest.isActive():
                self._at_the_latest.start(0)
        return False

    def comes_back(self) -> None:
        """Somebody wants Cortex, and that is more than its window: it has to run. This is all that
        a browser and an editor can do to start it while the program is open."""

        self.start()
        self.windows.show()

    def show_settings(self) -> None:
        self.windows.show("settings")

    def start(self) -> None:
        self._at_the_latest.stop()
        if not (self._leaving or self._waits_for_another):
            self.engine.start()

    def _stand(self, now: Standing) -> None:
        if self._leaving:
            if now.running == "stopped":
                self._go_soon()
        elif now.running == "running":
            self._programs.renew()
        elif now.trouble is not None and now.trouble.kind == "already":
            self._look_for_the_other()

    # -- when it is not there -----------------------------------------------

    def _which(self, error: BaseException, had_begun: bool) -> Trouble:
        from cortex.apps.desktop_shell.app import trouble

        until = this_mac().clock(self._outside.clock()) if had_begun else ""
        return trouble.which(error, self._database, begun_until=until, log=has_log())

    def remedy(self, name: str) -> None:
        """Somebody has pressed what helps: a ``Remedy``."""

        from cortex.apps.desktop_shell.app import trouble

        now = self.engine.standing
        match name:
            case "start" | "again":
                self.start()
            case "replace" if now.running == "stopped":
                self._replace_the_other()
            case "anew" if now.running == "stopped":
                self._put_the_database_aside()
                self.start()
            case "show":
                elsewhere.show_in_the_finder(
                    trouble.where(now.trouble.kind if now.trouble else "unknown", self._database)
                )
            case "newest":
                elsewhere.show_page(elsewhere.NEWEST)
            case "log":
                elsewhere.show_log()
            case "quit":
                self.quit()

    def _put_the_database_aside(self) -> None:
        from cortex.apps.desktop_shell.app import trouble

        try:
            trouble.put_aside(self._database, datetime.now())
        except OSError as error:
            # The next start says what is wrong with the folder.
            logger.error("The database could not be put aside: %s", error)

    def _look_for_the_other(self) -> None:
        """Cortex runs already. If it has a window, that comes to the front and this one goes. If
        not, somebody has to know why."""

        from cortex.apps.desktop_shell.app import over_http

        def hear(why_not: over_http.WhyNot) -> None:
            if why_not:
                self.engine.explain(Trouble(why_not, log=has_log()))
            else:
                self.quit()

        self._errands.run(
            self, partial(over_http.show_the_window, self._outside.config), hear, lambda _: hear("no answer")
        )

    def _replace_the_other(self) -> None:
        """Have it quit, and begin once it is gone. It may be an older one that still writes its day
        down, and until that is done nothing starts this one, whoever opens it again. If it does not go,
        the next start says so."""

        from cortex.apps.desktop_shell.app import over_http

        if self._waits_for_another:
            return
        self._waits_for_another = True
        self.engine.explain(Trouble("giving way", log=has_log()))

        def begin(_: object) -> None:
            self._waits_for_another = False
            self.start()

        self._errands.run(self, partial(over_http.end_the_other, self._outside.config), begin, begin)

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
        self._before_the_end = self.engine.is_gone(0), mistakes.how_many()
        # Before anybody else is asked to go. Whoever cannot must not keep all the others.
        self._outside.ends_within(WITHIN)
        logger.info("Cortex is to quit")
        apart(self.windows.make_way)
        apart(self._errands.finish)
        self.engine.stop()
        if self.engine.is_gone(0):
            self._go_soon()

    def _go_soon(self) -> None:
        """Whoever has asked for it is answered first."""

        QTimer.singleShot(0, self, self._go)

    def _go(self) -> None:
        if self._gone:
            return
        self._gone = True
        apart(self._kept.written)
        had_ended, mistakes_then = self._before_the_end
        well = (had_ended or self.engine.standing.trouble is None) and mistakes.how_many() == mistakes_then
        if mistakes.how_many():
            logger.error("The app has ended. In it %d things have gone wrong", mistakes.how_many())
        else:
            logger.info(mistakes.NONE_AT_ALL)
        self._end(well)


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

    kept = preferences()
    if larger := SIZES[chosen_size(Preferences(kept))]:
        os.environ["QT_SCALE_FACTOR"] = larger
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

    def end(well: bool) -> None:
        if mac is not None and well:
            # macOS has waited for this, and ends the program by itself. Otherwise it sees that by
            # the exit code.
            apart(mac.may_go_on)
        app.exit(0 if well else 1)

    life = Life(Outside(get_config(), kept, ends_within=_ends_within), end)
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


def _ends_within(seconds: float) -> None:
    """The clock has a thread of its own, for the windows may be what hangs. If Python itself does,
    or the disk on which the log is, macOS ends the process a moment later."""

    def too_long() -> None:
        logger.error("Cortex has not ended within %.0f s, and is ended now", seconds)
        for handler in logging.getLogger().handlers:
            handler.flush()
        os._exit(1)

    clock = threading.Timer(seconds, too_long)
    clock.daemon = True
    clock.start()
    signal.setitimer(signal.ITIMER_REAL, seconds + _A_MOMENT)


__all__ = ["Life", "Outside", "run"]
