"""A day as the app draws it on a whole page."""

from __future__ import annotations

from html import escape

from cortex.libs.design.timetable import Frame, lay_out
from cortex.libs.schemas.views import Timetable
from cortex.scripts.generate_view_contracts import CALENDAR, ORDINARY
from cortex.scripts.pictures.ink import SUFFIX, inks, letters
from cortex.services.presentation.day import compose_day

STROKE = 8


def drawing(table: Timetable, frame: Frame) -> tuple[float, str]:
    """The same picture as ``timetable.tsx``: its height, and its parts."""

    drawn = lay_out(table, frame)
    height = frame.top + frame.gap * (len(drawn.lanes) - 1) + 44
    hours = "".join(f"M{x:g} 24V{height - 8:g}" for x, _ in drawn.ticks)
    lanes = "".join(f"M0 {y:g}H{frame.width:g}" for y in drawn.lanes)
    stays = "".join("M" + "L".join(f"{x:g} {y:g}" for x, y in line) for line in drawn.lines)
    parts = [f'<path class="hour" d="{hours}"/>']
    parts += [
        f'<text x="{x:g}" y="13" text-anchor="middle">{escape(hour)}</text>'
        for x, hour in drawn.ticks
    ]
    if drawn.now is not None:
        parts.append(
            f'<rect class="now" x="{drawn.now - 6.4:g}" y="24" width="12.8" height="{height - 32:g}"/>'
        )
    parts.append(f'<path class="lane" d="{lanes}"/>')
    parts += [
        f'<text class="name" x="{frame.width - frame.right:g}" y="{y + 22:g}" text-anchor="end">'
        f"{escape(lane.label if lane.note is None else f'{lane.label}, {lane.note}')}</text>"
        for y, lane in zip(drawn.lanes, table.lanes, strict=True)
    ]
    parts.append(f'<path class="stay" d="{stays}" stroke-width="{STROKE}"/>')
    parts += [
        f'<circle class="spoke" cx="{x:g}" cy="{y - 0.27 * frame.gap:g}" r="5" stroke-width="2.1"/>'
        for x, y in drawn.marks
    ]
    return height, "".join(parts)


def pictures() -> dict[str, str]:
    """An ordinary day, for the top of the README."""

    table = compose_day(ORDINARY, CALENDAR, rev=1).table
    frame = Frame(width=1200, top=62, gap=84, left=40, right=40)
    height, parts = drawing(table, frame)
    words = [*(tick.label for tick in table.ticks)]
    words += [f"{lane.label}, {lane.note or ''}" for lane in table.lanes]
    files = {}
    for time, ink in inks().items():
        style = (
            f"text{{font:500 15px Voice,Optima,sans-serif;fill:{ink['ink_3']}}}path{{fill:none}}"
            f".hour{{stroke:{ink['rule']}}}.lane{{stroke:{ink['lane']}}}.now{{fill:{ink['mark']}}}"
            f".stay{{stroke:{ink['ink']};stroke-linejoin:round}}"
            f".spoke{{fill:none;stroke:{ink['ink']}}}"
        )
        files[f"day{SUFFIX[time]}.svg"] = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {frame.width:g} {height:g}"'
            f' width="{frame.width:g}" height="{height:g}" role="img" aria-label="{escape(table.spoken)}">'
            f"<style>{letters(words)}{style}</style>{parts}</svg>\n"
        )
    return files
