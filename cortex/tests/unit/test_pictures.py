"""The pictures in the documentation show what the code does today."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from xml.etree import ElementTree

import pytest

from cortex.libs.design.timetable import Frame
from cortex.scripts.build_site import day_lying_down
from cortex.scripts.generate_view_contracts import CALENDAR, ORDINARY
from cortex.scripts.pictures import day, protocol, undo
from cortex.scripts.pictures.__main__ import outputs
from cortex.scripts.pictures.drawing import SIZE
from cortex.scripts.pictures.ink import is_current, width
from cortex.scripts.pictures.protocol import SCENES, the_lid
from cortex.scripts.pictures.undo import overtaken
from cortex.services.presentation.day import compose_day

DAYS = {"the README": (day.pictures()["day.svg"], day.SIZE), "the website": (day_lying_down(), 14)}
RECORDINGS = protocol.pictures() | undo.pictures()


@dataclass(frozen=True)
class Seen:
    """One part of a picture: what it is, what it says, and from where to where it goes."""

    kind: str
    words: str
    left: float
    top: float
    right: float
    foot: float


def seen(picture: str, size: int) -> Iterator[Seen]:
    """Each run of a path, and each word with the room that its letters take."""

    for part in ElementTree.fromstring(re.sub(r' xmlns="[^"]+"', "", picture)).iter():
        kind = part.get("class", "")
        if part.tag == "text":
            words, x, y = part.text or "", float(part.get("x", 0)), float(part.get("y", 0))
            x -= width(words, size) / 2 if part.get("text-anchor") == "middle" else 0
            yield Seen(kind, words, x, y - 0.72 * size, x + width(words, size), y + 0.25 * size)
        elif part.tag == "path":
            for run in re.findall(r"M([^M]+)", part.get("d", "")):
                points = _points(run)
                xs, ys = [x for x, _ in points], [y for _, y in points]
                yield Seen(kind, "", min(xs), min(ys), max(xs), max(ys))


def _points(run: str) -> list[tuple[float, float]]:
    """Where a run of a path goes, which knows only straight lines."""

    points: list[tuple[float, float]] = []
    for command, numbers in re.findall(r"([LHV]?)([^LHVZ]+)", run):
        found = [float(number) for number in numbers.split()]
        if command == "H":
            found.append(points[-1][1])
        if command == "V":
            found.insert(0, points[-1][0])
        points.append((found[0], found[1]))
    return points


def test_the_pictures_are_up_to_date() -> None:
    stale = [path.name for path, text in outputs().items() if not is_current(path, text)]
    assert not stale, "run python -m cortex.scripts.pictures and look at the difference"


@pytest.mark.parametrize("where", DAYS)
def test_a_mac_has_its_name_before_its_line(where: str) -> None:
    parts = [part for part in seen(*DAYS[where]) if part.kind]
    names = [part for part in parts if part.kind.startswith("name")]
    lines = [part for part in parts if part.kind == "lane"]
    assert [name.words for name in names] == ["MacBook Pro", "Mac Studio"]
    for name, line in zip(names, lines, strict=True):
        assert name.top < line.top < name.foot, "a name stands beside its line"
        assert name.right < line.left
    begin, column = lines[0].left, max(name.right for name in names)
    crossing = [part for part in parts if part not in names and part.left < begin]
    assert not crossing and begin - column < 14, "and nothing else stands there"


def test_the_line_of_an_hour_does_not_run_through_words() -> None:
    table = compose_day(ORDINARY, CALENDAR, rev=1).table
    long = [part.model_copy(update={"text": "the same error in the same file"}) for part in table.underlined]
    _, drawn = day.drawing(table.model_copy(update={"underlined": long}), Frame(width=1200, top=62.5, gap=84))
    parts = list(seen(f"<svg>{drawn}</svg>", day.SIZE))
    (said,) = [part for part in parts if part.words == long[0].text]
    crossing = [part for part in parts if part.kind == "hour" and said.left < part.left < said.right]
    assert len({part.left for part in crossing}) == 1 and len(crossing) == 2, "one hour, in two parts"
    assert not [part for part in crossing if part.top < said.foot and said.top < part.foot]


@pytest.mark.parametrize("name", RECORDINGS)
def test_a_machine_has_its_name_before_its_line(name: str) -> None:
    parts = list(seen(RECORDINGS[name], SIZE))
    lines = [part for part in parts if part.kind in {"lane", "relay"}]
    begin = min(line.left for line in lines)
    beside = {part.words: part.right for part in parts if part.words and part.left == 0}
    assert len(beside) == len({line.top for line in lines})
    assert max(beside.values()) < begin < max(beside.values()) + 14
    assert not [part for part in parts if part.left < begin and part.words not in beside]


def test_only_a_mistake_has_a_highlight() -> None:
    for scene in SCENES.values():
        assert scene(True).highlight is not None and scene(False).highlight is None


def test_two_speak_at_once_only_with_the_mistake() -> None:
    for mistake in (True, False):
        strokes = the_lid(mistake).strokes
        overlap = [
            min(end, other_end) - max(start, other_start)
            for start, end in strokes["mac1"].spans
            for other_start, other_end in strokes["mac2"].spans
        ]
        assert (max(overlap) > 0) is mistake


def test_a_page_stands_open_only_with_the_mistake() -> None:
    assert overtaken(True).strokes["browser"].spans and overtaken(True).highlight
    assert not overtaken(False).strokes["browser"].spans and not overtaken(False).highlight
