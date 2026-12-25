"""A day as the app draws it on a whole page."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from html import escape
from typing import Literal

from cortex.libs.design.timetable import Frame, lay_out
from cortex.libs.schemas.views import Timetable
from cortex.scripts.generate_view_contracts import CALENDAR, FRAMES, ORDINARY
from cortex.scripts.pictures.ink import SUFFIX, inks, letters, width
from cortex.services.presentation.day import compose_day

SIZE = 15
"""Of the letters in the README, where a picture is often shown smaller than it is."""
TOP, FOOT, WORDS = 24, 8, 23.5
"""Where the lines of the hours begin, how far above the end of the picture they stop, and how far
below a line stands why it is underlined."""


@dataclass(frozen=True, slots=True)
class _Look:
    band: float
    """How wide the marker is."""
    ring: float
    below: float
    """From the last line to the end of the picture."""
    whys: bool
    """There is room for why something is underlined."""


_LOOKS = {"page": _Look(13, 5, 43.5, True), "window": _Look(8, 3.2, 35.5, False)}
"""As in ``timetable.tsx``."""

_AIR = 5
"""Around words that stand on the line of an hour. It is interrupted there."""


def drawing(
    table: Timetable, frame: Frame, *, size: int = SIZE, of: Literal["page", "window"] = "page"
) -> tuple[float, str]:
    """The same picture as ``timetable.tsx``: its height, and its parts. The letters have to be of
    this ``size``, and the lines are as strong as those ``of`` a page, or of a window."""

    page, look = FRAMES[of], _LOOKS[of]
    drawn = lay_out(table, replace(
        frame, stroke=page.stroke, under=page.under, names=[width(lane.label, size) for lane in table.lanes],
    ))  # fmt: skip
    height = frame.top + frame.gap * (len(drawn.lanes) - 1) + look.below
    reasons = [(x, y - page.under + WORDS, why) for x, _, y, why in drawn.underlined if look.whys]
    hours = "".join(
        f"M{x:g} {begin:g}V{end:g}"
        for x, _ in drawn.ticks
        for begin, end in _between(
            TOP, height - FOOT, [y for at, y, why in reasons if at - _AIR < x < at + width(why, size) + _AIR],
            size,
        )
    )
    lanes = "".join(f"M{drawn.begin:g} {y:g}H{frame.width:g}" for y in drawn.lanes)
    stays = "".join("M" + "L".join(f"{x:g} {y:g}" for x, y in body) + "Z" for body in drawn.bodies)
    under = "".join(f"M{x:g} {int(y) + 0.5:g}H{to:g}" for x, to, y, _ in drawn.underlined)
    parts = [f'<path class="hour" d="{hours}"/>']
    parts += [
        f'<text x="{x:g}" y="13" text-anchor="middle">{escape(hour)}</text>'
        for x, hour in drawn.ticks
    ]
    if drawn.now is not None:
        parts.append(
            f'<rect class="now" x="{drawn.now - look.band / 2:g}" y="{TOP}" width="{look.band:g}"'
            f' height="{height - FOOT - TOP:g}"/>'
        )
    parts.append(f'<path class="lane" d="{lanes}"/>')
    parts += [
        f'<text class="name{" here" if lane.here else ""}" x="{frame.left:g}" y="{y + 0.32 * size:g}">'
        f"{escape(lane.label)}</text>"
        for y, lane in zip(drawn.lanes, table.lanes, strict=True) if drawn.begin
    ]
    parts.append(f'<path class="stay" d="{stays}"/><path class="under" d="{under}"/>')
    parts += [f'<text class="why" x="{x:g}" y="{y:g}">{escape(why)}</text>' for x, y, why in reasons]
    parts += [
        f'<circle class="spoke" cx="{x:g}" cy="{y - 0.27 * frame.gap:g}" r="{look.ring:g}"'
        f' stroke-width="{0.42 * look.ring:g}"/>'
        for x, y in drawn.marks
    ]
    return height, "".join(parts)


def _between(top: float, end: float, words: Sequence[float], size: int) -> Iterator[tuple[float, float]]:
    """A line from above to below, without the parts where words of this size stand. A picture in a
    README does not know its ground, so it cannot lay any paper behind them."""

    for base in sorted(words):
        yield top, base - size
        top = base + 0.3 * size + _AIR / 2
    yield top, end


def pictures() -> dict[str, str]:
    """An ordinary day, for the top of the README. Its names begin where the text of the page does."""

    table = compose_day(ORDINARY, CALENDAR, rev=1).table
    frame = Frame(width=1200, top=62.5, gap=84, right=40)
    height, parts = drawing(table, frame)
    words = [*(tick.label for tick in table.ticks)]
    words += [lane.label for lane in table.lanes]
    words += [part.text for part in table.underlined]
    files = {}
    for time, ink in inks().items():
        style = (
            f"text{{font:500 {SIZE}px Voice,Optima,sans-serif;fill:{ink['ink_3']}}}path{{fill:none}}"
            f".hour{{stroke:{ink['rule']}}}.lane{{stroke:{ink['lane']}}}.now{{fill:{ink['mark']}}}"
            f".stay{{fill:{ink['ink']}}}.under{{stroke:{ink['ink']}}}.here,.why{{fill:{ink['ink_2']}}}"
            f".spoke{{fill:none;stroke:{ink['ink']}}}"
        )
        files[f"day{SUFFIX[time]}.svg"] = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {frame.width:g} {height:g}"'
            f' width="{frame.width:g}" height="{height:g}" role="img" aria-label="{escape(table.spoken)}">'
            f"<style>{letters(words)}{style}</style>{parts}</svg>\n"
        )
    return files
