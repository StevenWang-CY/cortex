"""Write the states every surface must be able to draw.

``contracts/views.json`` holds one document for each state, composed by the same
functions the daemon uses. The galleries of the desktop, the browser and the
editor draw them all, and their tests look at every one. ``contracts/timetable.json``
holds the points of those days' lines at several sizes; the two calculations,
``cortex/libs/design/timetable.py`` and ``geometry.ts``, must both arrive at them.

Usage::

    python -m cortex.scripts.generate_view_contracts            # write
    python -m cortex.scripts.generate_view_contracts --check    # fail if out of date
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from cortex.libs.design.timetable import Frame, lay_out
from cortex.libs.schemas.views import (
    ArrivalView,
    DayView,
    InvitationView,
    PickUp,
    Quieted,
    SuggestionView,
    View,
)
from cortex.services.presentation.day import Facts, MacLane, Stay, compose_day, compose_days
from cortex.services.presentation.macs import LinkFacts, Mac, compose_macs
from cortex.services.presentation.suggestion import Step, Story, tell
from cortex.services.presentation.words import MINUTE_MS, Calendar

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
ZONE = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(ZONE)
FRAMES = {
    "page": Frame(width=1440, top=62, gap=76, left=56, right=56),
    "window": Frame(width=400, top=46, gap=46, left=24, right=24),
    "popup": Frame(width=360, top=18, gap=26, left=20, right=20),
    "small": Frame(width=112, top=6, gap=14),
}

BOOK = MacLane("book", "MacBook Pro", here=True)
STUDIO = MacLane("studio", "Mac Studio")
MINI = MacLane("mini", "Mac mini")


def at(hour: int, minute: int = 0, day: int = 22) -> int:
    return int(datetime(2026, 12, day, hour, minute, tzinfo=ZONE).timestamp() * 1000)


def stays(day: int, *parts: tuple[str, tuple[int, int], tuple[int, int]]) -> list[Stay]:
    return [Stay(mac, at(*start, day), at(*end, day)) for mac, start, end in parts]


# -- days -------------------------------------------------------------------

PAST = [
    *stays(16, ("book", (8, 30), (11, 50)), ("studio", (12, 10), (16, 0))),
    *stays(17, ("studio", (9, 10), (12, 55)), ("studio", (13, 20), (17, 0))),
    *stays(18, ("book", (8, 45), (10, 40)), ("studio", (11, 2), (12, 58)), ("book", (13, 20), (16, 30))),
    *stays(21, ("book", (8, 40), (11, 30)), ("book", (11, 55), (14, 55))),
]
TODAY = stays(
    22, ("book", (8, 32), (10, 15)), ("book", (10, 28), (10, 55)), ("studio", (11, 18), (12, 42)),
    ("studio", (13, 0), (13, 35)), ("book", (13, 58), (15, 27)),
)
ROWS = (
    PickUp(id="file", title="test_parser.py, line 212", detail="Mac Studio"),
    PickUp(
        id="paper", title="Time, Clocks, and the Ordering of Events in a Distributed System",
        detail="page 8 of 24", href="https://lamport.azurewebsites.net/pubs/time-clocks.pdf",
    ),
    PickUp(
        id="talk", title="A practical guide to distributed tracing", detail="29 min left",
        href="https://example.com/tracing",
    ),
)
ORDINARY = Facts(
    now=at(15, 28), macs=(BOOK, replace(STUDIO, away_since=at(14, 2))), stays=[*PAST, *TODAY],
    marks=[("studio", at(11, 58)), ("book", at(14, 40))], goal="finish the failing parser test",
    goal_since=at(14, 8), pick_up=ROWS, continue_from="Mac Studio",
    recent_goals=("finish the failing parser test", "write chapter two", "answer the reviewers"),
)


def days() -> dict[str, DayView]:
    alone = [stay for stay in ORDINARY.stays if stay.mac == "book"]
    late = stays(22, ("book", (15, 27), (16, 50)), ("book", (17, 5), (18, 40)))
    moving = stays(
        22, ("mini", (8, 10), (9, 40)), ("book", (9, 55), (11, 0)), ("studio", (11, 1), (12, 40)),
        ("book", (13, 20), (15, 27)),
    )
    night = [*stays(21, ("book", (21, 30), (23, 59))), *stays(22, ("book", (0, 4), (1, 40)))]
    states = {
        "two Macs": ORDINARY,
        "one Mac": replace(
            ORDINARY, macs=(BOOK,), stays=alone, marks=[("book", at(14, 40))], pick_up=ROWS[1:],
            continue_from=None,
        ),
        "three Macs": replace(
            ORDINARY, macs=(BOOK, STUDIO, replace(MINI, away_since=at(9, 40))),
            stays=[*PAST, *moving], marks=[],
        ),
        "no goal": replace(ORDINARY, goal=""),
        "on a break": replace(ORDINARY, now=at(15, 50)),
        "just begun": replace(ORDINARY, goal_since=at(15, 26)),
        "nothing yet": replace(ORDINARY, macs=(BOOK,), stays=[], marks=[], goal="", pick_up=(), recent_goals=()),
        "the day after": replace(ORDINARY, macs=(BOOK,), stays=[s for s in PAST if s.mac == "book"], marks=[], goal=""),
        "past midnight": replace(ORDINARY, now=at(1, 41), macs=(BOOK,), stays=night, marks=[]),
        "paused": replace(
            ORDINARY,
            quieted=Quieted(
                kind="pause", until=at(16, 32), title="Paused until 16:32",
                detail="From Mac Studio, at 15:20. Nothing is measured or suggested.",
            ),
        ),
        "quiet": replace(
            ORDINARY,
            quieted=Quieted(kind="quiet", until=at(15, 45), title="No suggestions until 15:45"),
        ),
        "day ended": replace(
            ORDINARY, now=at(18, 41), stays=[*PAST, *TODAY, *late],
            quieted=Quieted(kind="day", until=at(4, 0, 23), title="Done for today"),
        ),
        "a long goal": replace(
            ORDINARY,
            goal="Rewrite the section on failure models so that a reader who has never seen a"
            " fencing token understands why it is needed",
        ),
        "a Chinese goal": replace(ORDINARY, goal="把分布式系统那一章写完"),
        "screen shared": replace(ORDINARY, hide_words=True),
    }
    return {name: compose_day(facts, CALENDAR, rev=1) for name, facts in states.items()}


# -- suggestions ------------------------------------------------------------

DOCS = Step("docs", "open", "str.split in the Python docs", "docs.python.org")
FILE = Step("file", "show", "parser.py, line 88", "VS Code")
STORY = Story(
    id="int_example", headline="The same error, nine times in ten minutes",
    summary="TypeError in test_parser.py, line 212. The page you had open yesterday covers it.",
    steps=(DOCS, FILE), reasons=("The same TypeError nine times since 15:12", "You read the page on str.split for eleven minutes yesterday"),
    manifest_sha256="0" * 64, ends=at(15, 33), changed_at=at(15, 28),
)


def suggestions() -> dict[str, SuggestionView]:
    now = at(15, 28)

    def steps(docs: Any, file: Any, trouble: str = "") -> tuple[Step, ...]:
        return replace(DOCS, state=docs), replace(FILE, state=file, trouble=trouble)

    undoable = replace(STORY, agreed=True, ends=now + 4 * MINUTE_MS + 20_000)
    states = {
        "proposed": STORY,
        "one step": replace(STORY, steps=(DOCS,)),
        "cannot act": replace(STORY, obstacle="VS Code isn’t connected"),
        "advice": replace(
            STORY, headline="Three files open, none of them saved",
            summary="A commit now is a place to come back to.", steps=(),
            tips=("Save all three", "Commit with one line"), manifest_sha256=None,
        ),
        "working": replace(undoable, steps=steps("done", "working")),
        "done": replace(undoable, steps=steps("done", "done")),
        "taking back": replace(undoable, steps=steps("done", "undone"), taking_back=True),
        "undone": replace(undoable, steps=steps("undone", "undone")),
        "left in place": replace(undoable, steps=steps("yours", "undone")),
        "nothing changed": replace(undoable, steps=steps("undone", "failed", "VS Code could not find parser.py")),
        "uncertain": replace(undoable, steps=steps("done", "unsure", "VS Code stopped answering")),
        "long": replace(
            STORY,
            headline="You have looked for the same thing in four different places since lunch",
            steps=(
                replace(DOCS, name="Everything you always wanted to know about string methods but were afraid to ask", place="a-very-long-subdomain.documentation.example.org"),
                FILE, replace(FILE, id="other", kind="bring", name="把分布式系统那一章写完", place="example.org"),
            ),
        ),
    }
    return {name: tell(story, now, rev=1) for name, story in states.items()}


# -- the Macs ---------------------------------------------------------------


def macs() -> dict[str, View]:
    now = at(15, 28)
    here = Mac("book", "MacBook Pro", here=True, speaks=True, connected=True)
    away = Mac("studio", "Mac Studio", seen=at(14, 2))
    linked = LinkFacts(now=now, macs=(here, away), relay="relay.example.org", connected=True)
    code = InvitationView(code="K7QM-2XPD-9RTW-4HNB", until=now + 9 * MINUTE_MS)
    states = {
        "alone": LinkFacts(now=now, macs=(here,)),
        "inviting": LinkFacts(now=now, macs=(here,), relay="relay.example.org", invitation=code),
        "somebody at the door": LinkFacts(
            now=now, macs=(here,), relay="relay.example.org", invitation=code,
            arrival=ArrivalView(label="Mac Studio", model="Mac14,13"),
        ),
        "joining": LinkFacts(now=now, macs=(here,), joining=True),
        "linked": linked,
        "both here": replace(linked, macs=(here, replace(away, connected=True))),
        "used elsewhere": replace(
            linked, macs=(replace(here, speaks=False), replace(away, connected=True, speaks=True)),
        ),
        "out of touch": replace(linked, connected=False, unsent=3),
        "out of touch, speaking": replace(linked, connected=False, unsent=1, speaks_apart=True),
        "clock is wrong": replace(linked, trouble=("clock is wrong", "Mac Studio")),
        "a copy": replace(linked, connected=False, trouble=("copied", "")),
    }
    return {name: compose_macs(facts, CALENDAR, rev=1) for name, facts in states.items()}


# -- writing ----------------------------------------------------------------


def views() -> dict[str, Any]:
    listed = {"some days": compose_days(ORDINARY, CALENDAR, limit=4)}
    groups: dict[str, dict[str, Any]] = {
        "day": days(), "days": listed, "suggestion": suggestions(), "macs": macs(),
    }
    return {
        group: {name: view.model_dump(mode="json") for name, view in documents.items()}
        for group, documents in groups.items()
    }


def drawings() -> list[dict[str, Any]]:
    return [
        {
            "day": name, "frame": {"name": size, **asdict(frame)},
            "drawing": asdict(lay_out(view.table, frame)),
        }
        for name, view in days().items()
        for size, frame in FRAMES.items()
        if size in ("page", "small") or name in ("two Macs", "three Macs")
    ]


def outputs() -> dict[Path, str]:
    return {
        CONTRACTS / "views.json": _text(views(), indent=1),
        CONTRACTS / "timetable.json": _text(drawings()),
    }


def _text(value: Any, indent: int | None = None) -> str:
    if indent is None:
        rows = ",\n".join(json.dumps(row, ensure_ascii=False) for row in value)
        return f"[\n{rows}\n]\n"
    return json.dumps(value, ensure_ascii=False, indent=indent) + "\n"


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="fail if a file is out of date")
    check = parser.parse_args(arguments).check
    stale = [
        path for path, text in outputs().items()
        if not path.exists() or path.read_text(encoding="utf-8") != text
    ]
    if check:
        for path in stale:
            print(f"contracts/{path.name} is out of date", file=sys.stderr)
        if stale:
            print("run: python -m cortex.scripts.generate_view_contracts", file=sys.stderr)
        return bool(stale)
    CONTRACTS.mkdir(exist_ok=True)
    for path, text in outputs().items():
        path.write_text(text, encoding="utf-8")
        print(f"wrote contracts/{path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
