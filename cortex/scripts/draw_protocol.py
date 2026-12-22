"""Draw what linked Macs do, from recordings of the real code.

Usage::

    python -m cortex.scripts.draw_protocol           # write docs/pictures
    python -m cortex.scripts.draw_protocol --check   # fail if a picture is out of date

A picture is a timetable: time runs across, every machine is a line, every letter
a stroke from one line to another. Nothing in it is drawn by hand. ``Node`` and
``Relay`` run in the simulator's calm world, where letters take three seconds so
that they can be seen, and what happens is written down. The picture of a mistake
is the same scene with that mistake planted in the code.
"""

from __future__ import annotations

import argparse
import base64
import functools
import io
import logging
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Any

import yaml

from cortex.link.floor import MARGIN as SAFETY
from cortex.link.relay import FLOOR_MS
from cortex.link.shared import Pause, Shared, Written
from cortex.scripts.sync_design import SOURCE, hex_colour
from cortex.tests.simulation import mistakes
from cortex.tests.simulation.calm import Calm
from cortex.tests.simulation.macs import EPOCH

ROOT = Path(__file__).resolve().parents[2]
PICTURES = ROOT / "docs" / "pictures"
FONT = ROOT / "cortex" / "assets" / "fonts" / "YsabeauOffice[wght].ttf"

LETTER_MS = 3_000
STEP_MS = 250
LOOK_AROUND_MS = 10_000


# -- writing down what happens ------------------------------------------------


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


class Watched(Calm):
    """The calm world, with slow letters and somebody taking notes."""

    def __init__(self, picture: Picture, thick: Callable[[Watched, str], bool]) -> None:
        """``thick`` says when a Mac's line is a thick stroke in this picture."""

        super().__init__()
        self.wait(120_000)
        self.picture = picture
        self._began = self.world.now
        self._thick = thick
        for name in self.names:
            picture.strokes[name] = Stretches()
            picture.asleep[name] = Stretches()
        self._look()

    @property
    def seconds(self) -> float:
        return (self.world.now - self._began) / 1_000

    def go_on(self, seconds: float) -> None:
        """Let time pass. A letter arrives once it has been under way long enough."""

        for _ in range(round(seconds * 1_000 / STEP_MS)):
            self.world.pass_time(STEP_MS)
            for flight in self.world.arrivals():
                if self.world.now - flight.sent_at < LETTER_MS:
                    continue
                if flight.label in self.picture.about:
                    sent = (flight.sent_at - self._began) / 1_000
                    letter = Letter(flight.source, flight.target, sent, self.seconds)
                    self.picture.letters.append(letter)
                self._arrive(flight)()
            if self.world.now % LOOK_AROUND_MS == 0:
                for name in self.names:
                    if not self.world.machines[name].asleep:
                        self._tick(name)()
            self._look()
        self.picture.length = self.seconds

    def _look(self) -> None:
        for name in self.names:
            asleep = self.world.machines[name].asleep
            thick = not asleep and self._thick(self, name)
            self.picture.strokes[name].look(self.seconds, thick)
            self.picture.asleep[name].look(self.seconds, asleep)
        floor = self.relay._floor
        granted = floor["holder"] is not None and floor["until"] - EPOCH > self.world.now
        if "relay" in self.picture.granted:
            self.picture.granted["relay"].look(self.seconds, granted, floor["token"])

    def interrupts(self, name: str) -> bool:
        """Cortex would like to say something here. Whether it may."""

        may = self.speak_now(name)
        if may:
            self.picture.rings.append((name, self.seconds))
        return may

    def speak_now(self, name: str) -> bool:
        verdicts = []

        def act(node: Any, now: Any) -> Any:
            verdict, outcome = node.speak("suggestion", now)
            verdicts.append(verdict)
            return outcome

        self._at(name, act)
        return bool(verdicts[0].may)

    def word(self, lane: str, text: str, *, at: float | None = None, middle: bool = False) -> None:
        when = self.seconds if at is None else at
        self.picture.words.append(Word(lane, when, text, middle))


# -- the scenes ---------------------------------------------------------------

TWO_MACS = {"mac1": "MacBook", "relay": "relay", "mac2": "Mac Studio"}


