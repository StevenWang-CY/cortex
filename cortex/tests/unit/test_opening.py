"""Which programs are browsers and which are editors, by what they say of themselves."""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.ports.mac import Opens
from cortex.libs.utils.opening import what_it_opens


def edits(*endings: str, of: tuple[str, ...] = (), role: str = "Editor") -> dict[str, Any]:
    return {
        "CFBundleTypeRole": role, "CFBundleTypeExtensions": list(endings),
        "LSItemContentTypes": list(of),
    }  # fmt: skip


def says(for_: str = "", *documents: dict[str, Any], links: tuple[str, ...] = ()) -> dict[str, Any]:
    said: dict[str, Any] = {"CFBundleDocumentTypes": list(documents)}
    if for_:
        said["LSApplicationCategoryType"] = f"public.app-category.{for_}"
    if links:
        said["CFBundleURLTypes"] = [{"CFBundleURLSchemes": [link]} for link in links]
    return said


@pytest.mark.parametrize(
    ("program", "opens"),
    [
        pytest.param(says(links=("comet", "HTTP", "https")), "pages", id="a browser"),
        pytest.param(
            says("developer-tools", edits(of=("public.swift-source",))), "code", id="one like Xcode"
        ),
        pytest.param(
            says("developer-tools", edits("md"), edits("TS", "tsx")), "code", id="one like VS Code"
        ),
        pytest.param(says("developer-tools", edits("java")), "code", id="one for a single language"),
        pytest.param(
            says("developer-tools", edits(of=("public.data",))), "code", id="one that edits anything"
        ),
        pytest.param(says("developer-tools", links=("slack",)), "neither", id="a chat"),
        pytest.param(
            says("developer-tools", edits("command", "sh")), "neither", id="a terminal"
        ),
        pytest.param(
            says("developer-tools", edits("java", role="Viewer")), "neither", id="one that shows code"
        ),
        pytest.param(
            says("productivity", edits(of=("public.plain-text",))), "neither", id="one like Word"
        ),
        pytest.param({}, "neither", id="one that says nothing"),
    ],
)
def test_a_program_is_what_it_says_that_it_opens(
    tmp_path: Path, program: dict[str, Any], opens: Opens
) -> None:
    (tmp_path / "Contents").mkdir()
    (tmp_path / "Contents" / "Info.plist").write_bytes(plistlib.dumps(program))
    assert what_it_opens(tmp_path) == opens


@pytest.mark.parametrize("file", [None, b"", b"<plist>", plistlib.dumps({"CFBundleURLTypes": [3]})])
def test_what_nobody_can_read_is_neither(tmp_path: Path, file: bytes | None) -> None:
    if file is not None:
        (tmp_path / "Contents").mkdir()
        (tmp_path / "Contents" / "Info.plist").write_bytes(file)
    assert what_it_opens(tmp_path) == "neither"


@pytest.mark.skipif(sys.platform != "darwin", reason="nothing of it is installed")
@pytest.mark.parametrize(
    ("program", "opens"),
    [
        ("/Applications/Safari.app", "pages"),
        ("/System/Applications/TextEdit.app", "neither"),
        ("/System/Applications/Utilities/Terminal.app", "neither"),
    ],
)
def test_the_programs_of_this_very_mac_are_taken_for_what_they_are(
    program: str, opens: Opens
) -> None:
    assert what_it_opens(Path(program)) == opens
