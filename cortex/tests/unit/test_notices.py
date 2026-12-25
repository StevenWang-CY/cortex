"""With what others have made goes the licence under which it may go along."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from importlib.metadata import distributions, version
from importlib.util import find_spec
from pathlib import Path

import pytest
from packaging.requirements import Requirement

from cortex.scripts import notices as module
from cortex.scripts.notices import NoLicence, notices

APART = f"\n{'-' * 78}\n\n"


def file(name: str) -> str:
    """Where this is imported from, which is how PyInstaller knows it."""

    found = find_spec(name)
    assert found is not None and found.origin is not None
    return found.origin


def test_each_part_is_named_with_its_own_terms_and_nothing_else_is() -> None:
    said = notices([file(name) for name in ("json", "httpx", "httpx._client", "cortex", "countermand.journal")])
    beginning, python, httpx = said.split(APART)
    assert beginning.startswith("Cortex is under the MIT License")
    assert python.startswith(f"Python {sys.version.split()[0]}\n") and "PYTHON SOFTWARE FOUNDATION" in python
    assert httpx.startswith(f"httpx {version('httpx')}\nhttps://")
    assert "Encode OSS Ltd" in httpx and "Redistributions in binary form must reproduce" in httpx


def test_qt_brings_no_text_so_ours_goes_along_with_where_its_source_is() -> None:
    [_, _, qt] = notices([file("PySide6.QtCore"), file("shiboken6.Shiboken")]).split(APART)
    assert re.match(r"PySide6_Essentials [\d.]+\n\S+\nshiboken6 [\d.]+\n", qt)
    for words in ("can be replaced there", "https://download.qt.io/", "GNU LESSER GENERAL PUBLIC LICENSE",
                  "GNU GENERAL PUBLIC LICENSE", "END OF TERMS AND CONDITIONS"):  # fmt: skip
        assert words in qt, words


@pytest.mark.skipif(sys.platform != "darwin", reason="there is no PyObjC elsewhere")
def test_all_of_pyobjc_has_the_licence_that_only_some_of_it_brings() -> None:
    [_, _, objc] = notices([file("objc"), file("AppKit"), file("Vision")]).split(APART)
    assert [line.split()[0] for line in objc.splitlines() if line.startswith("pyobjc")] == [
        "pyobjc-core", "pyobjc-framework-Cocoa", "pyobjc-framework-Vision",
    ]  # fmt: skip
    assert objc.count("Ronald Oussoren\n") == 1 and "MIT license" in objc


@pytest.mark.parametrize("where", ["beside the packages", "somewhere on this Mac"])
def test_a_build_with_something_that_nobody_knows_ends_there(tmp_path: Path, where: str) -> None:
    beside = Path(file("httpx")).parents[1] / "nobody_knows.so"
    stranger = beside if where == "beside the packages" else tmp_path / "libstrange.dylib"
    with pytest.raises(NoLicence, match=stranger.name):
        notices([file("httpx"), stranger])


def test_a_build_with_something_that_has_no_licence_ends_there(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_texts", lambda part: [])
    with pytest.raises(NoLicence, match="httpx comes without a licence"):
        notices([file("httpx")])


def needed(name: str, extras: frozenset[str] = frozenset({""})) -> Iterator[str]:
    """This package, and whatever it needs while it runs."""

    known = {module._name(one): one for one in distributions()}
    to_see, seen = [(name, extras)], set[tuple[str, frozenset[str]]]()
    while to_see:
        one = to_see.pop()
        if one in seen:
            continue
        seen.add(one)
        yield one[0]
        for wanted in map(Requirement, known[one[0]].requires or ()):
            if wanted.marker is None or any(wanted.marker.evaluate({"extra": extra}) for extra in one[1]):
                other = re.sub(r"[-_.]+", "-", wanted.name).lower()
                to_see.append((other, frozenset({"", *wanted.extras})))


def test_whatever_cortex_needs_has_a_licence_to_go_along_with() -> None:
    """Whoever adds something reads it here, and not when a release is built."""

    known = {module._name(one): one for one in distributions()}
    names = {*needed("cortex")} - {"cortex"}
    assert {"pyside6-essentials", "h11"} <= names, "also what is only needed by something that is needed"
    assert all(module._terms(name, known) for name in names)
