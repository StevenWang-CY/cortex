"""What others have made of the app, each with its licence: the file ``NOTICES.txt`` in it.

``cortex.spec`` gives this every file that goes into the app. So nothing is named that is not there,
and nothing is forgotten: a build in which something comes without its licence ends here.
"""

from __future__ import annotations

import os
import re
import sys
import sysconfig
from collections.abc import Iterable, Iterator, Mapping
from importlib.metadata import Distribution, distributions
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[2]
KEPT: Final = ROOT / "cortex" / "assets" / "licences"
"""The texts of Qt, whose packages bring none. They are from beside its source:
https://github.com/pyside/pyside-setup/tree/v6.11.2/LICENSES"""

_BEGINNING: Final = """\
Cortex is under the MIT License, which lies beside this file as LICENSE. What follows was made by
others. Each part keeps the licence that they gave it, and here is what that says. The licences of the
typeface and of what is built into the extensions lie beside those.
"""
_PYTHON: Final = """\
Python {version}
https://www.python.org/
What is built into it, and under which terms: https://docs.python.org/3/license.html"""
_QT: Final = """\
The libraries lie as files of their own in Cortex.app/Contents/Frameworks and can be replaced there.
Their source, for every version: https://download.qt.io/official_releases/QtForPython/pyside6/ and
https://download.qt.io/official_releases/qt/. What Qt has from others, and under which terms:
https://doc.qt.io/qt-6/licenses-used-in-qt.html"""
_LINE: Final = "-" * 78

_A_LICENCE: Final = re.compile(
    r"(licen[cs]es?|copying|notices?)([.-](txt|md|rst|apache2?|bsd|mit))?", re.IGNORECASE
)


class NoLicence(RuntimeError):
    """Something would be passed on without the terms under which that is allowed."""


def notices(packed: Iterable[str | Path]) -> str:
    """The whole text, for whoever gets these files."""

    known = {_name(one): one for one in distributions()}
    here = {_name(one): one for one in _whose(packed, known.values())}
    version = ".".join(str(number) for number in sys.version_info[:3])
    said = {_of_python(): [_PYTHON.format(version=version)]}
    for name in sorted(here):
        # Several that say the same say it once.
        said.setdefault(_terms(name, known), []).append(_called(here[name]))
    parts = ("\n".join([*who, "", terms, ""]) for terms, who in said.items())
    return f"\n{_LINE}\n\n".join([_BEGINNING, *parts])


def _whose(packed: Iterable[str | Path], known: Iterable[Distribution]) -> Iterator[Distribution]:
    """The packages that these files are from. Those of Python and our own are from none."""

    owners: dict[str, Distribution] = {}
    for one in known:
        folder = os.path.realpath(str(one.locate_file("")))
        owners |= {os.path.normpath(os.path.join(folder, str(file))): one for file in one.files or ()}
    python, ours = (os.path.realpath(folder) + os.sep for folder in (sys.base_prefix, ROOT))
    for file in dict.fromkeys(os.path.realpath(file) for file in packed):
        if (owner := owners.get(file)) is not None:
            yield owner
        elif "site-packages" in Path(file).parts or not file.startswith((python, ours)):
            raise NoLicence(f"nobody knows who has made {file}")


def _terms(name: str, known: Mapping[str, Distribution]) -> str:
    if name in ("pyside6-essentials", "shiboken6"):
        # The lesser one adds to the other, and is not whole without it.
        kept = ((KEPT / text).read_text(encoding="utf-8") for text in ("LGPL-3.0.txt", "GPL-3.0.txt"))
        return "\n\n".join([_QT, *(text.rstrip() for text in kept)])
    texts = _texts(known[name])
    if not texts and name.startswith("pyobjc-"):
        # All of it has one licence, and only some of its parts bring that. This one is always there.
        texts = _texts(known["pyobjc-framework-cocoa"])
    if not texts:
        raise NoLicence(f"{name} comes without a licence")
    return "\n\n".join(texts)


def _texts(part: Distribution) -> list[str]:
    """All that it brings. What is in a large one may have terms of its own."""

    found = (file for file in part.files or () if _A_LICENCE.fullmatch(file.name))
    texts = (Path(str(part.locate_file(file))).read_text(encoding="utf-8", errors="replace") for file in found)
    return [text for text in dict.fromkeys(text.strip() for text in texts) if text]


def _of_python() -> str:
    return (Path(sysconfig.get_path("stdlib")) / "LICENSE.txt").read_text(encoding="utf-8").strip()


def _called(part: Distribution) -> str:
    """Its name and version, and where it is from."""

    about = part.metadata
    pages = dict(page.lower().split(", ", 1) for page in about.get_all("Project-URL") or () if ", " in page)
    home = [*(about.get_all("Home-page") or ())]
    home += [pages[name] for name in ("homepage", "source", "source code", "repository") if name in pages]
    return "\n".join([f"{about['Name']} {part.version}", *home[:1]])


def _name(part: Distribution) -> str:
    return re.sub(r"[-_.]+", "-", part.metadata["Name"]).lower()


__all__ = ["NoLicence", "notices"]
