"""What every test runs in: a home and preferences of its own, and a screen nobody sees.

All of it is set up while this file loads, before any Cortex module is imported,
because many of them look up their paths once and keep them.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

_SANDBOX_HOME: Path | None = None
_MOST_OF_A_NAME = 100


def _install_home_sandbox() -> None:
    """Point ``HOME`` and its relatives at an empty folder.

    Every path of Cortex begins there: goals, costs, onboarding, logs. Only what
    it stores begins in the working directory when it runs from source, so that
    is moved too. A test that forgets to patch one of them must not write into
    the profile of the person who runs it. ``CORTEX_TEST_REAL_HOME=1`` turns this
    off, for a deliberate experiment on one's own machine.
    """

    global _SANDBOX_HOME
    if os.environ.get("CORTEX_TEST_REAL_HOME") == "1":
        return
    sandbox = Path(tempfile.mkdtemp(prefix="cortex-test-home-"))
    (sandbox / "Library" / "Application Support").mkdir(parents=True)
    (sandbox / "Library" / "Logs").mkdir()
    (sandbox / "Library" / "Preferences").mkdir()
    os.environ["HOME"] = str(sandbox)
    os.environ["XDG_CONFIG_HOME"] = str(sandbox / ".config")
    os.environ["XDG_DATA_HOME"] = str(sandbox / ".local" / "share")
    os.environ["XDG_STATE_HOME"] = str(sandbox / ".local" / "state")
    os.environ["XDG_CACHE_HOME"] = str(sandbox / ".cache")
    os.environ["CORTEX_STORAGE__PATH"] = str(sandbox / "storage")
    _SANDBOX_HOME = sandbox


def _install_preferences_sandbox() -> None:
    """Give ``QSettings("Cortex", "Desktop")`` a file in the sandbox.

    ``HOME`` alone does not: macOS answers for a domain from ``cfprefsd``, which
    never looks at the file that ``QSettings.fileName()`` names. Only a store
    with an explicit format is beyond its reach. So the name itself is replaced
    before any module takes it from ``PySide6.QtCore``.
    """

    if _SANDBOX_HOME is None:
        return
    try:
        from PySide6 import QtCore
    except ImportError:  # Without Qt nothing can ask for them.
        return

    real = QtCore.QSettings
    ini, user = real.Format.IniFormat, real.Scope.UserScope
    real.setPath(ini, user, str(_SANDBOX_HOME / "Library" / "Preferences"))

    class SandboxedQSettings:
        """Is called like the class, and has its enums."""

        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            if ini in args:  # a test that names a file of its own
                return real(*args, **kwargs)
            return real(ini, user, "CortexTestSandbox", "Desktop")

        def __getattr__(self, name: str) -> Any:
            return getattr(real, name)

    QtCore.QSettings = SandboxedQSettings()


def _install_screen() -> None:
    """Let Qt draw without a screen, with the 72 dots to the inch of a Mac.

    Left alone, Qt assumes 96. Every size in points would be a third larger than
    in the app, and no test about room or clipping would mean anything.
    """

    if os.environ.get("QT_QPA_PLATFORM", "offscreen") == "offscreen":
        screen = Path(__file__).with_name("support") / "screen.json"
        os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={screen}"


def _detach_developer_env_files() -> None:
    """Keep the ``.env`` in the working directory from deciding what a test measures.

    Tests about such files name them.
    """

    if os.environ.get("CORTEX_TEST_REAL_HOME") == "1":
        return
    from cortex.libs.config.settings import CortexConfig

    CortexConfig.model_config["env_file"] = None


def _have_the_same_hours() -> None:
    """Wherever this runs."""

    from cortex.tests.support.hours import the_same_everywhere

    the_same_everywhere()


def _signal_nobody_else() -> None:
    """Whoever runs the tests may have a Cortex open."""

    from cortex.tests.support import only_ours

    only_ours.begins(os.getpid())


_install_home_sandbox()
_install_preferences_sandbox()
_install_screen()
_detach_developer_env_files()
_have_the_same_hours()
_signal_nobody_else()


def pytest_addoption(parser: pytest.Parser) -> None:
    much_to_do = parser.getgroup("a Mac that has much to do", "see tests/support/busy.py")
    much_to_do.addoption(
        "--busy", type=float, default=0.0, metavar="MS", help="answers come up to so many ms late"
    )
    much_to_do.addoption("--busy-seed", type=int, default=1, help="chooses which, and how late")


def pytest_configure(config: pytest.Config) -> None:
    if most := config.getoption("--busy"):
        from cortex.tests.support import busy

        busy.begins(most / 1000, config.getoption("--busy-seed"))


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--busy"):
        for item in items:
            if item.get_closest_marker("to_the_moment"):
                item.add_marker(pytest.mark.skip(reason="on a busy Mac there is no exact moment"))


def pytest_make_parametrize_id(val: object) -> str | None:
    """What a test is given becomes a part of its name, and each name stands on a line of the log.
    One of a hundred thousand characters made GitHub's runner stand still, without a word, until
    the time of the whole job was over."""

    if isinstance(val, str | bytes) and len(val) > _MOST_OF_A_NAME:
        beginning = val[:40] if isinstance(val, str) else val[:40].decode("ascii", "replace")
        return f"{beginning} and so on, {len(val)} in all"
    return None


def pytest_unconfigure(config: pytest.Config) -> None:
    """Remove the sandbox home once the session is over."""

    if _SANDBOX_HOME is not None and _SANDBOX_HOME.is_dir():
        shutil.rmtree(_SANDBOX_HOME, ignore_errors=True)


@pytest.fixture(autouse=True)
def _what_is_kept_ends_with_its_test() -> Iterator[None]:
    """What is on the disk outlives the daemon that wrote it down. It must not outlive the test.
    Neither must a configuration that was read from what a test had set."""

    yield
    _have_the_same_hours()
    if _SANDBOX_HOME is None:
        return
    from cortex.libs.config.settings import reset_config
    from cortex.libs.utils.platform import get_config_dir

    reset_config()
    shutil.rmtree(_SANDBOX_HOME / "storage", ignore_errors=True)
    for name in ("goals", "quiet_mode_history", "cost_ledger", "store"):  # Of older versions.
        (get_config_dir() / f"{name}.json").unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def _whoever_switches_the_log_off_switches_it_on() -> Iterator[None]:
    """It goes for the whole process. Whatever comes after such a test hears nothing any more, and
    what that is depends on how many processes there are. It is the same with how much is written: a
    program that a test has started within itself writes more, and that is put back here."""

    level = logging.root.level
    yield
    logging.root.setLevel(level)
    if logging.root.manager.disable:
        logging.disable(logging.NOTSET)
        pytest.fail("it has left the log switched off for every test after it")
