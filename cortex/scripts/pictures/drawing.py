"""Letters between machines, drawn as a timetable.

Time runs across and every machine is a line, with its name before it. A letter is a stroke
from one line to another; a thick stroke along a line is whatever the picture is about.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from html import escape

from cortex.libs.design.timetable import BEFORE
from cortex.scripts.pictures.ink import SUFFIX, inks, letters, width

WIDTH, MARGIN = 760, 14
"""How wide a picture is, and how far its lines run on when all is over."""
HEAD, GAP, FOOT = 40, 78, 38
SIZE = 14


@dataclass(slots=True)
class Stretches:
    """When something was so: a list of beginnings and ends, in seconds."""

    spans: list[list[float]] = field(default_factory=list)
    _on: bool = False
    _kind: object = None

    def look(self, at: float, on: bool, kind: object = None) -> None:
        """Note how it is now. Another ``kind`` of the same begins a new stretch."""

        same = self._on and on and kind == self._kind
        if self._on and (same or not on):
            self.spans[-1][1] = at
        if on and not same:
            self.spans.append([at, at])
        self._on, self._kind = on, kind


@dataclass(frozen=True, slots=True)
class Letter:
    source: str
    target: str
    sent: float
    arrived: float


@dataclass(frozen=True, slots=True)
class Word:
    """A word beside a line, on the side where no letters pass."""

    lane: str
    at: float
    text: str
    middle: bool = False
    lasting: bool = False
    """It is about a whole stretch, so it still holds where a picture begins later."""


@dataclass(slots=True)
class Picture:
    title: str
    told: str
    """The same in words, for those who listen."""
    lanes: Mapping[str, str]
    """From top to bottom, with the names they carry."""
    about: frozenset[str]
    """The letters this picture is about. Others pass as well, and are left out."""
    length: float = 0
    letters: list[Letter] = field(default_factory=list)
    strokes: dict[str, Stretches] = field(default_factory=dict)
    granted: dict[str, Stretches] = field(default_factory=dict)
    """For how long a permission lasts, whether or not it is used."""
    asleep: dict[str, Stretches] = field(default_factory=dict)
    rings: list[tuple[str, float]] = field(default_factory=list)
    words: list[Word] = field(default_factory=list)
    highlight: tuple[float, float, str] | None = None

    def later(self, since: float) -> Picture:
        """What happens from that second on, for a place that has no room for all of it."""

        def cut(all_stretches: Mapping[str, Stretches]) -> dict[str, Stretches]:
            return {
                lane: Stretches([[max(0, begins - since), ends - since] for begins, ends in one.spans if ends > since])
                for lane, one in all_stretches.items()
            }

        return replace(
            self,
            length=self.length - since,
            letters=[
                replace(one, sent=one.sent - since, arrived=one.arrived - since)
                for one in self.letters if one.sent >= since
            ],
            strokes=cut(self.strokes), granted=cut(self.granted), asleep=cut(self.asleep),
            rings=[(lane, at - since) for lane, at in self.rings if at >= since],
            words=[
                replace(one, at=max(0, one.at - since)) for one in self.words if one.lasting or one.at >= since
            ],
            highlight=self.highlight and (self.highlight[0] - since, self.highlight[1] - since, self.highlight[2]),
        )  # fmt: skip


FORM = """
path,.ring{fill:none}.relay{stroke-dasharray:1 3}
.asleep{stroke-dasharray:1 7}.granted,.stroke{stroke-width:7}.letter{stroke-width:1.1}
.ring{stroke-width:1.9}
"""


def _inks(colours: Mapping[str, str], where: str = "") -> str:
    """The colours of all parts, for the whole picture or for one group in it."""

    return "".join(
        f"{where}.{part}{{{'fill' if part in {'word', 'end'} else 'stroke'}:{colours[ink]}}}"
        for part, ink in {
            "word": "ink_2", "end": "ink_3", "letter": "ink_3", "lane": "lane", "relay": "lane",
            "asleep": "lane", "granted": "rule", "stroke": "ink", "ring": "ink",
        }.items()
    )


def draw(picture: Picture, colours: Mapping[str, str], on_mark: Mapping[str, str]) -> str:
    """The picture as SVG, with its own letters in it."""

    height, parts, texts = _parts(picture, colours["mark"])
    style = f"text{{font:500 {SIZE}px Voice,Optima,sans-serif}}{FORM}{_inks(colours)}"
    if picture.highlight:
        style += _inks(on_mark, ".lit ")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}"'
        f' width="{WIDTH}" height="{height}" role="img" aria-labelledby="title told">'
        f'<title id="title">{escape(picture.title)}</title>'
        f'<desc id="told">{escape(picture.told)}</desc>'
        f"<style>{letters(texts)}{style}</style>{parts}</svg>\n"
    )


def on_a_page(picture: Picture, kind: str, *, wide: int = WIDTH) -> str:
    """The same for a page that has the letters already, and what `page_style` says about this ``kind``."""

    height, parts, _ = _parts(picture, "var(--mark)", wide)
    return f'<svg class="{kind}" viewBox="0 0 {wide} {height}">{parts}</svg>'


def page_style(kind: str) -> str:
    """How the parts look on a page: in its letters, and in the colours that it has by day and by night."""

    where = f".{kind} "
    form = re.sub(
        r"([^{}]+)(?={)", lambda found: ",".join(where + part for part in found[1].strip().split(",")), FORM
    )
    colours = {name: f"var(--{name.replace('_', '-')})" for name in inks()["day"]}
    return f"{where}text{{font:var(--label)}}{form.strip()}{_inks(colours, where)}{_inks(_lit(), where + '.lit ')}"


def _lit() -> dict[str, str]:
    """The inks that can be read on the highlight, which has one colour by day and by night."""

    by_day = inks()["day"]
    return {**by_day, "ink_2": by_day["ink"]}


def _parts(picture: Picture, mark: str, wide: int = WIDTH) -> tuple[int, str, list[str]]:
    """How high the picture is, its parts, and all its words.

    What lies on the highlight is drawn once more, in inks that can be read there.
    """

    lanes = list(picture.lanes)
    height = HEAD + GAP * (len(lanes) - 1) + FOOT
    levels = {lane: HEAD + GAP * place for place, lane in enumerate(lanes)}
    begin = math.ceil(max(width(name, SIZE) for name in picture.lanes.values())) + BEFORE
    scale = (wide - MARGIN - begin) / picture.length

    def place(seconds: float) -> float:
        return min(wide, begin + seconds * scale)

    def across(seconds: float) -> str:
        return _short(place(seconds))

    def line(kind: str, lane: str, spans: Iterable[Sequence[float]]) -> str:
        path = "".join(f"M{across(a)} {levels[lane]}H{across(b)}" for a, b in spans)
        return f'<path class="{kind}" d="{path}"/>' if path else ""

    def word(lane: str, x: float, text: str, middle: bool = False) -> str:
        # Letters pass between the lines, so the outside of the outer ones is free.
        y = levels[lane] + (22 if lane == lanes[-1] else -10)
        anchor = ' text-anchor="middle"' if middle else ""
        return f'<text class="word" x="{_short(x)}" y="{y}"{anchor}>{escape(text)}</text>'

    def said(each: Word) -> str:
        """Clear of the ring that it is about, and never beyond the end of the picture."""

        x = place(each.at)
        if not each.middle:
            rings = [place(at) for lane, at in picture.rings if lane == each.lane and at <= each.at]
            x = min(max(x, begin + 4, *(ring + 10 for ring in rings)), wide - width(each.text, SIZE))
        return word(each.lane, x, each.text, each.middle)

    parts = []
    for lane in lanes:
        path, reached = "", str(begin)
        asleep = picture.asleep[lane].spans if lane in picture.asleep else []
        for begins, ends in asleep:
            path += f"M{reached} {levels[lane]}H{across(begins)}" if begins else ""
            reached = across(ends)
        kind = "relay" if lane == "relay" else "lane"
        parts.append(f'<path class="{kind}" d="{path}M{reached} {levels[lane]}H{wide}"/>')
        parts.append(line("asleep", lane, asleep))
        if lane in picture.granted:
            parts.append(line("granted", lane, picture.granted[lane].spans))
    for letter in picture.letters:
        here, there = levels[letter.source], levels[letter.target]
        parts.append(
            f'<path class="letter" d="M{across(letter.sent)} {here}L{across(letter.arrived)} {there}"/>'
            f'<circle class="end" cx="{across(letter.arrived)}" cy="{there}" r="2.4"/>'
        )
    parts += [line("stroke", lane, strokes.spans) for lane, strokes in picture.strokes.items()]
    for lane, at in picture.rings:
        y = levels[lane] + (17.5 if lane == lanes[-1] else -14.5)
        parts.append(f'<circle class="ring" cx="{across(at)}" cy="{y}" r="4.2"/>')
    parts += [
        f'<text class="word" x="0" y="{levels[lane] + 4.5}">{escape(name)}</text>'
        for lane, name in picture.lanes.items()
    ]
    parts += [said(each) for each in picture.words]
    texts = [*picture.lanes.values(), *(each.text for each in picture.words)]
    drawn = "".join(parts)
    if picture.highlight:
        begins, ends, text = picture.highlight
        texts.append(text)
        band = (
            f'<rect x="{across(begins)}" y="10" width="{_short((ends - begins) * scale)}"'
            f' height="{height - 12}"'
        )
        name = "band" if wide == WIDTH else f"band-{wide}"
        drawn += (
            f'{band} fill="{mark}"/><clipPath id="{name}">{band}/></clipPath>'
            f'<g class="lit" clip-path="url(#{name})">{drawn}'
            f"{word(lanes[-1], place((begins + ends) / 2), text, middle=True)}</g>"
        )
    return height, drawn, texts


def _short(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def by_day_and_night(name: str, picture: Picture) -> dict[str, str]:
    """The files for one picture."""

    return {f"{name}{SUFFIX[time]}.svg": draw(picture, ink, _lit()) for time, ink in inks().items()}
