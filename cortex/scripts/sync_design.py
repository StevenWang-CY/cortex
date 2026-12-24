"""Write the design tokens for each surface from ``cortex/libs/design/design.yaml``.

Usage::

    python -m cortex.scripts.sync_design           # write
    python -m cortex.scripts.sync_design --check   # fail if a file is out of date

Colours are written in OKLCH and converted here, so that Qt and the browsers
get the very same eight-bit values instead of each rounding in its own way.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

CORTEX = Path(__file__).resolve().parents[1]
SOURCE = CORTEX / "libs" / "design" / "design.yaml"
CSS = CORTEX / "apps" / "shared" / "src" / "ui" / "tokens.css"
QT = CORTEX / "apps" / "desktop_shell" / "theme" / "tokens.py"

_NOTE = "Written by `python -m cortex.scripts.sync_design` from cortex/libs/design/design.yaml."


def srgb(lightness: float, chroma: float, hue: float) -> tuple[int, int, int]:
    """OKLCH to eight-bit sRGB (Ottosson, 2020). Refuses colours a screen cannot show."""

    a = chroma * math.cos(math.radians(hue))
    b = chroma * math.sin(math.radians(hue))
    light = lightness / 100
    long = (light + 0.3963377774 * a + 0.2158037573 * b) ** 3
    medium = (light - 0.1055613458 * a - 0.0638541728 * b) ** 3
    short = (light - 0.0894841775 * a - 1.2914855480 * b) ** 3
    linear = (
        4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short,
        -1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short,
        -0.0041960863 * long - 0.7034186147 * medium + 1.7076147010 * short,
    )
    if any(not -0.002 <= part <= 1.002 for part in linear):
        raise ValueError(f"oklch({lightness}% {chroma} {hue}) lies outside sRGB")
    red, green, blue = (round(255 * _gamma(min(1.0, max(0.0, part)))) for part in linear)
    return red, green, blue


def _gamma(part: float) -> float:
    return 12.92 * part if part <= 0.0031308 else 1.055 * part ** (1 / 2.4) - 0.055


def hex_colour(oklch: Sequence[float]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*srgb(*oklch))


def with_contrast(design: Mapping[str, Any], kind: str) -> dict[str, Sequence[float]]:
    """The colours that are others for whoever has asked the system for more contrast."""

    return {name: design["palette"][kind][its] for name, its in design["contrast"].items()}


def emit_css(design: Mapping[str, Any]) -> str:
    day, night = design["palette"]["day"], design["palette"]["night"]
    voice = design["type"]["voice"]
    lines = [f"/* {_NOTE} */", ":root {", "  color-scheme: light dark;", *_colours(day)]
    lines += [
        "",
        f'  --voice: "{voice}", "Voice Han", Optima, sans-serif;',
        "  --ui: -apple-system, BlinkMacSystemFont, system-ui, sans-serif;",
        f'  --mono: {design["type"]["mono"]}, ui-monospace, monospace;',
        "",
    ]
    for name, role in design["type"]["roles"].items():
        lines.append(
            f"  --{name}: {role['weight']} {role['size']}px/{role['line']}px var(--{role['face']});"
        )
        if role["track"]:
            lines.append(f"  --{name}-track: {role['track']}em;")
    lines.append("")
    lines += [f"  --{_dash(name)}: {size}px;" for name, size in design["space"].items()]
    lines += [f"  --{_dash(name)}: {size}px;" for name, size in design["shape"].items()]
    lines.append("")
    motion = design["motion"]
    lines += [f"  --{name}: {motion[name]}ms;" for name in ("settle", "leave", "draw")]
    lines.append(f"  --ease: cubic-bezier({', '.join(str(part) for part in motion['ease'])});")
    lines += ["}", ""]
    for asked, colours in (
        ("(prefers-color-scheme: dark)", night),
        ("(prefers-contrast: more)", with_contrast(design, "day")),
        ("(prefers-contrast: more) and (prefers-color-scheme: dark)", with_contrast(design, "night")),
    ):
        lines += [f"@media {asked} {{", "  :root {", *(f"  {line}" for line in _colours(colours)), "  }", "}", ""]
    return "\n".join(lines)


def _colours(palette: Mapping[str, Sequence[float]]) -> list[str]:
    return [f"  --{_dash(name)}: {hex_colour(value)};" for name, value in palette.items()]


def _dash(name: str) -> str:
    return name.replace("_", "-")


def emit_qt(design: Mapping[str, Any]) -> str:
    lines = [f'"""{_NOTE}"""', "", "from __future__ import annotations", "", "from typing import Final", ""]
    for kind, palette in design["palette"].items():
        lines.append(f"{kind.upper()}: Final[dict[str, str]] = {{")
        lines += [f'    "{name}": "{hex_colour(value)}",' for name, value in palette.items()]
        lines += ["}", ""]
    lines += ["# With more contrast, what is drawn in the one is drawn in the other."]
    lines.append("CONTRAST: Final[dict[str, str]] = {")
    lines += [f'    "{name}": "{its}",' for name, its in design["contrast"].items()]
    lines += ["}", ""]
    lines += [f'VOICE: Final = "{design["type"]["voice"]}"', f'MONO: Final = "{design["type"]["mono"]}"', ""]
    lines += ["# role: (face, size in px, line height in px, weight, letter spacing in em)"]
    lines.append("TYPE: Final[dict[str, tuple[str, int, int, int, float]]] = {")
    for name, role in design["type"]["roles"].items():
        row = f'"{role["face"]}", {role["size"]}, {role["line"]}, {role["weight"]}, {float(role["track"])}'
        lines.append(f'    "{name}": ({row}),')
    lines += ["}", ""]
    for group in ("space", "shape"):
        lines += [f"{name.upper()}: Final = {size}" for name, size in design[group].items()]
        lines.append("")
    motion = design["motion"]
    lines += [f"{name.upper()}_MS: Final = {motion[name]}" for name in ("settle", "leave", "draw")]
    ease = ", ".join(str(float(part)) for part in motion["ease"])
    lines += [f"EASE: Final = ({ease})", ""]
    return "\n".join(lines)


def outputs() -> dict[Path, str]:
    design = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    return {CSS: emit_css(design), QT: emit_qt(design)}


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="fail if a file is out of date")
    check = parser.parse_args(arguments).check
    stale = 0
    for path, text in outputs().items():
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(f"{path.relative_to(CORTEX.parent)} is out of date", file=sys.stderr)
                stale = 1
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path.relative_to(CORTEX.parent)}")
    if stale:
        print("run: python -m cortex.scripts.sync_design", file=sys.stderr)
    return stale


if __name__ == "__main__":
    sys.exit(main())
