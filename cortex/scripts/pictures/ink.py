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
from typing import Any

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


def width(words: str, size: float) -> float:
    """How long these words are in the same letters. What some of them do to their neighbours is left
    out: it is less than a pixel for a name."""

    names, letters, em = _measures()
    return sum(letters[names[ord(letter)]][0] for letter in words) * size / em


@functools.lru_cache
def _measures() -> tuple[Mapping[int, str], Mapping[str, tuple[int, int]], int]:
    font = _voice()
    return font.getBestCmap(), font["hmtx"].metrics, font["head"].unitsPerEm


def _voice() -> Any:
    """The font, at the weight of a label."""

    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    logging.getLogger("fontTools").setLevel(logging.ERROR)
    return instancer.instantiateVariableFont(TTFont(FONT, recalcTimestamp=False), {"wght": 500})


@functools.lru_cache
def _cut(wanted: str) -> str:
    from fontTools import subset

    font = _voice()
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
