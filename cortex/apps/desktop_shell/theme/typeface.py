"""Two faces: Ysabeau Office speaks, the system's own face works.

Every size is in pixels. A size in points means something else on a screen that
is not a Mac's, and beside a style sheet, which counts in pixels.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Final, Literal

from PySide6.QtGui import QFont, QFontMetricsF

from cortex.apps.desktop_shell.theme import tokens

Role = Literal["lead", "title", "head", "row", "label", "hour", "body", "small", "press"]

HAN_SIZE: Final = 0.92
"""Chinese and Japanese fill their square, so they are set a little smaller."""

_WEIGHT: Final = QFont.Tag.fromString("wght")
_SYSTEM: Final = (
    [".AppleSystemUIFont"] if sys.platform == "darwin" else ["Inter", "Segoe UI", "sans-serif"]
)


@dataclass(frozen=True, slots=True)
class Face:
    """One way to set words. Size and line height in pixels, letter spacing in em."""

    kind: str
    """"voice", "ui" or "mono"."""
    size: int
    line: int
    weight: int = 400
    track: float = 0.0

    @property
    def font(self) -> QFont:
        """One of your own: what you change about it changes nobody else's words."""

        return QFont(_font(self))

    @property
    def baseline(self) -> int:
        """How far below the top of its line the letters stand, as in a browser."""

        metrics = QFontMetricsF(self.font)
        above, below = round(metrics.ascent()), round(metrics.descent())
        return above + (self.line - above - below) // 2


ROLES: Final[dict[str, Face]] = {name: Face(*values) for name, values in tokens.TYPE.items()}


def face(role: Role) -> Face:
    return ROLES[role]


def for_typing(face: Face) -> QFont:
    """The same face for a text field, which Qt draws itself.

    There macOS thickens small letters (see ``ui/typeset.py``), so they start out
    thinner by as much. Measured: 325 drawn by macOS has the ink of 500.
    """

    if sys.platform != "darwin":
        return face.font
    return replace(face, weight=face.weight - (175 if face.kind == "voice" else 100)).font


def han(beside: Face, *, typing: bool = False) -> QFont:
    """The system's Chinese and Japanese, to stand among words in the voice.

    For a text field it is thinner, as in :func:`for_typing`.
    """

    font = QFont()
    font.setFamilies(["PingFang SC", *_SYSTEM])
    font.setPixelSize(round(beside.size * HAN_SIZE))
    if typing and sys.platform == "darwin":
        font.setWeight(QFont.Weight.Light)
    return font


@lru_cache(maxsize=64)
def _font(face: Face) -> QFont:
    font = QFont()
    font.setPixelSize(face.size)
    if face.kind == "voice":
        font.setFamilies([tokens.VOICE, "PingFang SC", *_SYSTEM])
        # The file holds every weight; Qt by itself would pick one of nine.
        font.setVariableAxis(_WEIGHT, face.weight)
    else:
        font.setFamilies([tokens.MONO, "monospace"] if face.kind == "mono" else _SYSTEM)
        font.setWeight(QFont.Weight(face.weight))
    if face.track:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, face.track * face.size)
    return font
