/**
 * Where the lines of a day go. The twin of `cortex/libs/design/timetable.py`;
 * `contracts/timetable.json` holds both to the same points.
 */
import type { Timetable } from "../generated/cortex_schemas";

/** Turning up at another Mac within this time is one movement, not a break. */
export const JOIN_MS = 45 * 60_000;
/** How far a change of Macs leans at the least, as a share of its height. */
export const LEAN = 0.6;
/** A stay of a few minutes still has to be seen. */
export const SHORTEST = 2;

export type Point = readonly [x: number, y: number];

/** The space there is, in pixels. `top` is the height of the first Mac's line. */
export interface Frame {
    readonly width: number;
    readonly top: number;
    readonly gap: number;
    readonly left?: number;
    readonly right?: number;
}

export interface Drawing {
    readonly ticks: readonly (readonly [x: number, label: string])[];
    readonly lanes: readonly number[];
    readonly lines: readonly (readonly Point[])[];
    readonly marks: readonly Point[];
    readonly now: number | null;
}

export function layOut(table: Timetable, frame: Frame): Drawing {
    const span = Math.max(1, table.end - table.start);
    const left = frame.left ?? 0;
    const room = frame.width - left - (frame.right ?? 0);
    const across = (at: number): number => left + ((at - table.start) / span) * room;
    const down = (lane: number): number => frame.top + lane * frame.gap;

    const lines: Point[][] = [];
    let lane = -1;
    let begun = 0;
    let ended = 0;
    let endedAt = 0;
    for (const stroke of table.strokes ?? []) {
        let start = across(stroke.start);
        const end = Math.max(across(stroke.end), start + SHORTEST);
        const line = lines[lines.length - 1];
        if (line && stroke.lane !== lane && stroke.start - endedAt <= JOIN_MS) {
            const short = LEAN * frame.gap * Math.abs(stroke.lane - lane) - (start - ended);
            if (short > 0) {
                ended -= Math.min(short / 2, (ended - begun) / 2);
                start += Math.min(short / 2, (end - start) / 2);
                line[line.length - 1] = [even(ended), even(down(lane))];
            }
        } else {
            lines.push([]);
        }
        lane = stroke.lane;
        begun = start;
        ended = end;
        endedAt = stroke.end;
        lines[lines.length - 1]?.push([even(start), even(down(lane))], [even(end), even(down(lane))]);
    }
    const now = table.now ?? null;
    return {
        ticks: (table.ticks ?? []).map((tick) => [even(across(tick.at)), tick.label] as const),
        lanes: (table.lanes ?? []).map((_, index) => even(down(index))),
        lines,
        marks: (table.marks ?? []).map((mark) => [even(across(mark.at)), even(down(mark.lane))] as const),
        now: now === null ? null : even(across(now)),
    };
}

/** An SVG path through the points of every line. */
export function pathOf(lines: Drawing["lines"]): string {
    return lines.map((line) => line.map(([x, y], index) => `${index ? "L" : "M"}${x} ${y}`).join("")).join("");
}

/** Hundredths of a pixel. */
function even(value: number): number {
    return Math.floor(value * 100 + 0.5) / 100;
}
