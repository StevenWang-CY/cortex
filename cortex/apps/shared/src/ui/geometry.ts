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

/** Beside a change of Macs the line grows wider by no more than this for each pixel. On a stay of a few minutes its weight would be a thorn. */
export const STEEP = 0.25;
/** At most this share of the width is for the names of the Macs. They stand before the lines, as the stations of a printed timetable do. */
export const NAMES = 0.24;
/** However wide a page is, a name has no more pixels than this. */
export const LONGEST = 160;
/** Between the longest name and the lines. */
export const BEFORE = 12;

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
    /** How long the name of each Mac is, where they are written. One Mac alone needs none. */
    readonly names?: readonly number[];
}

export interface Drawing {
    /** Where the lines of the Macs begin: at the edge of the page, or after their names. They run out of the page at the other side. */
    readonly begin: number;
    /** So long can a name be. The rest of a longer one is cut. */
    readonly room: number;
    /** Where the first moment of the table is, and where the last. */
    readonly hours: readonly [first: number, last: number];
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
    /** Where that is over which was agreed on, and its time. */
    readonly agreed: readonly [x: number, label: string] | null;
}

export function layOut(table: Timetable, frame: Frame): Drawing {
    const longest = Math.max(0, ...frame.names ?? []);
    const named = (table.lanes?.length ?? 0) > 1 && longest > 0;
    const room = named ? Math.ceil(Math.min(longest, NAMES * frame.width, LONGEST)) : 0;
    const begin = named ? (frame.left ?? 0) + room + BEFORE : 0;
    const left = named ? begin : frame.left ?? 0, right = frame.width - (frame.right ?? 0);
    const span = Math.max(1, table.end - table.start);
    const across = (at: number): number => left + ((at - table.start) / span) * (right - left);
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
    const now = table.now ?? null, agreed = table.agreed ?? null;
    return {
        begin,
        room,
        hours: [left, right],
        ticks: (table.ticks ?? []).map((tick) => [even(across(tick.at)), tick.label] as const),
        lanes: (table.lanes ?? []).map((_, index) => even(down(index))),
        lines,
        bodies: lines.map((line, index) => bodyOf(line, drawn[index] ?? [], frame.stroke ?? 0)),
        underlined: (frame.under ? table.underlined ?? [] : []).flatMap((part) =>
            whereIs(part, lines, drawn, across).map(([from, to]) =>
                [even(from), even(to), even(down(part.lane) + (frame.under ?? 0)), part.text] as const)),
        marks: (table.marks ?? []).map((mark) => [even(across(mark.at)), even(down(mark.lane))] as const),
        now: now === null ? null : even(across(now)),
        agreed: agreed && [even(across(agreed.at)), agreed.label],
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
    const half = width / 2;
    strokes.forEach((stroke, index) => {
        const from = line[2 * index], to = line[2 * index + 1], before = line[2 * index - 1], after = line[2 * index + 2];
        if (!from || !to) return;
        const comes = before ? turnAt(before, from, half, -1) : END, goes = after ? turnAt(to, after, half, 1) : END;
        const level = swelling(from, to, stroke.weight ?? [], comes, goes, half);
        for (const [side, edge] of [[-1, above], [1, below]] as const) {
            const one = from[0] + side * comes.cut, other = to[0] + side * goes.cut, y = from[1] + side * half;
            const points: Point[] = level.map(([x, wide]) => [x, from[1] + side * wide]);
            if (comes.cut) points.unshift([one, y]);
            if (goes.cut) points.push([other, y]);
            // A stay may be so short that on the inside there is nothing level: the two edges meet.
            for (const [x, down] of one > other ? [meeting(one, other, y, comes, goes)] : points) {
                // Between stays of a minute or two it is nearly a wall, and still never runs back.
                edge.push([Math.max(even(x), edge.at(-1)?.[0] ?? -Infinity), even(down)]);
            }
        }
    });
    return [...above, ...below.reverse()];
}

/** Where a level part meets one that leans. */
interface Turn {
    /** How far the corner below the line is behind the middle of it, and the one above before it. So both parts keep their width. */
    readonly cut: number;
    /** How far the leaning part goes across for each pixel down. */
    readonly slope: number;
    /** How far below this line that of the other Mac is, or above it, if that is negative. */
    readonly away: number;
}

/** Where the line begins or ends it is cut straight. */
const END: Turn = { cut: 0, slope: 0, away: 0 };

/** `way` is 1 if the line leaves here for the `other` point, and -1 if it comes from `one`. */
function turnAt(one: Point, other: Point, half: number, way: 1 | -1): Turn {
    const along = other[0] - one[0], down = other[1] - one[1];
    if (!down) return END;
    return { cut: (-down / (Math.sqrt(along * along + down * down) + along)) * half, slope: along / down, away: way * down };
}

/**
 * Where the edges of the way there and of the way back meet: over there, on the side of the other Mac.
 * Two walls never do, and then it is at its line.
 */
function meeting(one: number, other: number, y: number, comes: Turn, goes: Turn): Point {
    const apart = Math.abs(comes.slope - goes.slope), over = comes.away || goes.away;
    const far = Math.min(Math.abs(over), Math.abs(goes.away || over));
    const deep = Math.sign(over) * (apart ? Math.min((one - other) / apart, far) : far);
    return [one + comes.slope * deep, y + deep];
}

/**
 * How far the line reaches above and below its middle on the level part of a stay, but for the
 * corners. The weight comes slowly beside them.
 */
function swelling(
    [begin]: Point, [end]: Point, weights: readonly number[], comes: Turn, goes: Turn, half: number,
): (readonly [x: number, wide: number])[] {
    const known = weights.length > 1 ? weights : [0, 0], last = known.length - 1;
    return known.flatMap((weight, place) => {
        const x = begin + ((end - begin) * place) / last;
        const near = Math.min(comes.cut ? x - begin - Math.abs(comes.cut) : Infinity, goes.cut ? end - x - Math.abs(goes.cut) : Infinity);
        return near > 0 ? [[x, Math.min(half * (1 + (SWELL * weight) / 100), half + STEEP * near)] as const] : [];
    });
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
