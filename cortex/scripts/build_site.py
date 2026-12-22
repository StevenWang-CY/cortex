"""Build the website from ``site/`` and from what Cortex itself is made of.

Usage::

    python -m cortex.scripts.build_site             # writes dist/site
    python -m cortex.scripts.build_site --out DIR

The page shows the parts of the app, not pictures of them: the same tokens, type,
suggestion and timetable, with the same words from ``contracts/views.json``. The
recordings come from ``docs/pictures`` and the list of planted mistakes from the
simulator. The result is one page, one style sheet, one small script, one font.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from html import escape
from pathlib import Path
from typing import Any

import yaml

from cortex.libs.design.timetable import Frame, lay_out
from cortex.libs.schemas.views import PickUp, Timetable
from cortex.scripts.generate_view_contracts import BOOK, CALENDAR, ORDINARY, PAST, STUDIO, at, stays
from cortex.scripts.sync_design import SOURCE, hex_colour
from cortex.services.presentation.day import compose_day
from cortex.services.presentation.words import duration, number, sentence
from cortex.tests.simulation.mistakes import FOUND_BY_A_SCENE, FOUND_BY_LUCK

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
KIT = ROOT / "cortex" / "apps" / "shared" / "src" / "ui"
PICTURES = ROOT / "docs" / "pictures"
REPOSITORY = "https://github.com/StevenWang-CY/cortex"

MARK = (
    '<svg viewBox="0 0 20 16" aria-hidden="true" fill="none" stroke="currentColor">'
    '<path d="M1 3.5h18M1 12.5h18" opacity=".45"/>'
    '<path d="M1 3.5h5.5l7 9H19" stroke-width="2.6" stroke-linejoin="round"/></svg>'
)

DAY = replace(
    ORDINARY,
    now=at(17, 41),
    macs=(BOOK, STUDIO),
    stays=[
        *PAST,
        *stays(
            22, ("book", (8, 32), (10, 15)), ("book", (10, 28), (10, 55)),
            ("studio", (11, 18), (12, 42)), ("studio", (13, 0), (13, 35)),
            ("book", (13, 58), (17, 40)),
        ),
    ],
    marks=[("studio", at(11, 58))],
)
"""The day the page tells. Its hours stand in ``page.html`` as well."""

ROWS = (
    PickUp(id="file", title="test_parser.py, line 212", detail="MacBook Pro"),
    *ORDINARY.pick_up[1:],
)


def rows() -> str:
    items = "".join(
        f'<li><div class="line"><strong>{escape(row.title)}</strong>'
        f"<span>{escape(row.detail)}</span></div></li>"
        for row in ROWS
    )
    return f'<ul class="rows">{items}</ul>'


def slip() -> str:
    """The suggestion as the app shows it, and the documents for every press."""

    documents = json.loads((ROOT / "contracts" / "views.json").read_text())["suggestion"]
    told = {phase: documents[phase] for phase in ("proposed", "working", "done", "taking back", "undone")}
    view = told["proposed"]
    stops = "".join(
        f'<li class="proposed"><strong>{escape(step["text"])}</strong><span>{escape(step["where"])}</span></li>'
        for step in view["steps"]
    )
    kept = {
        phase: {
            "title": document["title"],
            "text": document["text"],
            "note": document["note"],
            "main": document["main"] and {key: document["main"][key] for key in ("label", "marked")},
            "steps": [{key: step[key] for key in ("text", "state")} for step in document["steps"]],
        }
        for phase, document in told.items()
    }
    return (
        '<article class="slip paper-slip" aria-label="An example of a suggestion">'
        f'<h3 class="title">{escape(view["title"])}</h3><p class="under">{escape(view["text"])}</p>'
        f'<ol class="stops">{stops}</ol>'
        f'<div class="bar" aria-live="polite"><button type="button" class="press main">{view["main"]["label"]}</button></div>'
        f'</article><script type="application/json" id="phases">{json.dumps(kept).replace("<", "&lt;")}</script>'
    )


def recording(name: str, plate: str, *, away: bool, alt: str) -> str:
    return (
        f'<picture data-plate="{plate}"{" class=away" if away else ""}>'
        f'<source media="(prefers-color-scheme: dark)" srcset="pictures/{name}-dark.svg">'
        f'<img src="pictures/{name}.svg" width="760" height="234" loading="lazy" alt="{escape(alt)}"></picture>'
    )


def timetable(table: Timetable) -> str:
    """The same drawing as ``timetable.tsx`` at the size of a page."""

    frame = Frame(width=1440, top=62, gap=92, left=56, right=56)
    drawing = lay_out(table, frame)
    height = frame.top + frame.gap * (len(drawing.lanes) - 1) + 44
    hours = "".join(f"M{x:g} 24V{height - 8:g}" for x, _ in drawing.ticks)
    labels = "".join(
        f'<text x="{x:g}" y="13" text-anchor="middle">{escape(label)}</text>' for x, label in drawing.ticks
    )
    lanes = "".join(f"M0 {y:g}H{frame.width:g}" for y in drawing.lanes)
    path = "".join("M" + "L".join(f"{x:g} {y:g}" for x, y in line) for line in drawing.lines)
    names = "".join(
        f'<text class="name" x="{frame.width - frame.right:g}" y="{y + 22:g}" text-anchor="end">{escape(lane.label)}</text>'
        for y, lane in zip(drawing.lanes, table.lanes, strict=True)
    )
    rings = "".join(
        f'<circle class="spoke" cx="{x:g}" cy="{y - 25:g}" r="5" stroke-width="2.1"/>' for x, y in drawing.marks
    )
    return (
        f'<svg class="day page" role="img" aria-label="{escape(table.spoken)}" viewBox="0 0 {frame.width:g} {height:g}">'
        f'<path class="hour" d="{hours}"/>{labels}<path class="lane" d="{lanes}"/>{names}'
        f'<path class="stay" d="{path}" stroke-width="8"/>{rings}</svg>'
    )


def _worked() -> int:
    today = [stay for stay in DAY.stays if stay.start >= at(0)]
    return sum(stay.end - stay.start for stay in today)


def mistakes() -> str:
    planted = [*FOUND_BY_LUCK, *FOUND_BY_A_SCENE]
    items = "".join(f"<li>{escape(sentence(mistake))}</li>" for mistake in planted)
    return f'<ol class="planted">{items}</ol>'


def page() -> str:
    palette = yaml.safe_load(SOURCE.read_text())["palette"]
    day = compose_day(DAY, CALENDAR, rev=1)
    fill: dict[str, Callable[[], str]] = {
        "paper": lambda: hex_colour(palette["day"]["paper"]),
        "paper_dark": lambda: hex_colour(palette["night"]["paper"]),
        "repository": lambda: REPOSITORY,
        "mark": lambda: MARK,
        "rows": rows,
        "slip": slip,
        "day": lambda: timetable(day.table),
        "count": lambda: sentence(number(len(FOUND_BY_LUCK) + len(FOUND_BY_A_SCENE))).rstrip("."),
        "mistakes": mistakes,
        "worked": lambda: sentence(duration(_worked())).rstrip("."),
        "lid_mistake": lambda: recording(
            "lid-mistake", "mistake", away=False,
            alt="Mac Studio may speak. The MacBook wakes, believes that it still may, and both speak at once.",
        ),
        "lid": lambda: recording(
            "lid", "right", away=True,
            alt="Mac Studio may speak. The MacBook wakes and knows that its time is over.",
        ),
    }
    text = (SITE / "page.html").read_text()
    return re.sub(r"\{\{ (\w+) \}\}", lambda found: fill[found[1]](), text)


def style() -> str:
    """One style sheet. Following imports one after another would cost round trips."""

    def read(path: Path) -> str:
        return re.sub(
            r'@import "\./(\w+\.css)";\n',
            lambda found: read((SITE if (SITE / found[1]).exists() else KIT) / found[1]),
            path.read_text(),
        )

    return read(SITE / "site.css").replace("./fonts/voice.woff2", "voice.woff2")


def mark_file(colours: Mapping[str, Any]) -> str:
    ink, night = hex_colour(colours["day"]["ink"]), hex_colour(colours["night"]["ink"])
    return MARK.replace(
        "<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1
    ).replace(
        'aria-hidden="true" fill="none" stroke="currentColor">',
        f'fill="none"><style>path{{stroke:{ink}}}@media(prefers-color-scheme:dark){{path{{stroke:{night}}}}}</style>',
    )


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    (out / "pictures").mkdir(parents=True)
    (out / "index.html").write_text(page())
    (out / "site.css").write_text(style())
    shutil.copy(SITE / "site.js", out / "site.js")
    shutil.copy(KIT / "fonts" / "voice.woff2", out / "voice.woff2")
    shutil.copy(KIT / "fonts" / "OFL.txt", out / "OFL.txt")
    (out / "mark.svg").write_text(mark_file(yaml.safe_load(SOURCE.read_text())["palette"]))
    for name in ("lid", "lid-dark", "lid-mistake", "lid-mistake-dark"):
        shutil.copy(PICTURES / f"{name}.svg", out / "pictures" / f"{name}.svg")


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "site")
    out = parser.parse_args(arguments).out
    build(out)
    total = sum(file.stat().st_size for file in out.rglob("*") if file.is_file())
    print(f"{out}: {total / 1024:.0f} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
