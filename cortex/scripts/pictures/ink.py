"""Colours and letters for pictures that stand on their own.

An SVG in a README can load nothing, and does not know the reader's palette. So
each picture exists by day and by night, and carries the few letters it needs.
"""

from __future__ import annotations

import base64
import functools
import io
import logging
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

import yaml

from cortex.scripts.sync_design import SOURCE, hex_colour

FONT = Path(__file__).resolve().parents[2] / "assets" / "fonts" / "YsabeauOffice[wght].ttf"
SUFFIX = {"day": "", "night": "-dark"}

Inks = Mapping[str, str]


@functools.lru_cache
def inks() -> Mapping[str, Inks]:
    """The colours of ``design.yaml`` as eight-bit values, by day and by night."""

    palettes = yaml.safe_load(SOURCE.read_text())["palette"]
    return {
        time: {name: hex_colour(oklch) for name, oklch in palette.items()}
        for time, palette in palettes.items()
    }


def letters(texts: Iterable[str]) -> str:
    """A font face named ``Voice`` with only the letters in these texts."""

    face = _cut("".join(sorted(set("".join(texts)))))
    return f"@font-face{{font-family:Voice;src:url(data:font/woff;base64,{face})}}"


@functools.lru_cache
def _cut(wanted: str) -> str:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    logging.getLogger("fontTools").setLevel(logging.ERROR)
    font = TTFont(FONT, recalcTimestamp=False)
    font = instancer.instantiateVariableFont(font, {"wght": 500})
    options = subset.Options(
        layout_features=["kern", "liga"], hinting=False, name_IDs=[], notdef_outline=False
    )
    cutter = subset.Subsetter(options)
    cutter.populate(text=wanted)
    cutter.subset(font)
    font.flavor = "woff"
    raw = io.BytesIO()
    font.save(raw)
    return base64.b64encode(raw.getvalue()).decode()


def is_current(path: Path, text: str) -> bool:
    """Whether a file shows this picture. The font in it may be packed differently
    on another computer, and says nothing that the words do not."""

    font = re.compile(r"base64,[^)]*")
    return path.exists() and font.sub("", path.read_text()) == font.sub("", text)
