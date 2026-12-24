"""``verify_macos_release.py`` opens the packaged app once before anybody gets it. What it finds out
there, it finds out here about the program that is in the package."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

import cortex
from cortex.apps.desktop_shell.app import settings
from cortex.scripts.verify_macos_release import ReleaseVerificationError, _probe_frozen_startup

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="there is one for macOS alone")


def _packed(folder: Path, *command: str) -> Path:
    """Something that can be started like the app."""

    app = folder / "Cortex"
    words = " ".join(f"'{word}'" for word in (sys.executable, "-m", *command))
    app.write_text(f"#!/bin/sh\nexec {words}\n")
    app.chmod(0o755)
    return app


def _around(folder: Path) -> dict[str, str]:
    root = str(Path(cortex.__file__).resolve().parents[1])
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(folder), "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": os.pathsep.join([root, os.environ.get("PYTHONPATH", "")]), "PYTHONDONTWRITEBYTECODE": "1",
    }  # fmt: skip


def test_the_program_passes(tmp_path: Path) -> None:
    app = _packed(tmp_path, "cortex.apps.desktop_shell.bootstrap")
    found = _probe_frozen_startup(app, base_env=_around(tmp_path))
    assert found["returncode"] == 0
    pages = len(("Today", "Days", "Settings")) + len(settings._PAGES)
    assert f"startup.windows built=4 pages={pages}" in found["startup_log"], "every one was built"


@pytest.mark.parametrize("planted", ["the card cannot be built", "a page cannot be built"])
def test_what_cannot_be_built_is_noticed(tmp_path: Path, planted: str) -> None:
    """Something was left out when the app was packed. Somebody would find out with their first
    suggestion."""

    app = _packed(tmp_path, "cortex.tests.support.hand", planted)
    with pytest.raises(ReleaseVerificationError, match="nothing in it has gone wrong"):
        _probe_frozen_startup(app, base_env=_around(tmp_path))
