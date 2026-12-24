"""An app that does not start says why, though nobody has a terminal open."""

from __future__ import annotations

import logging
import stat
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.apps.desktop_shell import bootstrap


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """The logs of one start. Afterwards all is as it was."""

    folder, root = tmp_path / "logs", logging.getLogger()
    before, level = list(root.handlers), root.level
    monkeypatch.setattr(bootstrap, "_FOLDER", folder)
    monkeypatch.setenv("CORTEX_HEADLESS_STARTUP", "1")
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    yield folder
    for handler in [handler for handler in root.handlers if handler not in before]:
        root.removeHandler(handler)
        handler.close()
    root.setLevel(level)


def test_why_it_did_not_start_is_written_down(folder: Path) -> None:
    def broken() -> int:
        raise FileNotFoundError("the font is not there")

    assert bootstrap.run_guarded(broken) == 1
    log = (folder / "startup.log").read_text(encoding="utf-8")
    last = (folder / "last-startup-error.txt").read_text(encoding="utf-8")
    assert "startup.failed" in log, "the check of a release looks for this"
    assert "FileNotFoundError: the font is not there" in log
    assert "FileNotFoundError: the font is not there" in last
    name = last.partition("Reference: ")[2].split()[0]
    assert name in log, "what the person is told can be found there"


def test_only_this_person_can_read_it(folder: Path) -> None:
    bootstrap.run_guarded(lambda: 1 // 0)
    modes = {path.name: stat.S_IMODE(path.stat().st_mode) for path in (folder, *folder.iterdir())}
    assert modes == {"logs": 0o700, "startup.log": 0o600, "last-startup-error.txt": 0o600}


def test_the_exit_code_is_that_of_the_program(folder: Path) -> None:
    def pressed() -> int:
        raise KeyboardInterrupt

    assert bootstrap.run_guarded(lambda: 0) == 0
    assert bootstrap.run_guarded(lambda: 7) == 7
    assert bootstrap.run_guarded(pressed) == 130
    assert not (folder / "last-startup-error.txt").exists()


def test_somebody_is_told_unless_there_is_no_screen(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[str] = []
    monkeypatch.setattr(bootstrap, "_tell", told.append)
    bootstrap.run_guarded(lambda: 1 // 0)
    assert len(told) == 1


def test_an_error_later_on_is_written_down_and_disturbs_nobody(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app runs. A dialog that says it didn't start would be wrong, and there may be many."""

    monkeypatch.setattr(bootstrap, "_tell", lambda _: pytest.fail("somebody was disturbed"))

    def program() -> int:
        def fails() -> None:
            raise RuntimeError("in a thread")

        thread = threading.Thread(target=fails, name="cortex-errand")
        thread.start()
        thread.join()
        try:
            raise RuntimeError("in a window")
        except RuntimeError as error:
            sys.excepthook(type(error), error, error.__traceback__)
        return 0

    assert bootstrap.run_guarded(program) == 0
    log = (folder / "startup.log").read_text(encoding="utf-8")
    assert "RuntimeError: in a thread" in log
    assert "RuntimeError: in a window" in log
    assert "startup.failed" not in log


def test_there_is_one_log_however_often_it_is_opened(folder: Path) -> None:
    before = len(logging.getLogger().handlers)
    bootstrap.open_log()
    bootstrap.open_log()
    assert len(logging.getLogger().handlers) == before + 1


def test_without_a_log_it_starts_all_the_same(folder: Path) -> None:
    """The disk may be full. The window says so, if there is one."""

    folder.write_text("a file is where the folder should be")
    assert bootstrap.run_guarded(lambda: 0) == 0
    assert bootstrap.run_guarded(lambda: 1 // 0) == 1
