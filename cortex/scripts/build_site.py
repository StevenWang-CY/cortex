"""Build the website from ``site/`` and from what Cortex itself is made of.

Usage::

    python -m cortex.scripts.build_site             # writes dist/site
    python -m cortex.scripts.build_site --out DIR

The page shows the parts of the app, not pictures of them: the same tokens, type,
suggestion and timetable, with the same words from ``contracts/views.json``. The
recording and the list of planted mistakes come from the simulator. The result is
one page, one style sheet, one small script, one font.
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
from typing import Literal

from cortex.libs.design.timetable import SWELL, Frame
from cortex.libs.schemas.views import DayView, PickUp, Quieted, Timetable
from cortex.scripts.generate_view_contracts import (
    BOOK,
    CALENDAR,
    DEPTH,
    FRAMES,
    ORDINARY,
    PAST,
    STORY,
    STUDIO,
    at,
    readings,
    stays,
)
from cortex.scripts.pictures.day import drawing
from cortex.scripts.pictures.drawing import on_a_page, page_style
from cortex.scripts.pictures.ink import inks
from cortex.scripts.pictures.protocol import the_lid
from cortex.services.presentation.day import compose_day
from cortex.services.presentation.facts import Begin, Stretch
from cortex.services.presentation.suggestion import State, Story, tell
from cortex.services.presentation.words import duration, number, sentence
from cortex.tests.simulation.mistakes import FOUND_BY_A_SCENE, FOUND_BY_LUCK

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
KIT = ROOT / "cortex" / "apps" / "shared" / "src" / "ui"
REPOSITORY = "https://github.com/StevenWang-CY/cortex"

PLANTED = (*FOUND_BY_LUCK, *FOUND_BY_A_SCENE)
TELLING = (
    "the relay says yes to two at once",
    "time asleep is not counted",
    "it speaks first and writes it down afterwards",
    "a resume lifts every pause, seen or not",
    "one wrong clock is enough to throw things away",
    "what is forgotten is hidden, not erased",
    "a lost Mac can go on writing",
    "a backup keeps what was forgotten since",
)
"""Those that say something to whoever has never thought about any of this."""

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
    readings=readings([*DEPTH, (at(16, 0), 0.6), (at(16, 40), 0.7), (at(17, 39), 0.5)]),
    pieces=(Stretch(at(9, 14), at(10, 8)), Stretch(at(14, 20), at(15, 34))),
    begin=Begin("file", "parser.py, line 88"),
)
"""The day the page tells. Its hours stand in ``page.html`` as well."""

THERE = replace(
    DAY,
    now=at(11, 19), macs=(replace(BOOK, here=False), replace(STUDIO, here=True)),
    stays=[replace(stay, end=min(stay.end, at(11, 19))) for stay in DAY.stays if stay.start < at(11, 19)],
    marks=[], goal_since=at(8, 41), pieces=DAY.pieces[:1],
    pick_up=(
        PickUp(id="file", title="test_parser.py, line 212", detail="MacBook Pro"), *ORDINARY.pick_up[1:],
    ),
)  # fmt: skip
"""The same day, for whoever has just sat down at the Mac Studio."""

Pages = Mapping[str, tuple[Frame, Literal["page", "window"], int]]
"""What is drawn for which pages, and how large the names in it are. ``to-500`` is for pages of up to so
many pixels, as ``site.css`` has it, from the narrowest on, and the last one is for all that are wider."""

LYING_DOWN: Pages = {
    "to-500": (Frame(width=390, top=46.5, gap=46, left=18, right=18), "window", 14),
    "to-800": (Frame(width=600, top=54.5, gap=60, left=24, right=24), "page", 14),
    "to-1180": (Frame(width=900, top=58.5, gap=74, left=36, right=36), "page", 14),
    "": (Frame(width=1440, top=62.5, gap=92, left=56, right=56), "page", 14),
}
IN_THE_WINDOW: Pages = {
    "to-500": (Frame(width=286, top=46.5, gap=46, left=18, right=18), "window", 13),
    "": (FRAMES["window"], "window", 14),
}


def drawn(table: Timetable, pages: Pages) -> str:
    """One day, drawn for each width by itself: a drawing that is only made smaller takes its letters
    with it. Whoever listens hears it once."""

    pictures = []
    for name, (frame, of, size) in pages.items():
        height, parts = drawing(table, frame, size=size, of=of)
        kind = f"day {name}".rstrip()
        pictures.append(f'<svg class="{kind}" viewBox="0 0 {frame.width:g} {height:g}">{parts}</svg>')
    return f'<div class="drawn" role="img" aria-label="{escape(table.spoken)}">{"".join(pictures)}</div>'


def window() -> str:
    """The app as it stands there then."""

    view = compose_day(THERE, CALENDAR, rev=1)
    rows = "".join(
        f'<li><div class="line"><strong>{escape(row.title)}</strong>'
        f"<span>{escape(row.detail)}</span></div></li>"
        for row in view.pick_up
    )
    return (
        '<article class="app" aria-label="The window of Cortex">'
        f'<div class="head"><span class="brand">{MARK}<span>Cortex</span></span>'
        '<span class="places"><strong>Today</strong> <span>Days</span> <span>Settings</span></span></div>'
        f'<h3 class="title">{escape(view.title)}</h3><p class="under">{escape(view.detail)}</p>'
        f"{drawn(view.table, IN_THE_WINDOW)}"
        '<div class="over"><h4 class="aside">Pick up</h4> <span class="press">Continue here</span></div>'
        f'<ul class="rows">{rows}</ul>'
        '<div class="bar"><span class="press">Pause</span><span class="press far">End the day</span></div>'
        "</article>"
    )


def slip() -> str:
    """The suggestion as the app shows it, and the documents for every press."""

    now, agreed = at(15, 28), replace(STORY, agreed=True, ends=at(15, 33))
    stories = {
        "proposed": STORY,
        "working": _with(agreed, "working"),
        "done": _with(agreed, "done"),
        "taking back": replace(_with(agreed, "done"), taking_back=True),
        "undone": _with(agreed, "undone"),
    }
    told = {phase: tell(story, now, CALENDAR, rev=1).model_dump() for phase, story in stories.items()}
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
            "steps": [{key: step[key] for key in ("text", "where", "state")} for step in document["steps"]],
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


def _with(story: Story, state: State) -> Story:
    return replace(story, steps=tuple(replace(step, state=state) for step in story.steps))


def recording(plate: Literal["mistake", "right"], told: str) -> str:
    """What the code did. On a narrow page the lid is closed when it begins: the words above it tell what was before."""

    whole = the_lid(plate == "mistake")
    pictures = on_a_page(whole.later(60), "recording to-640", wide=354) + on_a_page(whole, "recording")
    away = "" if plate == "mistake" else ' class="away"'
    return f'<div data-plate="{plate}"{away} role="img" aria-label="{escape(told)}">{pictures}</div>'


def _told() -> Timetable:
    return compose_day(DAY, CALENDAR, rev=1).table


def _ended() -> DayView:
    """The same day, once it was ended."""

    return compose_day(replace(DAY, quieted=Quieted(kind="day", title="")), CALENDAR, rev=1)


def begin() -> str:
    offered = _ended().begin
    assert offered is not None
    return f'<div class="line"><strong>{escape(offered.title)}</strong><span>{escape(offered.detail)}</span></div>'


def _when(clock: str) -> int:
    hour, minute = clock.split(":")
    return at(int(hour), int(minute))


def line(begin: str, end: str) -> str:
    """One part of the long line down the page, cut out as the app draws it.

    Once around, in hundredths of the widest it can be. Between two stays the outline
    runs along the middle, where it has no width.
    """

    start, close = _when(begin), _when(end)
    outline: list[tuple[float, float]] = []
    for stroke in _told().strokes:
        if stroke.lane and outline and stroke.start <= close:
            # On the way to the other Mac. The page shows the walk itself a little later.
            outline += [(50 / (1 + SWELL), outline[-1][1]), (50 / (1 + SWELL), 100.0)]
            break
        if stroke.lane or stroke.end <= start or stroke.start >= close:
            continue
        weights = stroke.weight or (0, 0)
        apart = (stroke.end - stroke.start) / (len(weights) - 1)
        noted = [(stroke.start + n * apart, float(weight)) for n, weight in enumerate(weights)]
        inside = [
            (moment, _between(noted, moment))
            for moment in sorted({start, close, *(moment for moment, _ in noted)})
            if max(start, stroke.start) <= moment <= min(close, stroke.end)
        ]
        cut = [
            (50 * (1 + SWELL * weight / 100) / (1 + SWELL), 100 * (moment - start) / (close - start))
            for moment, weight in inside
        ]
        outline += [(0.0, cut[0][1]), *cut, (0.0, cut[-1][1])]
    shape = [f"{50 + half:.1f}% {down:.1f}%" for half, down in outline]
    shape += [f"{50 - half:.1f}% {down:.1f}%" for half, down in reversed(outline)]
    return f' style="--line:polygon({",".join(shape)})"'


def _between(noted: Sequence[tuple[float, float]], moment: float) -> float:
    before = max((n for n, (when, _) in enumerate(noted) if when <= moment), default=0)
    (one, weight), (other, then) = noted[before], noted[min(before + 1, len(noted) - 1)]
    return weight if other == one else weight + (then - weight) * (moment - one) / (other - one)


def hard() -> str:
    """What was hard going in the first part of the page."""

    start, close = _when("8:32"), _when("9:40")
    (part,) = _told().underlined
    begins, long = (part.start - start) / (close - start), (part.end - part.start) / (close - start)
    return (
        f'<p class="hard" style="--from:{begins:.3f};--long:{long:.3f}">'
        f"<span>{escape(part.text)}</span></p>"
    )


def day_lying_down() -> str:
    return drawn(_told().model_copy(update={"now": None}), LYING_DOWN)


def _worked() -> int:
    today = [stay for stay in DAY.stays if stay.start >= at(0)]
    return sum(stay.end - stay.start for stay in today)


def mistakes() -> str:
    """A few that explain themselves. The others are one press away."""

    def listed(some: Sequence[str]) -> str:
        said = (sentence(mistake).replace("'", "’") for mistake in some)
        return f'<ol class="planted">{"".join(f"<li>{escape(mistake)}</li>" for mistake in said)}</ol>'

    others = [mistake for mistake in PLANTED if mistake not in TELLING]
    return (
        f'{listed(TELLING)}<details class="others"><summary class="press">'
        f"The other {number(len(others))}</summary>{listed(others)}</details>"
    )


def page() -> str:
    fill: dict[str, Callable[[], str]] = {
        "paper": lambda: inks()["day"]["paper"],
        "paper_dark": lambda: inks()["night"]["paper"],
        "repository": lambda: REPOSITORY,
        "mark": lambda: MARK,
        "window": window,
        "slip": slip,
        "day": day_lying_down,
        "count": lambda: sentence(number(len(PLANTED))).rstrip("."),
        "shown": lambda: sentence(number(len(TELLING))).rstrip("."),
        "mistakes": mistakes,
        "worked": lambda: sentence(duration(_worked())).rstrip("."),
        "longest": lambda: escape(_ended().told[0]),
        "begin": begin,
        "hard": hard,
        "lid_mistake": lambda: recording(
            "mistake", "Mac Studio may speak. The MacBook wakes, believes that it still may, and both speak at once."
        ),
        "lid": lambda: recording("right", "Mac Studio may speak. The MacBook wakes and knows that its time is over."),
    }
    text = (SITE / "page.html").read_text()
    text = re.sub(r"\{\{ line (\S+) (\S+) \}\}", lambda found: line(found[1], found[2]), text)
    return re.sub(r"\{\{ (\w+) \}\}", lambda found: fill[found[1]](), text)


def style() -> str:
    """One style sheet. Following imports one after another would cost round trips."""

    def read(path: Path) -> str:
        return re.sub(
            r'@import "\./(\w+\.css)";\n',
            lambda found: read((SITE if (SITE / found[1]).exists() else KIT) / found[1]),
            path.read_text(),
        )

    kept = read(SITE / "site.css").replace("./fonts/voice.woff2", "voice.woff2")
    return f"{kept}\n{page_style('recording')}\n"


def mark_file() -> str:
    by_day, by_night = inks()["day"]["ink"], inks()["night"]["ink"]
    return MARK.replace(
        "<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1
    ).replace(
        'aria-hidden="true" fill="none" stroke="currentColor">',
        f'fill="none"><style>path{{stroke:{by_day}}}'
        f"@media(prefers-color-scheme:dark){{path{{stroke:{by_night}}}}}</style>",
    )


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "index.html").write_text(page())
    (out / "site.css").write_text(style())
    shutil.copy(SITE / "site.js", out / "site.js")
    shutil.copy(KIT / "fonts" / "voice.woff2", out / "voice.woff2")
    shutil.copy(KIT / "fonts" / "OFL.txt", out / "OFL.txt")
    (out / "mark.svg").write_text(mark_file())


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
