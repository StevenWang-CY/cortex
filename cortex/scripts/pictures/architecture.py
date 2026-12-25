"""Which programs there are, and who talks to whom."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from html import escape
from typing import Final

from cortex.libs.config.ports import HTTP_API_PORT, WEBSOCKET_PORT
from cortex.scripts.pictures.ink import SUFFIX, inks, letters

WIDTH, HEIGHT = 760, 298
LEFT, RIGHT = 14, 746
EDGE: Final = 568
"""Here this Mac ends."""
TOP, HOST, RELAY, CORTEX = 56, 142, 142, 240


@dataclass(frozen=True, slots=True)
class Program:
    """A line, and beside it its name and what there is to say about it. The words stand on the
    side where nobody passes."""

    name: str
    about: str
    begins: float
    ends: float
    level: float
    below: bool = False
    ours: bool = False

    def lines(self) -> Iterator[tuple[str, str, float]]:
        """Of which kind each is, what it says, and how far down."""

        yield "name", self.name, self.level + (28 if self.below else -31)
        yield "about", self.about, self.level + (47 if self.below else -12)


@dataclass(frozen=True, slots=True)
class Way:
    """Two of them talk to each other. ``says`` stands to the right of the stroke, around ``at``."""

    begins: tuple[float, float]
    ends: tuple[float, float]
    says: tuple[str, ...] = ()
    at: float = 0


PROGRAMS: Final = (
    Program("Chrome or Edge", "an extension: worker, new tab, popup", LEFT, 306, TOP),
    Program("VS Code", "an extension in each window", 346, 540, TOP),
    Program("Cortex", "one process: the window in the main thread, the daemon in one of its own",
            LEFT, 540, CORTEX, below=True, ours=True),
    Program("Your other Mac", "with Cortex on it", 624, RIGHT, TOP),
    Program("Your relay", "can read nothing", 624, RIGHT, RELAY, below=True),
    Program("Claude", "if you want it", 624, RIGHT, CORTEX, below=True),
)  # fmt: skip
WAYS: Final = (
    Way((34, TOP), (34, CORTEX), ("CortexNativeHost,", "to start Cortex", "and to get the key"), 148),
    Way((206, TOP), (206, CORTEX), (f"WebSocket {WEBSOCKET_PORT}", f"HTTP {HTTP_API_PORT}, to quit"), 148),
    Way((366, TOP), (366, CORTEX), (f"WebSocket {WEBSOCKET_PORT}",), 148),
    Way((540, CORTEX), (624, RELAY)),
    Way((720, RELAY), (720, TOP)),
    Way((540, CORTEX), (624, CORTEX)),
)
TOLD: Final = (
    "The extension in the browser and the one in each window of VS Code talk to Cortex over a"
    " WebSocket on this Mac. The browser also starts Cortex, through a small program called"
    " CortexNativeHost. Cortex is one process, with the window and the daemon in it. Outside this Mac"
    " it talks to your relay, which passes sealed letters on to your other Mac, and to Claude."
)
"""The same in words, for those who listen."""

FORM: Final = (
    "text{font:500 14px Voice,Optima,sans-serif}.name{font-size:17px}path{fill:none}"
    ".here{text-anchor:end}.edge{stroke-dasharray:1 5}.ours{stroke-width:7}.way{stroke-width:1.1}"
)
_INKS: Final[Mapping[str, tuple[str, str]]] = {
    "name": ("fill", "ink"), "about": ("fill", "ink_2"), "end": ("fill", "ink_3"),
    "way": ("stroke", "ink_3"), "lane": ("stroke", "lane"), "edge": ("stroke", "ink_3"),
    "ours": ("stroke", "ink"),
}  # fmt: skip


def _words() -> Iterator[tuple[str, str, float, float]]:
    """Of which kind each line is, what it says, and where it begins."""

    for program in PROGRAMS:
        for kind, text, y in program.lines():
            yield kind, text, program.begins, y
    for way in WAYS:
        for place, text in enumerate(way.says):
            yield "about", text, way.begins[0] + 11, way.at + 19 * (place - (len(way.says) - 1) / 2)
    yield "about here", "this Mac", EDGE - 11, CORTEX + 47


def _strokes() -> Iterator[str]:
    yield f'<path class="edge" d="M{EDGE} 6V{HEIGHT - 2}"/>'
    for way in WAYS:
        (x, y), (to, down) = way.begins, way.ends
        yield f'<path class="way" d="M{x:g} {y:g}L{to:g} {down:g}"/>'
        yield from (f'<circle class="end" cx="{at:g}" cy="{level:g}" r="2.4"/>'
                    for at, level in (way.begins, way.ends))  # fmt: skip
    for program in PROGRAMS:
        kind = "ours" if program.ours else "lane"
        yield f'<path class="{kind}" d="M{program.begins:g} {program.level:g}H{program.ends:g}"/>'


def pictures() -> dict[str, str]:
    words = list(_words())
    drawn = "".join(_strokes()) + "".join(
        f'<text class="{kind}" x="{x:g}" y="{y:g}">{escape(text)}</text>' for kind, text, x, y in words
    )
    files = {}
    for time, ink in inks().items():
        colours = "".join(f".{part}{{{how}:{ink[name]}}}" for part, (how, name) in _INKS.items())
        files[f"architecture{SUFFIX[time]}.svg"] = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}"'
            f' width="{WIDTH}" height="{HEIGHT}" role="img" aria-labelledby="title told">'
            f'<title id="title">The programs, and who talks to whom</title>'
            f'<desc id="told">{escape(TOLD)}</desc>'
            f"<style>{letters(text for _, text, _, _ in words)}{FORM}{colours}</style>{drawn}</svg>\n"
        )
    return files
