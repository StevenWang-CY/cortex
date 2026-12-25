"""An app that does not start says why, though nobody has a terminal open."""

from __future__ import annotations

import errno
import logging
import stat
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from cortex.apps.desktop_shell import bootstrap, mistakes
from cortex.libs.config.settings import get_config


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """The logs of one start. Afterwards all is as it was."""

    folder, root = tmp_path / "logs", logging.getLogger()
    # A daemon in a test before this one may have left a listener, which writes to nobody by now.
    for left in [one for one in root.handlers if type(one).__module__.startswith("cortex.")]:
        root.removeHandler(left)
    before, level = list(root.handlers), root.level
    monkeypatch.setattr(mistakes, "_written", set())
    monkeypatch.setattr(mistakes, "_counted", [0])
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
    told: list[tuple[str, str]] = []
    monkeypatch.setattr(bootstrap, "_tell", lambda *said: told.append(said))
    bootstrap.run_guarded(lambda: 1 // 0)
    [(name, helps)] = told
    assert name in (folder / "startup.log").read_text(encoding="utf-8")
    assert helps == "Nothing was begun. If it is still on the disk image, drag it into Applications first."


def test_an_error_that_knows_what_helps_says_so_itself(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A line in a file that cannot be read has nothing to do with a disk image."""

    told: list[str] = []
    monkeypatch.setattr(bootstrap, "_tell", lambda _, helps: told.append(helps))
    monkeypatch.setenv("CORTEX_API__PORT", "ninety")

    def program() -> int:
        get_config.cache_clear()
        get_config()
        return 0

    assert bootstrap.run_guarded(program) == 1
    assert "CORTEX_API__PORT" in told[0] and "disk image" not in told[0]
    log = (folder / "startup.log").read_text(encoding="utf-8")
    last = (folder / "last-startup-error.txt").read_text(encoding="utf-8")
    assert "CORTEX_API__PORT" in log and "CORTEX_API__PORT" in last
    assert "ninety" not in log + last, "a log says which one, and never what stood there"


def test_an_error_later_on_is_written_down_and_disturbs_nobody(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app runs. A dialog that says it didn't start would be wrong, and there may be many."""

    monkeypatch.setattr(bootstrap, "_tell", lambda *_: pytest.fail("somebody was disturbed"))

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
    assert mistakes.how_many() == 2, "and at the end the app says so"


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
    assert not bootstrap.has_log(), "and it sends nobody there"


def test_a_log_that_cannot_be_written_is_none(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """On a full disk it breaks off in the middle of the first error. It is no use to anybody until
    there is room again."""

    bootstrap.open_log()
    assert bootstrap.has_log()
    [log] = [one for one in logging.getLogger().handlers if isinstance(one, bootstrap._Log)]
    whole = log.stream

    class Full:
        def write(self, _: str) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        def flush(self) -> None: ...

        def seek(self, *_: int) -> None: ...

        def tell(self) -> int:
            return 0

    log.stream = Full()
    logging.getLogger("cortex").error("the first error")
    assert not bootstrap.has_log()
    log.stream = whole
    logging.getLogger("cortex").error("the second one")
    assert bootstrap.has_log()
    assert capsys.readouterr().err == "", "nobody reads what is printed about that"
