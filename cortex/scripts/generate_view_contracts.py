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
import math
import sys
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from cortex.libs.design.timetable import Frame, lay_out
from cortex.libs.schemas.views import (
    CameraView,
    DayView,
    FocusView,
    InvitationView,
    PickUp,
    QuestionView,
    Quieted,
    SpokenView,
    SuggestionView,
    View,
)
from cortex.scripts.request_contracts import first_lines, requests, went
from cortex.services.presentation.breaks import tell_break
from cortex.services.presentation.camera import CameraFacts, Look, compose_camera
from cortex.services.presentation.day import compose_day, compose_days
from cortex.services.presentation.facts import Begin, Facts, MacLane, Reading, Stay, Stretch
from cortex.services.presentation.focus import FocusFacts, TaughtFacts, compose_focus
from cortex.services.presentation.macs import (
    LinkFacts,
    Mac,
    compose_macs,
    tell_arrival,
    tell_changed,
)
from cortex.services.presentation.seen_day import SeenFacts
from cortex.services.presentation.spoken import Silent, Spoken, tell_spoken
from cortex.services.presentation.suggestion import Step, Story, nothing_opened, tell
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar
from cortex.services.watching.question import ask

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
ZONE = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(ZONE)
FRAMES = {
    "page": Frame(width=1440, top=62.5, gap=76, left=56, right=56, stroke=5.4, under=8.2),
    "window": Frame(width=400, top=46.5, gap=46, left=24, right=24, stroke=3.6, under=6.3),
    "popup": Frame(width=360, top=42.5, gap=26, left=20, right=20, stroke=3.1, under=5.4),
    "small": Frame(width=112, top=6.5, gap=14, stroke=1.9),
}
"""The sizes of ``timetable.tsx`` and of the desktop. Their tests look here."""
LONG = {
    "MacBook Pro": 78.2, "Mac Studio": 67.1, "Mac mini": 54.5, "this Mac": 50.5, "another Mac": 74.3,
}
"""How long the names of these Macs are before their lines, in pixels. A browser and Qt measure that
themselves, and their tests look here, too."""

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
DEPTH = (
    # From when on, and how undivided the time was at the MacBook. The Mac Studio keeps its own.
    (at(8, 32), 0.45), (at(8, 45), 0.35), (at(9, 5), 0.4), (at(9, 14), 0.6), (at(9, 32), 0.88),
    (at(9, 52), 0.94), (at(10, 8), 0.8), (at(10, 14), 0.55), (at(10, 28), 0.5), (at(10, 54), 0.55),
    (at(13, 58), 0.4), (at(14, 12), 0.5), (at(14, 26), 0.78), (at(14, 46), 0.93), (at(15, 26), 0.88),
)
DEPTH_BEFORE = (
    (at(8, 30, 16), 0.5), (at(9, 20, 16), 0.9), (at(10, 30, 16), 0.85), (at(11, 49, 16), 0.5),
    (at(8, 45, 18), 0.6), (at(9, 30, 18), 0.92), (at(10, 39, 18), 0.6), (at(13, 20, 18), 0.4),
    (at(15, 0, 18), 0.6), (at(16, 29, 18), 0.5), (at(8, 40, 21), 0.55), (at(9, 40, 21), 0.9),
    (at(10, 50, 21), 0.88), (at(11, 29, 21), 0.5), (at(11, 55, 21), 0.45), (at(14, 54, 21), 0.6),
)


FIVE = 5 * MINUTE_MS


