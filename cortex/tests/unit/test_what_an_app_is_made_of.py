"""What the app is packed from is on any Mac that it says it runs on.

The image for Intel once came to the last step of a release before anybody saw that it needed a library
from Homebrew, and the one for Apple silicon named a macOS that numpy does not run on."""

from __future__ import annotations

import re
import subprocess
from importlib.metadata import Distribution, distribution
from pathlib import Path

import pytest
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[3]
INSTALLS = (ROOT / "cortex/scripts/install_python.sh").read_text(encoding="utf-8")


def _named_in(file: str, how: str) -> list[str]:
    return re.findall(how, (ROOT / file).read_text(encoding="utf-8"))


def _the_app_needs(name: str = "cortex", found: dict[str, Distribution] | None = None) -> dict[str, Distribution]:
    """Every package that the app has at runtime, and those that they have."""

    found = {} if found is None else found
    for line in distribution(name).requires or ():
        need = Requirement(line)
        if need.name.lower() not in found and (need.marker is None or need.marker.evaluate({"extra": ""})):
            found[need.name.lower()] = distribution(need.name)
            _the_app_needs(need.name, found)
    return found


def test_the_oldest_macos_is_the_same_wherever_it_is_named() -> None:
    [oldest] = _named_in("cortex/scripts/cortex.spec", r'"LSMinimumSystemVersion": "([\d.]+)"')
    assert _named_in("cortex/scripts/verify_macos_release.py", r'"LSMinimumSystemVersion": "([\d.]+)"') == [oldest]
    assert re.findall(r'^OLDEST_MACOS="([\d.]+)"$', INSTALLS, re.MULTILINE) == [oldest]
    for page in ("README.md", "CONTRIBUTING.md", "docs/setup.md", "docs/limitations.md", "site/page.html"):
        assert set(_named_in(page, r"macOS (\d+) (?:or|and) later")) == {oldest.removesuffix(".0")}, page


def test_every_package_runs_on_the_oldest_macos_that_the_app_names() -> None:
    [oldest] = _named_in("cortex/scripts/cortex.spec", r'"LSMinimumSystemVersion": "(\d+)\.0"')
    needs = _the_app_needs()
    assert {"numpy", "pyside6-essentials", "cryptography", "countermand"} <= set(needs)
    for name, package in needs.items():
        wants = [int(major) for major in re.findall(r"-macosx_(\d+)_", package.read_text("WHEEL") or "")]
        assert not wants or min(wants) <= int(oldest), f"{name} {package.version} needs macOS {min(wants)}"


def test_no_package_has_a_library_from_elsewhere_on_this_mac() -> None:
    libraries = [
        str(package.locate_file(file))
        for package in _the_app_needs().values() for file in package.files or ()
        # Qt can speak with databases of others, and nobody packs that.
        if "sqldrivers" not in file.parts and _is_a_library(Path(str(package.locate_file(file))))
    ]  # fmt: skip
    assert len(libraries) > 50
    said = subprocess.run(["otool", "-L", *libraries], capture_output=True, text=True, check=True).stdout
    wants = {line.split(" (")[0].strip() for line in said.splitlines() if line.startswith("\t")}
    known = ("@rpath/", "@loader_path/", "@executable_path/", "/usr/lib/", "/System/Library/")
    # A library names itself first, and some do that by the folder in which they were once built.
    themselves = {Path(file).name for file in libraries}
    assert {want for want in wants if not want.startswith(known) and Path(want).name not in themselves} == set()


def _is_a_library(file: Path) -> bool:
    if not file.is_file() or file.suffix not in ("", ".so", ".dylib"):
        return False
    with file.open("rb") as opened:
        return opened.read(4) in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")


def test_openssl_is_the_same_on_both_kinds_of_mac() -> None:
    """Its wheel for Apple silicon brings one within itself. For Intel ours is built with the one that
    the script names: whoever takes a newer ``cryptography`` looks which one that has."""

    backend = pytest.importorskip("cryptography.hazmat.backends.openssl.backend").backend
    [version] = re.findall(r'^OPENSSL_VERSION="([\d.]+)"$', INSTALLS, re.MULTILINE)
    assert backend.openssl_version_text().split()[:2] == ["OpenSSL", version]
