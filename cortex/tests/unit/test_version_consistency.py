"""Canonical-version drift and runtime projection tests."""

from __future__ import annotations

from pathlib import Path

from cortex import __version__
from cortex.scripts.sync_versions import canonical_version, check
from cortex.tests.support.daemon import played
from cortex.tests.support.http import asking


def test_all_generated_version_surfaces_are_current() -> None:
    version = canonical_version()
    assert check(version) == []
    assert __version__ == version


async def test_whoever_asks_the_daemon_hears_the_same_version(tmp_path: Path) -> None:
    async with asking(played(tmp_path)) as http:
        assert (await http.get("/health")).json()["version"] == canonical_version()