def the_lid(mistake: bool) -> Picture:
    """A lid closes without a word, and another Mac is used meanwhile."""

    how = "with a clock that stops while it sleeps" if mistake else "on a clock that counts sleep"
    end = (
        "The MacBook wakes, believes that it still may speak, and both do."
        if mistake
        else "The MacBook wakes and knows, without asking, that its time is over."
    )
    picture = Picture(
        f"A lid closes. The permission to speak is measured {how}.",
        "The MacBook asks the relay and may speak for ninety seconds. Its lid closes. Mac Studio"
        f" asks, is told to wait, asks again and may speak once the ninety seconds are over. {end}",
        TWO_MACS,
        frozenset({"floor", "please yield", "yield"}),
        granted={"relay": Stretches(), "mac1": Stretches()},
    )
    with mistakes.FOUND_BY_A_SCENE["time asleep is not counted"][0]() if mistake else _nothing():
        macs = Watched(
            picture, lambda macs, name: macs.node(name).floor.held(macs.now(name).steady_ms)
        )
        macs.go_on(8)
        asked = macs.seconds
        macs._sit_down("mac1")()
        macs.go_on(6)
        good_for = FLOOR_MS / 1_000 * (1 - SAFETY)
        picture.granted["mac1"].spans.append([macs.seconds, asked + good_for])
        macs.word("relay", "granted for ninety seconds", at=macs.seconds + 4)
        macs.go_on(18)
        assert macs.interrupts("mac1")
        macs.word("mac1", "speaks", at=macs.seconds + 3)
        macs.go_on(14)
        macs._part("mac1")()
        macs._close_lid("mac1", warned=False)()
        macs.word("mac1", "lid closed", at=(macs.seconds + 147) / 2, middle=True)
        macs.go_on(44)
        macs._sit_down("mac2")()
        macs.go_on(6)
        macs.word("mac2", "not yet", middle=True)
        macs.go_on(5)
        macs._sit_down("mac2")()
        macs.go_on(20)
        assert macs.interrupts("mac2")
        macs.word("mac2", "speaks", at=macs.seconds + 3)
        macs.go_on(26)
        macs._open_lid("mac1")()
        woke = macs.seconds
        if not mistake:
            macs.word("mac1", "knows that it is over", at=woke + 1)
        macs.go_on(9)
        assert macs.interrupts("mac1") is mistake
        macs.go_on(34)
        if mistake:
            macs.word("mac1", "speaks", at=woke + 12)
            picture.highlight = (woke, macs.seconds, "two at once")
    return picture


def the_pause(mistake: bool) -> Picture:
    """Two pauses, and a resume that has seen only one of them.

    The mistake keeps the pause in one register for all Macs, where the latest
    word counts. That is how goals are kept, so the code is there to do it.
    """

    end = (
        "The resume is the latest word, so both Macs go on. The pause made on Mac Studio is gone,"
        " although nobody lifted it."
        if mistake
        else "The resume lifts the pause it has seen. The other one stands, and now reaches the"
        " MacBook."
    )
    picture = Picture(
        "A pause made out of touch, and a resume that comes later.",
        "The MacBook is paused, and Mac Studio with it. Mac Studio loses its network and is paused"
        f" again. The MacBook resumes. Then they are in touch again. {end}",
        TWO_MACS,
        frozenset({"append", "entries"}),
    )

    def paused(macs: Watched, name: str) -> bool:
        state = macs.node(name).state
        if mistake:
            return state.goal is not None and state.goal.value is not None
        return state.quiet(macs.now(name).wall_ms) is not None

    macs = Watched(picture, paused)

    def pause(name: str, pause_id: str) -> None:
        if mistake:
            _write(macs, name, "paused")
            return
        macs._at(name, lambda node, now: node.pause(pause_id, Pause("pause", now.wall_ms), now))

    macs.go_on(24)
    pause("mac1", "one")
    macs.word("mac1", "Pause")
    macs.go_on(28)
    macs._part("mac2")()
    macs.go_on(16)
    pause("mac2", "two")
    macs.word("mac2", "Pause, out of touch")
    macs.go_on(26)
    if mistake:
        _write(macs, "mac1", None)
    else:
        macs._resume("mac1")()
    macs.word("mac1", "Resume")
    macs.go_on(30)
    macs._rejoin("mac2")()
    macs._dial("mac2")()
    macs.go_on(22)
    if mistake:
        met = picture.strokes["mac2"].spans[-1][1]
        macs.go_on(34)
        picture.highlight = (met, macs.seconds, "nobody lifted this one")
    else:
        macs.word("mac1", "paused on Mac Studio", at=picture.strokes["mac1"].spans[-1][0])
        macs.go_on(34)
    return picture


def _write(macs: Watched, name: str, value: str | None) -> None:
    macs._at(name, lambda node, now: node.share(Shared(goal=Written(value, node.stamp(now))), now))


def _nothing() -> AbstractContextManager[None]:
    return nullcontext()


SCENES: dict[str, Callable[[bool], Picture]] = {"lid": the_lid, "pause": the_pause}


# -- drawing ------------------------------------------------------------------

WIDTH, MARGIN = 760, 14
HEAD, GAP, FOOT = 40, 78, 38

