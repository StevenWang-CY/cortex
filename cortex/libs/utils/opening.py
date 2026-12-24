"""What a program opens, as it says of itself.

Every program on a Mac has a file in which it tells macOS what it can open. A browser opens
``http``, and nothing else does. An editor calls itself a tool for developers and edits source code.
One of the two is not enough: there are chats that call themselves that, and Word edits plain text.
"""

from __future__ import annotations

import plistlib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Final

from cortex.libs.ports.mac import Opens

_FOR_DEVELOPERS: Final = "public.app-category.developer-tools"
_ANY_TEXT: Final = frozenset(
    {"public.content", "public.data", "public.item", "public.plain-text", "public.text"}
)
_CODE: Final = frozenset("* c cpp cs go java js kt php py rb rs scala swift ts".split())
"""As older programs still say it, by how the names of files end. Scripts for a shell are left out: a
terminal opens those too."""


def what_it_opens(program: Path) -> Opens:
    """``program`` is the folder that a person takes for the program. If nobody can read what it says,
    it is neither."""

    try:
        with (program / "Contents" / "Info.plist").open("rb") as file:
            return _what(plistlib.load(file))
    except Exception:
        # Every program writes this file as it likes, and an app from the iPhone has none here.
        return "neither"


def _what(says: Mapping[str, Any]) -> Opens:
    links = _all(says.get("CFBundleURLTypes", ()), "CFBundleURLSchemes")
    if "http" in links:
        return "pages"
    edits = [
        kind for kind in says.get("CFBundleDocumentTypes", ())
        if kind.get("CFBundleTypeRole") == "Editor"
    ]  # fmt: skip
    kinds, names = _all(edits, "LSItemContentTypes"), _all(edits, "CFBundleTypeExtensions")
    is_code = kinds & _ANY_TEXT or names & _CODE or any(
        kind.endswith(("source-code", "-source")) for kind in kinds
    )  # fmt: skip
    return "code" if is_code and says.get("LSApplicationCategoryType") == _FOR_DEVELOPERS else "neither"


def _all(kinds: Iterable[Mapping[str, Any]], what: str) -> set[str]:
    """It says that for each kind of links or files by itself."""

    return {one.lower() for kind in kinds for one in kind.get(what, ())}


__all__ = ["what_it_opens"]
