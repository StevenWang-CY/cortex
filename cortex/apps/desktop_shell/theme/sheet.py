"""The one style sheet, for the root of every window.

Most parts draw themselves. A sheet is only for what Qt draws: the ground of a
window, text fields, scroll bars and tips. It selects by property, because a rule
for a type would also reach everything derived from it: a label is a frame. It
never names a font; ``typeface`` does that. Check boxes, menus, combo boxes and
fields for numbers and times stay as the system draws them, in the colours of
``palette.for_qt``: a rule for one part of them takes the other parts away.
"""

from __future__ import annotations

from functools import lru_cache

from cortex.apps.desktop_shell.theme.metrics import round_ends
from cortex.apps.desktop_shell.theme.palette import DAY, NIGHT, Kind, css

_HANDLE = 6


@lru_cache(maxsize=2)
def sheet(kind: Kind) -> str:
    colours = NIGHT if kind == "night" else DAY
    side = 2
    return f"""
QLineEdit[bare="true"] {{
    background: transparent;
    border: 0;
    padding: 0;
    color: {css(colours.ink)};
    placeholder-text-color: {css(colours.ink_3)};
}}
QLineEdit[bare="true"]:disabled {{ color: {css(colours.ink_3)}; }}
QGroupBox[bare="true"] {{ background: transparent; border: 0; margin: 0; padding: 0; }}
QScrollBar[thin="true"] {{ background: transparent; border: 0; margin: 0; width: {_HANDLE + 2 * side}px; }}
QScrollBar[thin="true"]::handle:vertical {{
    background: {css(colours.rule)};
    border-radius: {round_ends(_HANDLE)}px;
    margin: {side}px;
    min-height: 36px;
}}
QScrollBar[thin="true"]::handle:vertical:hover {{ background: {css(colours.lane)}; }}
QScrollBar[thin="true"]::add-line, QScrollBar[thin="true"]::sub-line {{ height: 0; width: 0; }}
QScrollBar[thin="true"]::add-page, QScrollBar[thin="true"]::sub-page {{ background: transparent; }}
QToolTip {{
    background: {css(colours.sheet)};
    border: 1px solid {css(colours.rule)};
    color: {css(colours.ink)};
    padding: 3px 5px;
}}
"""
