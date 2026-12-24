"""The pictures in the documentation show what the code does today."""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from xml.etree import ElementTree

import pytest

from cortex.libs.design.timetable import Frame
from cortex.scripts.build_site import (
    IN_THE_WINDOW,
    LYING_DOWN,
    Pages,
    day_lying_down,
    recording,
    window,
)
from cortex.scripts.generate_view_contracts import CALENDAR, ORDINARY
from cortex.scripts.pictures import day, protocol, undo
from cortex.scripts.pictures.__main__ import outputs
from cortex.scripts.pictures.drawing import SIZE, on_a_page
from cortex.scripts.pictures.ink import is_current, width
from cortex.scripts.pictures.protocol import SCENES, the_lid
from cortex.scripts.pictures.undo import overtaken
from cortex.services.presentation.day import compose_day


def _each(where: str, pages: Pages, drawn: str) -> dict[str, tuple[str, int]]:
    """Every width that something was drawn for, and how large its letters are."""

    pictures = re.findall(r'<svg class="day.*?</svg>', drawn)
    return {
        f"{where} {name or 'of a wide page'}".strip(): (picture, size)
        for (name, (_, _, size)), picture in zip(pages.items(), pictures, strict=True)
    }


DAYS = {
    "the README": (day.pictures()["day.svg"], day.SIZE),
    **_each("the website", LYING_DOWN, day_lying_down()),
    **_each("its window", IN_THE_WINDOW, window()),
}
RECORDINGS = protocol.pictures() | undo.pictures()
ON_A_PAGE = {
    (plate, width): picture
    for plate in ("mistake", "right")
    for width, picture in zip(("narrow", "wide"), re.findall(r"<svg.*?</svg>", recording(plate, "")), strict=True)
}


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


def _width(picture: str) -> float:
    found = re.search(r'viewBox="0 0 ([\d.]+) ', picture)
    assert found is not None
    return float(found[1])


def _outlines(picture: str) -> Iterator[tuple[float, float]]:
    """Points of the lines that somebody was on, no farther than a pixel from each other."""

    for stay in re.findall(r'class="stay" d="([^"]+)"', picture):
        for run in re.findall(r"M([^MZ]+)", stay):
            points = _points(run)
            for (x, y), (other_x, other_y) in itertools.pairwise([*points, points[0]]):
                steps = math.ceil(math.dist((x, y), (other_x, other_y))) or 1
                for step in range(steps):
                    yield x + (other_x - x) * step / steps, y + (other_y - y) * step / steps


def _clear_of_each_other(words: Sequence[Seen], air: float) -> bool:
    return not [
        (one.words, other.words) for one, other in itertools.combinations(words, 2)
        if one.left < other.right + air and other.left < one.right + air
        and one.top < other.foot and other.top < one.foot
    ]  # fmt: skip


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


@pytest.mark.parametrize("where", DAYS)
def test_a_day_is_whole_and_its_words_touch_nothing(where: str) -> None:
    """At every width that it is drawn for. The lines alone run out of the page."""

    picture, size = DAYS[where]
    parts = [part for part in seen(picture, size) if part.kind or part.words]
    words = [part for part in parts if part.words]
    hours = [int(part.words) for part in words if not part.kind]
    assert hours == [8, 10, 12, 14, 16, 18]
    assert all(part.left >= 0 and part.right <= _width(picture) for part in parts)
    assert _clear_of_each_other(words, 4)
    lines = [(part.left, part.top, part.foot) for part in parts if part.kind == "hour"]
    lines += [(x, y, y) for x, y in _outlines(picture)]
    for word in words:
        through = [x for x, top, foot in lines if word.left < x < word.right and top < word.foot and word.top < foot]
        assert not through, word.words


@pytest.mark.parametrize(("plate", "page"), ON_A_PAGE)
def test_the_recording_is_whole_on_every_page_and_its_words_touch_nothing(plate: str, page: str) -> None:
    picture = ON_A_PAGE[plate, page]
    parts = [part for part in seen(picture, SIZE) if part.words]
    words = list({(part.words, part.left): part for part in parts}.values())
    assert all(part.left >= 0 and part.right <= _width(picture) for part in words)
    assert _clear_of_each_other(words, 4)
    rings = [float(x) for x in re.findall(r'class="ring" cx="([\d.]+)"', picture)]
    told = [part for part in words if part.words == "speaks"]
    assert rings and all(ring + 9 < part.left or part.right < ring - 9 for ring in rings for part in told)


def test_a_narrow_page_begins_with_the_closed_lid_and_shows_two_at_once() -> None:
    """There is no room for all of it, and that is what the picture is about."""

    narrow, wide = ON_A_PAGE["mistake", "narrow"], ON_A_PAGE["mistake", "wide"]
    for picture, spoken in ((narrow, 2), (wide, 3)):
        words = {(part.words, part.left): part for part in seen(picture, SIZE) if part.words}
        said = [text for text, _ in words]
        assert said.count("speaks") == spoken
        assert {"lid closed", "granted for ninety seconds", "not yet"} <= set(said)
        band = re.search(r'<rect x="([\d.]+)" y="10" width="([\d.]+)"', picture)
        (light,) = [part for (text, _), part in words.items() if text == "two at once"]
        assert band is not None and float(band[1]) < light.left and light.right < float(band[1]) + float(band[2])
    assert "band-354" in narrow and "band-354" not in wide, "each is cut to its own"
    assert "two at once" not in ON_A_PAGE["right", "narrow"] + ON_A_PAGE["right", "wide"]


def test_what_happens_later_is_the_same_only_earlier() -> None:
    whole = the_lid(mistake=True)
    rest = whole.later(60)
    assert rest.length == whole.length - 60 and rest.highlight is not None and whole.highlight is not None
    assert rest.highlight[0] == whole.highlight[0] - 60
    assert [at for _, at in rest.rings] == [at - 60 for _, at in whole.rings if at >= 60]
    assert rest.strokes["mac1"].spans == [[begins - 60, ends - 60] for begins, ends in whole.strokes["mac1"].spans[1:]]
    assert rest.asleep["mac1"].spans[0][0] == 0, "it slept already"
    assert on_a_page(whole.later(0), "") == on_a_page(whole, "")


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
