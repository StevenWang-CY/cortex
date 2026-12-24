"""The first thing that runs in the packaged app. Nobody would see it fail otherwise.

It needs nothing but Python itself until the log is open. Then the app is loaded, which can
fail in many ways that have to be written down somewhere: opened from the Finder, a program
has no terminal to complain in.
"""

from __future__ import annotations

import logging
import os
import platform
import sys
import threading
import traceback
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType
from typing import Final
from uuid import uuid4

logger = logging.getLogger(__name__)

_FOLDER = Path.home() / "Library" / "Logs" / "Cortex"
_AT_MOST: Final = 2 * 1024 * 1024
_CONTROL_C: Final = 130


def log_folder() -> Path:
    """Where Cortex writes about itself."""

    return _FOLDER


class _Log(RotatingFileHandler):
    """The one of this program."""

    def __init__(self, file: Path) -> None:
        super().__init__(file, maxBytes=_AT_MOST, backupCount=3, encoding="utf-8")
        self.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s", "%Y-%m-%dT%H:%M:%S%z")
        )


def open_log() -> None:
    """Only this person can read it."""

    folder, root = log_folder(), logging.getLogger()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not any(isinstance(handler, _Log) for handler in root.handlers):
        root.addHandler(_Log(folder / "startup.log"))
    for path, mode in ((folder, 0o700), (folder / "startup.log", 0o600)):
        try:
            path.chmod(mode)
        except OSError as error:
            # Not every disk knows such things, and a log is worth more than that.
            logger.warning("%s can be read by others: %s", path.name, error)
    root.setLevel(logging.INFO)


# -- when it fails ------------------------------------------------------------


def report(error: BaseException) -> str:
    """Write down why the app is not there, and tell the person. Returns what to ask for in the
    log."""

    name = f"startup-{uuid4().hex[:12]}"
    logger.critical("startup.failed incident_id=%s", name, exc_info=error)
    words = (
        f"Cortex didn’t start.\nReference: {name}\nVersion: {_version()}\n"
        f"Machine: {platform.machine()}\nPackaged: {bool(getattr(sys, 'frozen', False))}\n\n"
        + "".join(traceback.format_exception(error))
    )
    try:
        _write(log_folder() / "last-startup-error.txt", words)
    except OSError:
        logger.exception("It could not be written into a file of its own")
    _tell(name)
    return name


def _write(file: Path, words: str) -> None:
    new = file.with_suffix(".tmp")
    new.touch(mode=0o600)
    new.write_text(words, encoding="utf-8")
    new.replace(file)


def _version() -> str:
    try:
        from cortex import __version__
    except Exception:
        return "unknown"
    return __version__


def _tell(name: str) -> None:
    if os.environ.get("CORTEX_HEADLESS_STARTUP") == "1":
        return
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QApplication, QMessageBox

        # Without one there is no window to say it in.
        app = QApplication.instance() or QApplication(sys.argv[:1])
        box = QMessageBox()
        box.setText("Cortex didn’t start.")
        box.setInformativeText(
            "Nothing was begun. If it is still on the disk image, drag it into Applications first."
            f"\n\nIts log says what happened, under {name}."
        )
        show = box.addButton("Show the log", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is show:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_folder())))
        app.quit()
    except Exception:
        logger.exception("Nobody could be told that Cortex didn't start")


def _write_down_what_nobody_catches() -> None:
    """Once the windows are there, an error in one of them ends nothing. It is written down."""

    def in_a_window(
        kind: type[BaseException], error: BaseException, where: TracebackType | None
    ) -> None:
        logger.critical("Something went wrong in a window", exc_info=(kind, error, where))

    def in_a_thread(failed: threading.ExceptHookArgs) -> None:
        name = failed.thread.name if failed.thread is not None else "a thread"
        error = failed.exc_value or failed.exc_type()
        logger.critical("Something went wrong in %s", name, exc_info=error)

    sys.excepthook = in_a_window
    threading.excepthook = in_a_thread


# -- running it ---------------------------------------------------------------


def run_guarded(program: Callable[[], int]) -> int:
    """Run it, and come back with its exit code. If it fails, somebody hears of it."""

    try:
        open_log()
    except OSError as error:
        # The disk may be full. The app says so better than a program that isn't there.
        logger.error("There is no log: %s", error)
    _write_down_what_nobody_catches()
    logger.info(
        "startup.begin version=%s frozen=%s architecture=%s executable=%s",
        _version(), bool(getattr(sys, "frozen", False)), platform.machine(), sys.executable,
    )  # fmt: skip
    try:
        return program()
    except KeyboardInterrupt:
        return _CONTROL_C
    except Exception as error:
        report(error)
        return 1


def main() -> int:
    def program() -> int:
        # To load all of it may already be what fails.
        from cortex.apps.desktop_shell.main import main

        return main()

    return run_guarded(program)


if __name__ == "__main__":
    sys.exit(main())
