"""The letters of other languages for browser and editor, cut from the font of the desktop app.

Usage::

    python -m cortex.scripts.cut_voice            # write the files
    python -m cortex.scripts.cut_voice --check    # fail if one of them is out of date

What Cortex says itself is Latin, and ``voice.woff2`` has the letters for that. A goal or
the name of a project is in the language of whoever writes it. ``letters.css`` says which
letters are in which file, for the browser, which loads a file only when one of them is on
the page, and for this script. The files have one weight, that of a title: nothing that
somebody has written is ever drawn bolder.
"""

from __future__ import annotations

import argparse
import io
import logging
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

from cortex.scripts.sync_design import SOURCE

ROOT = Path(__file__).resolve().parents[2]
FONT = ROOT / "cortex" / "assets" / "fonts" / "YsabeauOffice[wght].ttf"
KIT = ROOT / "cortex" / "apps" / "shared" / "src" / "ui"
SHEET = KIT / "letters.css"

FACE = re.compile(r'url\("\./(fonts/[\w-]+\.woff)"\)[^}]*unicode-range:\s*([^;]+);')


def wanted(sheet: str) -> Iterator[tuple[str, set[int]]]:
    """Each file that the style sheet names, and the letters it says are in it."""

    for name, ranges in FACE.findall(sheet):
        letters: set[int] = set()
        for first, last in re.findall(r"U\+([0-9A-F]+)(?:-([0-9A-F]+))?", ranges):
            letters.update(range(int(first, 16), int(last or first, 16) + 1))
        yield name, letters


def cut(letters: set[int]) -> bytes:
    """A font with those of the letters that the whole one has."""

    logging.getLogger("fontTools").setLevel(logging.ERROR)
    weight = yaml.safe_load(SOURCE.read_text())["type"]["roles"]["title"]["weight"]
    font = instancer.instantiateVariableFont(TTFont(FONT, recalcTimestamp=False), {"wght": weight})
    cutter = subset.Subsetter(subset.Options(hinting=False, notdef_outline=False))
    cutter.populate(unicodes=letters)
    cutter.subset(font)
    font.flavor = "woff"
    packed = io.BytesIO()
    font.save(packed)
    return packed.getvalue()


def tables(packed: bytes) -> Mapping[str, Any]:
    """What is in a font, however it was packed: that differs from one zlib to the next."""

    font = TTFont(io.BytesIO(packed))
    return {tag: font.reader[tag] for tag in font.reader.keys()}


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--check", action="store_true", help="write nothing")
    check = parser.parse_args(arguments).check
    wrong = 0
    for name, letters in wanted(SHEET.read_text()):
        path, new = KIT / name, cut(letters)
        if path.is_file() and tables(path.read_bytes()) == tables(new):
            continue
        if check:
            print(f"{path.relative_to(ROOT)} is out of date", file=sys.stderr)
            wrong += 1
        else:
            path.write_bytes(new)
            print(f"{path.relative_to(ROOT)}: {len(new)} bytes")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
