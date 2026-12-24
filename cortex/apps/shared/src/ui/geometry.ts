/**
 * Where the lines of a day go. The twin of `cortex/libs/design/timetable.py`;
 * `contracts/timetable.json` holds both to the same points.
 */
import type { Stroke, Timetable, Underline } from "../generated/cortex_schemas";

/** Turning up at another Mac within this time is one movement, not a break. */
export const JOIN_MS = 45 * 60_000;
/** How far a change of Macs leans at the least, as a share of its height. */
export const LEAN = 0.6;
/** A stay of a few minutes still has to be seen. */
export const SHORTEST = 2;
/** Where the focus was deepest, the line is wider by so many of its widths. */
export const SWELL = 1.5;

export type Point = readonly [x: number, y: number];

/** The space there is, in pixels. `top` is the height of the first Mac's line. */
export interface Frame {
    readonly width: number;
    readonly top: number;
    readonly gap: number;
    readonly left?: number;
    readonly right?: number;
    /** How wide the person's line is where nothing is said about it. */
    readonly stroke?: number;
    /** How far below the middle of it a stretch is underlined. 0 where there is no room. */
    readonly under?: number;
}

export interface Drawing {
    readonly ticks: readonly (readonly [x: number, label: string])[];
    readonly lanes: readonly number[];
    /** Where the person went: through the middle of their line. */
    readonly lines: readonly (readonly Point[])[];
    /** The same lines with their width: once around each, to be filled. */
    readonly bodies: readonly (readonly Point[])[];
    /** From where to where, how far down, and why. */
    readonly underlined: readonly (readonly [from: number, to: number, y: number, why: string])[];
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
    const drawn: Stroke[][] = [];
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
            drawn.push([]);
        }
        drawn[drawn.length - 1]?.push(stroke);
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
        bodies: lines.map((line, index) => bodyOf(line, drawn[index] ?? [], frame.stroke ?? 0)),
        underlined: (frame.under ? table.underlined ?? [] : []).flatMap((part) =>
            whereIs(part, lines, drawn, across).map(([from, to]) =>
                [even(from), even(to), even(down(part.lane) + (frame.under ?? 0)), part.text] as const)),
        marks: (table.marks ?? []).map((mark) => [even(across(mark.at)), even(down(mark.lane))] as const),
        now: now === null ? null : even(across(now)),
    };
}

/** An SVG path through the points of every line. */
export function pathOf(lines: Drawing["lines"]): string {
    return lines.map((line) => line.map(([x, y], index) => `${index ? "L" : "M"}${x} ${y}`).join("")).join("");
}

/** The same around every body, to be filled. */
export function shapeOf(bodies: Drawing["bodies"]): string {
    return bodies.map((body) => `${pathOf([body])}Z`).join("");
}

/**
 * Once around a line. Every stay is level, from one point of the line to the next, and
 * between two stays the line leans over to the other Mac. There it says nothing about how
 * somebody stayed, so it has its usual width.
 */
function bodyOf(line: readonly Point[], strokes: readonly Stroke[], width: number): Point[] {
    const above: Point[] = [];
    const below: Point[] = [];
    strokes.forEach((stroke, index) => {
        const from = line[2 * index], to = line[2 * index + 1];
        if (!from || !to) return;
        const before = line[2 * index - 1], after = line[2 * index + 2];
        const [start, y] = from, [end] = to, weights = (stroke.weight?.length ?? 0) > 1 ? stroke.weight ?? [] : [0, 0];
        const last = weights.length - 1;
        const step = (end - start) / last;
        weights.forEach((weight, place) => {
            const leans = place === 0 && before ? [before, from] as const : place === last && after ? [to, after] as const : null;
            const x = start + ((end - start) * place) / last;
            const half = (width * (1 + (SWELL * (leans ? 0 : weight)) / 100)) / 2;
            // On a stay of a few minutes the cut goes no farther than its middle.
            const cut = leans ? Math.max(-step / 2, Math.min(slantOf(...leans) * half, step / 2)) : 0;
            above.push([even(x - cut), even(y - half)]);
            below.push([even(x + cut), even(y + half)]);
        });
    });
    return [...above, ...below.reverse()];
}

/** How a corner is cut where a level part meets the one that leans, so that both keep their width. */
function slantOf(one: Point, other: Point): number {
    const along = other[0] - one[0], down = other[1] - one[1];
    return along <= 0 ? 0 : -down / (Math.sqrt(along * along + down * down) + along);
}

/** From where to where a stretch is seen: no farther than the line is level there. */
function whereIs(
    part: Underline, lines: readonly Point[][], drawn: readonly Stroke[][], across: (at: number) => number,
): [from: number, to: number][] {
    const begins: number[] = [];
    const ends: number[] = [];
    lines.forEach((line, number) => drawn[number]?.forEach((stroke, index) => {
        const from = line[2 * index], to = line[2 * index + 1];
        if (!from || !to || stroke.lane !== part.lane || stroke.start >= part.end || part.start >= stroke.end) return;
        begins.push(Math.max(across(part.start), from[0]));
        ends.push(Math.min(across(part.end), to[0]));
    }));
    if (!begins.length) return [];
    const begin = Math.min(...begins);
    return [[begin, Math.max(...ends, begin + SHORTEST)]];
}

/** Hundredths of a pixel. */
function even(value: number): number {
    return Math.floor(value * 100 + 0.5) / 100;
}