def readings(depth: Sequence[tuple[int, float]]) -> list[Reading]:
    """One for every five minutes, going gently from each that was noted to the next."""

    found: list[Reading] = []
    for (begin, share), (end, then) in pairwise(depth):
        if end - begin > 2 * HOUR_MS:
            continue
        for moment in range(-(-begin // FIVE) * FIVE, end, FIVE):
            part = (moment - begin) / (end - begin)
            found.append(Reading(moment, share + (then - share) * part * part * (3 - 2 * part)))
    return found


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
    now=at(15, 28), macs=(BOOK, STUDIO), stays=[*PAST, *TODAY],
    marks=[("book", at(8, 49)), ("studio", at(11, 58))], goal="finish the failing parser test",
    goal_since=at(14, 8), pick_up=ROWS, continue_from="Mac Studio",
    recent_goals=("finish the failing parser test", "write chapter two", "answer the reviewers"),
    readings=readings([*DEPTH_BEFORE, *DEPTH]),
    pieces=(Stretch(at(9, 14), at(10, 8)), Stretch(at(14, 20), at(15, 27))),
    hard=(Stretch(at(8, 41), at(9, 8), "the same error"),),
)


PAUSED = Quieted(
    kind="pause", until=at(16, 32), title="Paused until 16:32",
    detail="From Mac Studio, at 15:20. Nothing is measured or suggested.",
)  # fmt: skip
DONE = Quieted(kind="day", until=at(4, 0, 23), title="Done for today")


def days() -> dict[str, DayView]:
    alone = [stay for stay in ORDINARY.stays if stay.mac == "book"]
    late = stays(22, ("book", (15, 27), (16, 50)), ("book", (17, 5), (18, 40)))
    moving = stays(
        22, ("mini", (8, 10), (9, 40)), ("book", (9, 55), (11, 0)), ("studio", (11, 1), (12, 40)),
        ("book", (13, 20), (15, 27)),
    )
    busy = stays(
        22, ("book", (8, 32), (9, 20)), ("studio", (9, 22), (9, 26)), ("mini", (9, 27), (9, 34)),
        ("book", (9, 36), (9, 52)), ("mini", (9, 55), (9, 58)), ("book", (10, 0), (10, 55)),
        ("studio", (10, 58), (11, 1)), ("book", (11, 3), (11, 30)), ("mini", (12, 20), (12, 22)),
        ("studio", (12, 24), (13, 35)), ("book", (13, 58), (15, 27)),
    )
    night = [*stays(21, ("book", (21, 30), (23, 59))), *stays(22, ("book", (0, 4), (1, 40)))]
    gone_over = [*TODAY[:-1], *stays(22, ("book", (13, 58), (15, 6)), ("studio", (15, 11), (15, 20)))]
    ended = replace(
        ORDINARY, now=at(18, 41), stays=[*PAST, *TODAY, *late], stopped=at(18, 41),
        quieted=DONE,
        begin=Begin("file", "parser.py, line 88"),
    )
    states = {
        "two Macs": ORDINARY,
        "one Mac": replace(
            ORDINARY, macs=(BOOK,), stays=alone, marks=[("book", at(8, 49))], pick_up=ROWS[1:],
            continue_from=None,
        ),
        "three Macs": replace(
            ORDINARY, macs=(BOOK, STUDIO, MINI), stays=[*PAST, *moving], marks=[],
        ),
        "to and fro": replace(
            ORDINARY, macs=(BOOK, STUDIO, MINI), stays=[*PAST, *busy], marks=[("mini", at(9, 30))],
        ),
        "no goal": replace(ORDINARY, goal=""),
        "on a break": replace(ORDINARY, now=at(15, 50)),
        "just begun": replace(ORDINARY, goal_since=at(15, 26)),
        "a goal from before": replace(
            ORDINARY, goal_since=at(15, 26), goal_before=Stretch(at(13, 40, 18), at(14, 50, 18)),
        ),
        "a goal from this morning": replace(
            ORDINARY, goal_since=at(15, 26), goal_before=Stretch(at(8, 50), at(10, 10)),
        ),
        "nothing yet": replace(ORDINARY, macs=(BOOK,), stays=[], marks=[], goal="", pick_up=(), recent_goals=()),
        "the first minutes": replace(
            ORDINARY, now=at(9, 6), macs=(BOOK,), stays=[*PAST, *stays(22, ("book", (9, 0), (9, 6)))],
            marks=[], goal="", pick_up=ROWS[1:], pieces=(), hard=(),
        ),
        "the day after": replace(ORDINARY, macs=(BOOK,), stays=[s for s in PAST if s.mac == "book"], marks=[], goal=""),
        "past midnight": replace(ORDINARY, now=at(1, 41), macs=(BOOK,), stays=night, marks=[]),
        "paused": replace(
            ORDINARY, stays=[*PAST, *gone_over], stopped=at(15, 20), quieted=PAUSED,
        ),
        "paused, and nobody knows for how long": replace(
            ORDINARY, stopped=at(15, 27),
            quieted=Quieted(kind="pause", title="Paused", detail="Nothing is measured or suggested."),
        ),
        "paused into the evening": replace(
            ORDINARY, now=at(17, 58), stays=[*PAST, *TODAY, *late[:1], *stays(22, ("book", (17, 5), (17, 50)))],
            stopped=at(17, 50),
            quieted=Quieted(
                kind="pause", until=at(18, 50), title="Paused until 18:50",
                detail="Nothing is measured or suggested.",
            ),
        ),
        "quiet": replace(
            ORDINARY,
            quieted=Quieted(
                kind="quiet", until=at(15, 45), title="No suggestions until 15:45", by_hand=True
            ),
        ),
        "a quiet hour": replace(
            ORDINARY,
            quieted=Quieted(kind="quiet", until=at(16, 0), title="No suggestions until 16:00"),
        ),
        "day ended": ended,
        "tomorrow is set": replace(ended, begin=Begin("file", "parser.py, line 88", chosen=True)),
        "a long goal": replace(
            ORDINARY,
            goal="Rewrite the section on failure models so that a reader who has never seen a"
            " fencing token understands why it is needed",
        ),
        "a Chinese goal": replace(ORDINARY, goal="把分布式系统那一章写完"),
        "screen shared": replace(ORDINARY, hide_words=True),
        "hard going": replace(
            ORDINARY, marks=[("book", at(10, 36)), ("book", at(14, 29))], pieces=(),
            readings=[Reading(one.at, 0.5 + 0.35 * (one.undivided - 0.5)) for one in ORDINARY.readings],
            hard=(
                Stretch(at(10, 30), at(10, 53), "four failed attempts"),
                Stretch(at(14, 21), at(14, 58), "the same error"),
            ),
        ),
    }
    return {name: compose_day(facts, CALENDAR, rev=1) for name, facts in states.items()}


# -- suggestions ------------------------------------------------------------

DOCS = Step("docs", "open", "re.match in the Python docs", "docs.python.org")
FILE = Step("file", "show", "parser.py, line 88", "VS Code")
STORY = Story(
    id="int_example", headline="The same error for eight minutes",
    summary='parser.py, line 88: "group" is not a known attribute of "None"',
    steps=(DOCS,),
    reasons=(
        "The error came up at 15:19 in parser.py, and has been there since",
        "The Python docs have a page about re.match",
    ),
    manifest_sha256="0" * 64, ends=at(15, 33), changed_at=at(15, 28),
)
"""What a rule has noticed. It has one step."""
GOING_ON = replace(
    STORY, headline="Going on where you left off", summary="", steps=(DOCS, FILE), reasons=(),
)
"""What somebody has picked up themselves. It may have several, in several programs."""


def suggestions() -> dict[str, SuggestionView]:
    now = at(15, 28)

    def steps(docs: Any, file: Any, trouble: str = "") -> tuple[Step, ...]:
        return replace(DOCS, state=docs), replace(FILE, state=file, trouble=trouble)

    ends = now + 4 * MINUTE_MS + 20_000
    undoable = replace(GOING_ON, agreed=True, ends=ends)
    lost = "VS Code could not find parser.py"
    away = "Chrome isn’t connected. As soon as it is, this is taken back"
    used = replace(DOCS, state="yours", trouble="You have used this tab since")
    there = replace(
        DOCS, state="done",
        trouble="Chrome has not been back since, so the tab may still be there",
    )
    states = {
        "proposed": STORY,
        "Claude can be asked": replace(STORY, may_ask=True),
        "written by Claude": replace(
            STORY, headline="A line without a colon does not match the pattern",
            # As long as Claude may write, or nearly. Whose words these are is the last thing said.
            summary="re.match returns None for such a line, so look at found before you ask it for a"
            " group, or leave out lines without a colon before they come to parse_header. Written by"
            " Claude",
            reasons=STORY.reasons[:1],
        ),
        "cannot act": replace(STORY, obstacle="Chrome isn’t connected"),
        "not written down": replace(STORY, unwritten=True),
        "two steps": GOING_ON,
        "working": replace(undoable, steps=steps("done", "working")),
        "still working": replace(undoable, steps=steps("done", "working"), changed_at=now - 9_000),
        "done": replace(undoable, steps=steps("done", "done")),
        "one step done": replace(
            STORY, agreed=True, ends=ends, steps=(replace(DOCS, state="done"),),
        ),
        "undo not written down": replace(undoable, steps=steps("done", "done"), unwritten=True),
        "already so": replace(undoable, steps=steps("already", "already")),
        "taking back": replace(undoable, steps=steps("done", "undone"), taking_back=True),
        "taking back a failure": replace(
            undoable, steps=steps("done", "failed", lost), taking_back=True, gave_up=True,
        ),
        "waiting to take back": replace(
            undoable, steps=steps("done", "undone"), taking_back=True, obstacle=away,
        ),
        "undone": replace(undoable, steps=steps("undone", "undone")),
        "left in place": replace(undoable, steps=steps("yours", "undone")),
        "left after a failure": replace(
            undoable, steps=(used, replace(FILE, state="failed", trouble=lost)), gave_up=True,
        ),
        "nothing changed": replace(undoable, steps=steps("undone", "failed", lost), gave_up=True),
        "not taken back": replace(
            undoable, stuck=True,
            steps=steps("undone", "done", "VS Code did not close parser.py"),
        ),
        "waited in vain": replace(
            undoable, stuck=True, obstacle=away, steps=(there, replace(FILE, state="undone")),
        ),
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
    return {
        **{name: tell(story, now, CALENDAR, rev=1) for name, story in states.items()},
        "nothing opened": nothing_opened("picked up", now, rev=1),
        "a break": tell_break(
            "break", worked=130 * MINUTE_MS, ends=now + 10 * MINUTE_MS, screen=True, rev=1
        ),
    }


# -- focus and strain -------------------------------------------------------

USUAL = tuple(
    (minute, depth)
    for minute, depth in zip(
        [*range(510, 750, 30), *range(810, 1_080, 30)],
        [0.46, 0.55, 0.68, 0.79, 0.82, 0.71, 0.55, 0.5, 0.44, 0.52, 0.66, 0.74, 0.76, 0.7, 0.57, 0.5, 0.42],
        strict=True,
    )
)
"""From half past eight to six, with a break at noon."""


def focus() -> dict[str, FocusView]:
    ordinary = FocusFacts(now=at(15, 28), since=at(14, 20), usual=USUAL)
    states = {
        "with one thing": ordinary,
        "with several things": replace(ordinary, since=None),
        "not with one thing, they say": replace(ordinary, since=None, denied=True),
        "hard going": replace(ordinary, hard="the same error for thirty-seven minutes"),
        "said so": replace(ordinary, said=("hard", at(15, 12)), holds=at(17, 12)),
        "said so a while ago": replace(ordinary, said=("hard", at(14, 32)), holds=at(16, 32)),
        "said that it was easy": replace(ordinary, said=("easy", at(15, 12))),
        "a few answers": replace(ordinary, taught=TaughtFacts(told=11)),
        "it can’t tell": replace(ordinary, taught=TaughtFacts(48, False, 48, 23, 25)),
        "it may be luck": replace(ordinary, taught=TaughtFacts(62, False, 62, 36, 33, "too early")),
        "it has learned": replace(ordinary, taught=TaughtFacts(131, True, 100, 69, 58, "helps")),
        "it is no longer ahead": replace(ordinary, taught=TaughtFacts(240, True, 100, 57, 58, "adds nothing")),
        "it looks hard": replace(
            ordinary, taught=TaughtFacts(131, True, 100, 69, 58), looks_hard=at(15, 10),
        ),
        "one of several Macs": replace(ordinary, other_macs=True),
        "nothing yet": FocusFacts(now=at(9, 4), unknown="too little seen"),
        "after a break": replace(ordinary, since=None, unknown="too little seen", last=at(14, 58)),
        "most of the day was silent": replace(
            ordinary, since=None, unknown="too little seen", mostly="Safari",
        ),
        "silent since a break": replace(
            ordinary, since=None, unknown="too little seen", last=at(11, 55), mostly="Safari",
        ),
        "nobody says what is open": replace(
            ordinary, since=None, unknown="not told", front="Chrome", silent=("Chrome",),
        ),
        "two are silent": replace(ordinary, silent=("Chrome", "VS Code")),
        "on a call": replace(ordinary, since=None, unknown="on a call"),
        "paused": replace(ordinary, since=None, unknown="paused", quieted=PAUSED),
        "day ended": replace(ordinary, since=None, unknown="paused", quieted=DONE),
        "switched off": replace(ordinary, on=False),
    }
    return {name: compose_focus(facts, CALENDAR, rev=1) for name, facts in states.items()}


def questions() -> dict[str, QuestionView]:
    return {
        "the first one": ask(at(15, 28), first=True, rev=1),
        "a later one": ask(at(15, 28), first=False, rev=1),
        "nothing to ask": QuestionView(rev=2, id=""),
    }


# -- the camera --------------------------------------------------------------


def _a_day_of_it() -> dict[str, list[tuple[int, float]]]:
    """Made up: from twenty to nine on, with a break at noon and a quarter of an hour in which nobody
    could tell the breathing."""

    def swing(slot: int, *waves: tuple[float, float, float]) -> float:
        return sum(high * math.sin(slot / long + phase) for high, long, phase in waves)

    fives = [slot for slot in range(82) if not 40 <= slot < 51]
    begins = at(8, 40)
    return {
        "pulse": [
            (begins + 5 * slot * MINUTE_MS, 70 + swing(slot, (4, 6, 0.4), (2.5, 2.1, 1.7), (1.5, 0.9, 0)) + 9 * (60 <= slot < 68))
            for slot in fives
        ],
        "breathing": [
            (begins + 5 * slot * MINUTE_MS, 14.2 + swing(slot, (1.2, 5, 2.0), (0.8, 1.7, 0.3)))
            for slot in fives if not 22 <= slot < 26
        ],
        "closed": [
            (begins + 5 * slot * MINUTE_MS, 0.024 + 0.0007 * max(0, slot - 48) + swing(slot, (0.004, 3.1, 0.9)))
            for slot in fives
        ],
    }


def camera() -> dict[str, CameraView]:
    ours, other = ("built-in", "MacBook Pro Camera"), ("desk", "Studio Display Camera")
    closed = CameraFacts(now=at(15, 28), look=Look(cameras=(ours,), used=ours[0]))
    glances = replace(closed, look=replace(closed.look, on=True))
    works = replace(closed, at_work=True)
    sees = replace(works, is_open=True, there=True, looks_away=False, pulse=71.6, breathing=14.2)
    usual = {"pulse": 70.4, "breathing": 14.1, "closed": 0.024}
    day = SeenFacts(at(15, 28), at(8, 40), _a_day_of_it(), usual)
    heavier = [(when, share + 0.07 * (when >= at(15, 5))) for when, share in day.read["closed"]]
    states = {
        "closed": closed,
        "never asked": replace(closed, look=Look(asked=False)),
        "forbidden": replace(glances, look=replace(glances.look, allowed=False)),
        "no camera": replace(closed, look=Look(cameras=())),
        "not looked yet": glances,
        "it has looked": replace(glances, look=replace(glances.look, times=2, last=at(14, 20))),
        "two cameras": replace(glances, look=replace(glances.look, cameras=(ours, other))),
        "a camera to be chosen": replace(glances, look=Look(on=True, cameras=(other,))),
        "it opens": works,
        "it sees them": sees,
        "a day of it": replace(sees, today=day),
        "the first day": replace(sees, today=replace(day, usual={})),
        "eyes closed more than usual": replace(sees, today=replace(day, read={**day.read, "closed": heavier})),
        "a day of the pulse alone": replace(sees, breathing=None, today=replace(day, read={"pulse": day.read["pulse"]})),
        "looking elsewhere": replace(sees, looks_away=True, pulse=None),
        "the first minutes": replace(sees, looks_away=None, pulse=None, breathing=None),
        "nobody to be seen": replace(works, is_open=True, there=False),
        "too dark to say": replace(works, is_open=True),
        "resting": replace(works, closed="rests"),
        "on a call": replace(works, closed="refused", why="You are on a call."),
        "it doesn’t see them": replace(works, closed="unseen"),
        "too dark": replace(works, closed="dark"),
        "beside a film": replace(works, closed="film"),
        "paused": replace(works, paused=True, closed="off"),
        "forbidden at work": replace(
            works, look=replace(works.look, allowed=False), closed="refused",
            why="macOS doesn’t let Cortex use the camera.",
        ),
    }
    return {name: compose_camera(facts, CALENDAR, rev=1) for name, facts in states.items()}


def spoken() -> dict[str, SpokenView]:
    now = at(15, 28)
    states = {
        "nothing said yet": Spoken(),
        "taken up now and then": Spoken(11, 6),
        "silent about one": Spoken(11, 6, (Silent("adrift", at(9, day=24)),)),
        "silent about two": Spoken(9, 0, (Silent("adrift", at(9, day=28)), Silent("break", at(9, day=30)))),
    }
    return {name: tell_spoken(facts, now, CALENDAR, rev=1) for name, facts in states.items()}


# -- the Macs ---------------------------------------------------------------


def macs() -> dict[str, View]:
    now = at(15, 28)
    here = Mac("book", "MacBook Pro", here=True, speaks=True, connected=True)
    away = Mac("studio", "Mac Studio", seen=at(14, 2))
    linked = LinkFacts(
        now=now, macs=(here, away), relay="relay.example.org", connected=True,
    )
    code = InvitationView(code="K7QM-2XPD-9RTW-4HNB", until=now + 9 * MINUTE_MS)
    states = {
        "alone": LinkFacts(now=now, macs=(here,)),
        "inviting": LinkFacts(now=now, macs=(here,), relay="relay.example.org", invitation=code),
        "somebody at the door": LinkFacts(
            now=now, macs=(here,), relay="relay.example.org", invitation=code,
            arrival=tell_arrival("Mac Studio", "Mac Studio, Apple M2 Max"),
        ),
        "joining": LinkFacts(now=now, macs=(here,), joining=True),
        "connecting": replace(linked, connected=False, connecting=True),
        "linked": linked,
        "both here": replace(linked, macs=(here, replace(away, connected=True))),
        "used elsewhere": replace(
            linked, macs=(replace(here, speaks=False), replace(away, connected=True, speaks=True)),
        ),
        "out of touch": replace(linked, connected=False),
        "out of touch, speaking": replace(linked, connected=False, speaks_apart=True),
        "to be unlinked": replace(
            linked, connected=False, macs=(here, replace(away, unlinking=True)),
        ),
        "clocks disagree": replace(linked, trouble=("clocks disagree", "three hours")),
        "kept back": replace(linked, trouble=("kept back", "Mac Studio")),
        "the code is over": LinkFacts(now=now, macs=(here,), trouble=("code over", "")),
        "turned away": LinkFacts(now=now, macs=(here,), trouble=("declined", "")),
        "another door key": replace(linked, connected=False, trouble=("refused", "")),
        "a copy": replace(linked, connected=False, trouble=("copied", "")),
        "something was changed": replace(linked, trouble=("changed", tell_changed(
            an_hour=1, dollars=0.5, limits_of="Mac Studio", week_of="Mac Studio",
        ))),
    }
    return {name: compose_macs(facts, CALENDAR, rev=1) for name, facts in states.items()}


# -- writing ----------------------------------------------------------------


def views() -> dict[str, Any]:
    groups: dict[str, dict[str, Any]] = {
        "day": days(), "days": {"some days": compose_days(ORDINARY, CALENDAR, limit=4)}, "suggestion": suggestions(), "macs": macs(), "focus": focus(), "camera": camera(), "question": questions(),
        "spoken": spoken(), "request": requests(at(15, 28)), "went": went(at(15, 28), CALENDAR),
        "claude": first_lines(at(15, 28), CALENDAR),
    }
    return {
        group: {name: view.model_dump(mode="json") for name, view in documents.items()}
        for group, documents in groups.items()
    }


def drawings() -> list[dict[str, Any]]:
    found = []
    for name, view in days().items():
        for size, frame in FRAMES.items():
            if size in ("page", "small") or name in ("two Macs", "three Macs", "to and fro", "hard going", "paused"):
                if size in ("page", "window"):
                    frame = replace(frame, names=[LONG[lane.label] for lane in view.table.lanes])
                found.append({
                    "day": name, "frame": {"name": size, **asdict(frame)},
                    "drawing": asdict(lay_out(view.table, frame)),
                })
    return found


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