FORM = """
text{font:500 14px Voice,Optima,sans-serif}path,.ring{fill:none}.relay{stroke-dasharray:1 3}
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
    """The picture as SVG, with its own letters in it.

    What lies on the highlight is drawn once more, in inks that can be read there.
    """

    lanes = list(picture.lanes)
    height = HEAD + GAP * (len(lanes) - 1) + FOOT
    levels = {lane: HEAD + GAP * place for place, lane in enumerate(lanes)}
    scale = (WIDTH - 2 * MARGIN) / picture.length

    def across(seconds: float) -> str:
        return _short(min(WIDTH, MARGIN + seconds * scale))

    def line(kind: str, lane: str, spans: Iterable[Sequence[float]]) -> str:
        path = "".join(f"M{across(a)} {levels[lane]}H{across(b)}" for a, b in spans)
        return f'<path class="{kind}" d="{path}"/>' if path else ""

    def word(lane: str, x: str, text: str, middle: bool = False) -> str:
        # Letters pass between the lines, so the outside of the outer ones is free.
        y = levels[lane] + (22 if lane == lanes[-1] else -10)
        anchor = ' text-anchor="middle"' if middle else ""
        return f'<text class="word" x="{x}" y="{y}"{anchor}>{escape(text)}</text>'

    parts = []
    for lane in lanes:
        path, reached = "", "0"
        asleep = picture.asleep[lane].spans if lane in picture.asleep else []
        for begins, ends in asleep:
            path += f"M{reached} {levels[lane]}H{across(begins)}"
            reached = across(ends)
        kind = "relay" if lane == "relay" else "lane"
        parts.append(f'<path class="{kind}" d="{path}M{reached} {levels[lane]}H{WIDTH}"/>')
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
    parts += [word(lane, str(MARGIN), name) for lane, name in picture.lanes.items()]
    parts += [word(said.lane, across(said.at), said.text, said.middle) for said in picture.words]
    texts = [*picture.lanes.values(), *(said.text for said in picture.words)]
    style = FORM + _inks(colours)
    drawn = "".join(parts)
    if picture.highlight:
        begins, ends, text = picture.highlight
        texts.append(text)
        style += _inks(on_mark, ".lit ")
        band = (
            f'<rect x="{across(begins)}" y="10" width="{_short((ends - begins) * scale)}"'
            f' height="{height - 12}"'
        )
        drawn += (
            f'{band} fill="{colours["mark"]}"/><clipPath id="band">{band}/></clipPath>'
            f'<g class="lit" clip-path="url(#band)">{drawn}'
            f"{word(lanes[-1], across((begins + ends) / 2), text, middle=True)}</g>"
        )
    face = f"@font-face{{font-family:Voice;src:url(data:font/woff;base64,{_letters(texts)})}}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}"'
        f' width="{WIDTH}" height="{height}" role="img" aria-labelledby="title told">'
        f'<title id="title">{escape(picture.title)}</title>'
        f'<desc id="told">{escape(picture.told)}</desc>'
        f"<style>{face}{style}</style>{drawn}</svg>\n"
    )


def _short(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _letters(texts: Iterable[str]) -> str:
    return _cut_font("".join(sorted(set("".join(texts)))))


@functools.lru_cache
def _cut_font(letters: str) -> str:
    """Only the letters a picture needs, at the one weight it uses."""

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
    cutter.populate(text=letters)
    cutter.subset(font)
    font.flavor = "woff"
    raw = io.BytesIO()
    font.save(raw)
    return base64.b64encode(raw.getvalue()).decode()


# -- files --------------------------------------------------------------------


def outputs() -> dict[Path, str]:
    palettes = yaml.safe_load(SOURCE.read_text())["palette"]
    colours = {
        time: {name: hex_colour(oklch) for name, oklch in palette.items()}
        for time, palette in palettes.items()
    }
    files, day = {}, colours["day"]
    for name, scene in SCENES.items():
        for mistake in (True, False):
            picture = scene(mistake)
            for time, suffix in (("day", ""), ("night", "-dark")):
                file = PICTURES / f"{name}{'-mistake' if mistake else ''}{suffix}.svg"
                files[file] = draw(picture, colours[time], {**day, "ink_2": day["ink"]})
    return files


def is_current(path: Path, text: str) -> bool:
    """Whether a file shows this picture. The font in it may be packed differently
    on another computer, and says nothing that the words do not."""

    font = re.compile(r"base64,[^)]*")
    return path.exists() and font.sub("", path.read_text()) == font.sub("", text)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare")
    check = parser.parse_args(arguments).check
    stale = []
    for path, text in outputs().items():
        if is_current(path, text):
            continue
        stale.append(path)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    for path in stale:
        print(f"{'out of date' if check else 'wrote'}: {path.relative_to(ROOT)}")
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
