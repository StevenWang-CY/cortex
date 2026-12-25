"""What the desktop gallery shows: every part and every window, in every state.

Each module here has a function ``scenes`` that yields its own. The gallery and its
tests find the modules by themselves, so a new window only brings a module.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QLayout, QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.now import Away, Kind, Trouble, away

LONG = (
    "Rewrite the section on failure models so that a reader who has never seen a fencing token"
    " understands why it is needed"
)
CHINESE = "把分布式系统那一章写完"
_WHAT: Final[dict[Kind, str]] = {
    "stopped": "11:31", "taken": "port 9472", "rights": "~/Library/Application Support/Cortex",
}

_CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "views.json"


@dataclass(frozen=True, slots=True)
class Scene:
    """One picture."""

    name: str
    build: Callable[[], QWidget]
    view: bool = False
    """It is what a person sees at one time: one highlight and one main button at the most.
    A board that shows all kinds of a part beside one another is not."""
    foreign: bool = False
    """Something in it is drawn by Qt or macOS, in colours of its own: a control, a text
    cursor, an emoji."""

    def show(self) -> QWidget:
        """As somebody sees it who looks for a while: a button that waits for an answer says so."""

        window = self.build()
        window.show()
        for button in window.findChildren(Button):
            button.notice()
        return window


@lru_cache(maxsize=1)
def _contract() -> dict[str, dict[str, Any]]:
    kept: dict[str, dict[str, Any]] = json.loads(_CONTRACT.read_text(encoding="utf-8"))
    return kept


def documents(kind: str) -> dict[str, Any]:
    """Every state of one kind of document that a surface has to draw, by its name."""

    return _contract()[kind]


def after(kind: Kind) -> Away:
    """What every page is told about this trouble."""

    told = away("starting" if kind == "slow" else "stopped", Trouble(kind, _WHAT.get(kind, "")))
    assert told is not None
    return told


STOPPED: Final = after("stopped")


class _Board(AppWindow):
    """As high as what is on it, whatever the screen has."""

    def _room(self) -> QRect:
        return QRect(0, 0, 10_000, 10_000)


def board(*parts: QWidget | QLayout, width: int = 400, gap: int = 16, side: int = 24) -> AppWindow:
    """Parts below one another, in a window that is as high as they are."""

    window = _Board("Gallery", (width, 100))
    column = Column(window, side=side, top=20, bottom=20)
    for index, part in enumerate(parts):
        column.put(part, gap if index else 0)
    window.set_size((width, column.heightForWidth(width)))
    return window
