"""Which programs are browsers and editors, what people call them, and who can speak for them. And in
which of them people talk to each other.

The usual ones stand in the tables here, by the names macOS has for them. Every browser that is made
from Chromium can have the extension. It says that it is Edge if it is, and else that it is Chrome.
Of any other program macOS is asked once what it opens. Whoever writes in an editor that nobody here
has heard of is no longer with one thing than whoever writes in one that says nothing.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Literal, NamedTuple

from cortex.libs.ports.clients import EDITORS, Kind
from cortex.libs.ports.mac import Opens
from cortex.services.estimate import role_of_program

App = Literal["vscode", "chrome", "other"]
"""An editor, a browser, or something else."""


class _Program(NamedTuple):
    app: App
    name: str
    """What a person calls it."""
    answers: tuple[Kind, ...] = ()
    """What the extension in it says that it is."""
    can_be_connected: bool = False
    """The window can do that. Everywhere else somebody has to put the extension in by hand."""


_USUAL: Mapping[str, _Program] = MappingProxyType(
    {
        "com.microsoft.VSCode": _Program("vscode", "VS Code", EDITORS, True),
        "com.microsoft.VSCodeInsiders": _Program("vscode", "VS Code Insiders", EDITORS, True),
        "com.todesktop.230313mzl4w4u92": _Program("vscode", "Cursor", EDITORS, True),
        "com.visualstudio.code.oss": _Program("vscode", "Code - OSS", EDITORS),
        "com.vscodium": _Program("vscode", "VSCodium", EDITORS, True),
        "com.microsoft.edgemac": _Program("chrome", "Edge", ("edge",), True),
        "com.brave.Browser": _Program("chrome", "Brave", ("chrome",)),
        "com.google.Chrome": _Program("chrome", "Chrome", ("chrome",), True),
        "com.operasoftware.Opera": _Program("chrome", "Opera", ("chrome",)),
        "com.vivaldi.Vivaldi": _Program("chrome", "Vivaldi", ("chrome",)),
        "company.thebrowser.Browser": _Program("chrome", "Arc", ("chrome",)),
        "org.chromium.Chromium": _Program("chrome", "Chromium", ("chrome",)),
        "com.apple.Safari": _Program("chrome", "Safari"),
        "org.mozilla.firefox": _Program("chrome", "Firefox"),
    }
)
_BY_WHAT_IT_OPENS: Mapping[Opens, tuple[App, tuple[Kind, ...]]] = MappingProxyType(
    {"pages": ("chrome", ("chrome",)), "code": ("vscode", EDITORS), "neither": ("other", ())}
)
_FOR_CALLS = (
    "com.alibaba.DingTalkMac", "com.apple.FaceTime", "com.cisco.webexmeetingsapp",
    "com.electron.lark", "com.hnc.Discord", "com.larksuite.larkApp", "com.microsoft.teams",
    "com.microsoft.teams2", "com.tencent.WeWorkMac", "com.tencent.meeting", "com.tencent.qq",
    "com.tencent.xinWeChat", "com.tinyspeck.slackmacgap", "net.whatsapp.WhatsApp",
    "org.whispersystems.signal-desktop", "ru.keepcoder.Telegram", "us.zoom.xos",
    # In this name a page in Safari listens.
    "com.apple.WebKit",
)  # fmt: skip


class KnownPrograms:
    """``ask`` puts the question to macOS: what a program is called, and what it opens."""

    def __init__(self, ask: Callable[[str], tuple[str, Opens]]) -> None:
        self._ask = ask
        self._learned: dict[str, _Program] = {}

    async def learn(self, program: str) -> None:
        """Ask about this one, if nobody knows it. That reads a file, so it is done beside the loop."""

        if not self.knows(program):
            name, opens = await asyncio.to_thread(self._ask, program)
            app, answers = _BY_WHAT_IT_OPENS[opens]
            self._learned[program] = _Program(app, name, answers)

    def knows(self, program: str) -> bool:
        """Whether nobody has to ask any more. What the estimate has sorted is neither a browser nor
        an editor."""

        return not program or self._find(program) is not None or role_of_program(program) != "work"

    def what_is(self, program: str) -> App:
        found = self._find(program)
        return "other" if found is None else found.app

    def name_of(self, program: str) -> str:
        """What a person calls it. Empty if nobody knows it."""

        found = self._find(program)
        return "" if found is None else found.name

    def who_answers(self, program: str) -> tuple[Kind, ...]:
        """What the extension in this program says it is, if it has one. Nobody answers for a program
        that is neither a browser nor an editor."""

        found = self._find(program)
        return () if found is None else found.answers

    def can_be_connected(self, program: str) -> bool:
        """Whoever is told that it is not connected can press something about that."""

        found = self._find(program)
        return found is not None and found.can_be_connected

    def is_for_calls(self, program: str) -> bool:
        """If this one listens to a microphone, somebody talks to others. Many calls are in a
        browser."""

        return self.what_is(program) == "chrome" or any(_is(program, name) for name in _FOR_CALLS)

    def _find(self, program: str) -> _Program | None:
        return next(
            (
                found for table in (_USUAL, self._learned) for name, found in table.items()
                if _is(program, name)
            ),
            None,
        )  # fmt: skip


def _is(program: str, name: str) -> bool:
    """Early versions of a program have the same name with a word more, ``.canary``, and so have its
    helpers."""

    return program == name or program.startswith(f"{name}.")


__all__ = ["App", "KnownPrograms"]
