"""``verify_macos_release.py`` opens the packaged app once before anybody gets it. What it finds out
there, it finds out here about the program that is in the package."""

from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import cortex
from cortex.apps.desktop_shell.app import settings
from cortex.scripts.verify_macos_release import ReleaseVerificationError, _probe_frozen_startup
from cortex.tests.support.held import held_by

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="there is one for macOS alone")


def _packed(folder: Path, *command: str) -> Path:
    """Something that can be started like the app."""

    app = folder / "Cortex"
    words = " ".join(f"'{word}'" for word in (*held_by(os.getpid()), sys.executable, "-m", *command))
    app.write_text(f"#!/bin/sh\nexec {words}\n")
    app.chmod(0o755)
    return app


def _around(folder: Path) -> dict[str, str]:
    root = str(Path(cortex.__file__).resolve().parents[1])
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(folder), "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": os.pathsep.join([root, os.environ.get("PYTHONPATH", "")]), "PYTHONDONTWRITEBYTECODE": "1",
    }  # fmt: skip


def _checked(folder: Path, *command: str) -> str:
    """What is in the log of one that has passed, or why it has not."""

    folder.mkdir()
    try:
        found = _probe_frozen_startup(_packed(folder, *command), base_env=_around(folder))
    except ReleaseVerificationError as error:
        return f"refused: {error}"
    return str(found["startup_log"])


def test_the_program_passes_and_what_cannot_be_built_is_noticed(tmp_path: Path) -> None:
    """Something was left out when the app was packed. Without the check, somebody would find out
    with their first suggestion, or when they go to that page."""

    hand = "cortex.tests.support.hand"
    apps = {
        "whole": ("cortex.apps.desktop_shell.bootstrap",),
        "no card": (hand, "the card cannot be built"), "no page": (hand, "a page cannot be built"),
    }
    with ThreadPoolExecutor() as at_once:
        logs = dict(zip(apps, at_once.map(lambda name: _checked(tmp_path / name, *apps[name]), apps), strict=True))
    pages = len(("Today", "Days", "Settings")) + len(settings._PAGES)
    assert f"startup.windows built=5 pages={pages}" in logs["whole"], "every one was built"
    for planted in ("no card", "no page"):
        assert logs[planted].startswith("refused: "), planted
        assert "nothing in it has gone wrong" in logs[planted], "that is what it misses in the log"
