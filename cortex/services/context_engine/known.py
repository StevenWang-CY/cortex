"""The programs that can tell what is in front of them, by the names macOS has for them.

Every browser that is made from Chromium can have the extension. It says that it is Edge if
it is, and else that it is Chrome.
"""

from __future__ import annotations

from typing import Literal

from cortex.libs.ports.clients import EDITORS, Kind

App = Literal["vscode", "chrome", "other"]

_EDITORS = {
    "com.microsoft.VSCode": "VS Code",
    "com.microsoft.VSCodeInsiders": "VS Code Insiders",
    "com.todesktop.230313mzl4w4u92": "Cursor",
    "com.visualstudio.code.oss": "Code - OSS",
    "com.vscodium": "VSCodium",
}
_EDGE = "com.microsoft.edgemac"
_CHROMIUM = {
    "com.brave.Browser": "Brave",
    "com.google.Chrome": "Chrome",
    "com.operasoftware.Opera": "Opera",
    "com.vivaldi.Vivaldi": "Vivaldi",
    "company.thebrowser.Browser": "Arc",
    "org.chromium.Chromium": "Chromium",
}
_OTHER_BROWSERS = {"com.apple.Safari": "Safari", "org.mozilla.firefox": "Firefox"}


def what_is(program: str) -> App:
    """An editor, a browser, or something else."""

    if program in _EDITORS:
        return "vscode"
    browsers = (_EDGE, *_CHROMIUM, *_OTHER_BROWSERS)
    return "chrome" if any(_is(program, name) for name in browsers) else "other"


def name_of(program: str) -> str:
    """What a person calls this editor or browser. Empty for any other program."""

    names = {**_EDITORS, _EDGE: "Edge", **_CHROMIUM, **_OTHER_BROWSERS}
    return next((name for known, name in names.items() if _is(program, known)), "")


def who_answers(program: str) -> tuple[Kind, ...]:
    """What the extension in this program says it is. Nobody answers for any other."""

    if program in _EDITORS:
        return EDITORS
    if _is(program, _EDGE):
        return ("edge",)
    return ("chrome",) if any(_is(program, name) for name in _CHROMIUM) else ()


def _is(program: str, name: str) -> bool:
    """Early versions of a browser have the same name with a word more: ``.canary``."""

    return program == name or program.startswith(f"{name}.")


__all__ = ["App", "name_of", "what_is", "who_answers"]
