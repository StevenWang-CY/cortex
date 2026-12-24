"""Written by `python -m cortex.scripts.sync_design` from cortex/libs/design/design.yaml."""

from __future__ import annotations

from typing import Final

DAY: Final[dict[str, str]] = {
    "paper": "#EFF5F1",
    "sheet": "#F9FCFA",
    "ink": "#132921",
    "ink_2": "#475750",
    "ink_3": "#5D6964",
    "lane": "#838E88",
    "rule": "#CCD5D0",
    "rule_2": "#DEE5E1",
    "mark": "#F6E847",
    "on_mark": "#132921",
    "stop": "#BA2E17",
}

NIGHT: Final[dict[str, str]] = {
    "paper": "#0F1A16",
    "sheet": "#18231F",
    "ink": "#E4EAE2",
    "ink_2": "#AEB7AF",
    "ink_3": "#919B94",
    "lane": "#646F68",
    "rule": "#323E38",
    "rule_2": "#242E29",
    "mark": "#F6E847",
    "on_mark": "#132921",
    "stop": "#F47D67",
}

# With more contrast, what is drawn in the one is drawn in the other.
CONTRAST: Final[dict[str, str]] = {
    "rule": "lane",
    "rule_2": "rule",
    "ink_3": "ink_2",
}

VOICE: Final = "Ysabeau Office"
MONO: Final = "Menlo"

# role: (face, size in px, line height in px, weight, letter spacing in em)
TYPE: Final[dict[str, tuple[str, int, int, int, float]]] = {
    "lead": ("voice", 33, 35, 480, -0.014),
    "title": ("voice", 24, 28, 490, -0.008),
    "head": ("voice", 19, 24, 500, -0.004),
    "row": ("voice", 16, 21, 500, 0.0),
    "label": ("voice", 14, 18, 500, 0.0),
    "hour": ("voice", 13, 16, 500, 0.0),
    "body": ("ui", 13, 19, 400, 0.0),
    "small": ("ui", 12, 17, 400, 0.0),
    "press": ("ui", 13, 16, 500, 0.0),
}

HAIR: Final = 4
TIGHT: Final = 8
SNUG: Final = 12
BLOCK: Final = 20
GUTTER: Final = 24
SECTION: Final = 32

BUTTON_HEIGHT: Final = 30
BUTTON_RADIUS: Final = 4
SHEET_RADIUS: Final = 10
MARK_RADIUS: Final = 2

SETTLE_MS: Final = 240
LEAVE_MS: Final = 140
DRAW_MS: Final = 900
EASE: Final = (0.22, 1.0, 0.36, 1.0)
