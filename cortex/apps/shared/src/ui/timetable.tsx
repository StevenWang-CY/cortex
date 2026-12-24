import type { Lane, Timetable as Table, Underline } from "../generated/cortex_schemas";
import { clock } from "./clock";
import { type Drawing, layOut, shapeOf } from "./geometry";

/**
 * How a day is drawn at each size, in pixels. `head` is the middle of the first Mac's line, which is
 * one pixel thick and lies on a whole one. `stroke` is the width of the person's line where nothing
 * is said about it, `under` how far below it a stretch is underlined, `band` the width of the marker
 * and `words` how far below a line stands why it is underlined, if that has room. `names` is how far
 * below the middle of a line its name stands: capitals are as high above it as below. The desktop has
 * the same numbers.
 */
export const SIZES = {
    page: { gap: 76, stroke: 5.4, under: 8.2, band: 13, ring: 5, head: 62.5, foot: 35.5, words: 23.5, names: 4.5, hours: true },
    window: { gap: 46, stroke: 3.6, under: 6.3, band: 8, ring: 3.2, head: 46.5, foot: 27.5, words: 0, names: 4.5, hours: true },
    popup: { gap: 26, stroke: 3.1, under: 5.4, band: 7, ring: 2.8, head: 42.5, foot: 15.5, words: 0, names: 0, hours: true },
    // One of many beside each other: the lines alone.
    small: { gap: 14, stroke: 1.9, under: 0, band: 0, ring: 0, head: 6.5, foot: 7.5, words: 0, names: 0, hours: false },
} as const;

/** Between words and whatever crosses the line they stand under. */
const CLEAR = 4;
/** The same at the first and the last hour. Any nearer, and the paper around the words would cut them. */
const EDGE = 2;
/** The width of each of the two bars of a held marker, as a share of the marker. */
const BAR = 0.42;
/** So near to a ring the pointer has to come to hear what it stands for. */
const NEAR = 9;

export type Size = keyof typeof SIZES;

interface Props {
    table: Table;
    width: number;
    size: Size;
    /** Space at both ends. The Macs' lines run on to the edge, and if there are several, each has its name before it. */
    margin?: number;
    /** How the hours are written that the pointer shows. */
    hours24?: boolean;
    /** Cortex is paused: the marker is held. */
    held?: boolean;
    /** Let the line draw itself. For the first look of the day. */
    draw?: boolean;
    /** Why something is underlined is told to the pointer alone, because more than one may be looking. */
    discreet?: boolean;
    /** Macs whose names may not be written yet. There is room for them, so no line moves once they may. */
    unsaid?: readonly Lane[];
}

export function heightOf(size: Size, lanes: number): number {
    const { gap, head, foot } = SIZES[size];
    return head + gap * Math.max(0, lanes - 1) + foot;
}

export function Timetable({ table, width, size, margin = 0, hours24 = true, held = false, draw = false, discreet = false, unsaid = [] }: Props) {
    const { gap, stroke, under, band, ring, head, hours, names, words } = SIZES[size], lanes = table.lanes ?? [];
    const drawing = layOut(table, {
        width, top: head, gap, left: margin, right: margin, stroke, under,
        names: names ? [...lanes, ...unsaid].map(({ label }) => lengthOf(label)) : [],
    });
    const height = heightOf(size, drawing.lanes.length);
    const top = hours ? 24 : 0;
    const bottom = height - (names ? 8 : 0);
    const now = band ? drawing.now : null;
    const every = hours ? sparse(drawing.ticks) : 1;
    const from = (at: number): string => clock(at, hours24);
    // On the bars of a pause a ring would be a keyhole. One of that very moment stands to the left of them.
    const free = now !== null && held ? now - band * BAR - 1.7 * ring : Infinity;
    const marks = drawing.marks.map(([x, y]) => [Math.min(x, free), y - gap * 0.27] as const);
    const stays = (
        <>
            <path class="stay" d={shapeOf(drawing.bodies)} />
            <path class="under" d={drawing.underlined.map(([from, to, y]) => `M${from} ${crisp(y)}H${to}`).join("")} />
        </>
    );
    return (
        <svg class={`day ${size}`} role="img" aria-label={table.spoken} width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
            {band > 0 && <path class="hour" d={drawing.ticks.map(([x]) => `M${crisp(x)} ${top}V${bottom}`).join("")} />}
            {hours && drawing.ticks.map(([x, label], index) => index % every === 0 && (
                <text key={label} x={x} y={13} text-anchor="middle">{label}</text>
            ))}
            {now !== null && !held && <rect class="now" x={now - band / 2} width={band} y={top} height={bottom - top} />}
            <path class="lane" d={drawing.lanes.map((y) => `M${drawing.begin} ${crisp(y)}H${width}`).join("")} />
            {drawing.begin > 0 && lanes.map(({ label, here }, index) => {
                const name = cut(label, drawing.room);
                return name && (
                    <text key={index} class={here ? "name here" : "name"} x={margin} y={(drawing.lanes[index] ?? 0) + names}>
                        {name}
                        {name !== label && <title>{label}</title>}
                    </text>
                );
            })}
            {draw ? (
                <foreignObject x="0" y="0" width={width} height={height}>
                    <div class="veil">
                        <svg width={width} height={height}>{stays}</svg>
                    </div>
                </foreignObject>
            ) : stays}
            {now !== null && held && <path class="held" d={bars(now, band, top, bottom)} />}
            {ring > 0 && marks.map(([x, y], index) => (
                <circle key={index} class="spoke" cx={x} cy={y} r={ring} stroke-width={ring * 0.42} />
            ))}
            {underlinedIn(table, drawing).map(([part, begin, end, y]) => (
                <rect key={part.start} class="near" x={begin} width={end - begin} y={y - under - NEAR} height={under + 2 * NEAR}>
                    <title>{`${from(part.start)} to ${from(part.end)}, ${part.text}.`}</title>
                </rect>
            ))}
            {ring > 0 && marks.map(([x, y], index) => (
                <circle key={index} class="near" cx={x} cy={y} r={NEAR}>
                    <title>{`Cortex spoke at ${from(table.marks?.[index]?.at ?? 0)}.`}</title>
                </circle>
            ))}
            {words > 0 && !discreet && reasonsOf(drawing, SIZES[size]).map(({ text, x, y }) => <text key={`${x} ${y}`} class="why" x={x} y={y}>{text}</text>)}
        </svg>
    );
}

/** The marker, held: it parts into two bars, as on a pause key. The day's line ends at the first. */
function bars(now: number, band: number, top: number, bottom: number): string {
    return [now - band * BAR, now + band * BAR]
        .map((x) => `M${x} ${top}h${band * BAR}V${bottom}h${-band * BAR}Z`)
        .join("");
}

/** What is underlined, each time with where that is drawn. What was at no line is not drawn. */
function underlinedIn(table: Table, { underlined }: Drawing): (readonly [part: Underline, from: number, to: number, y: number])[] {
    let rest: readonly Underline[] = table.underlined ?? [];
    return underlined.flatMap(([from, to, y, why]) => {
        const at = rest.findIndex(({ text }) => text === why), part = rest[at];
        rest = rest.slice(at + 1);
        return part ? [[part, from, to, y] as const] : [];
    });
}

/** Every hour has its line. Where their numbers would touch, only every second one has a number, or every third. */
function sparse(ticks: Drawing["ticks"]): number {
    const [first, second] = ticks;
    if (!first || !second) return 1;
    const widest = Math.max(...ticks.map(([, label]) => lengthOf(label, "--hour")));
    return Math.max(1, Math.ceil((widest + 2 * CLEAR) / (second[0] - first[0])));
}

type Look = (typeof SIZES)[Size];
type Span = readonly [from: number, to: number];

/** Why something is underlined, and where that begins. */
interface Reason {
    readonly text: string;
    readonly x: number;
    readonly y: number;
}

function reasonsOf(drawing: Drawing, look: Look): Reason[] {
    const found: Reason[] = [], [left, right] = drawing.hours;
    for (const lane of drawing.lanes) {
        const taken = inTheWay(drawing, lane, look);
        for (const [from, to, at, text] of drawing.underlined) {
            if (at <= lane || at >= lane + look.gap) continue;
            const long = lengthOf(text), x = beside(from, to, long, free(taken, left + EDGE, right - EDGE));
            if (x === undefined) continue;
            found.push({ text, x, y: lane + look.words });
            taken.push([x, x + long]);
        }
    }
    return found;
}

/** Where the way to another Mac, or the marker, passes the words below this line. */
function inTheWay(drawing: Drawing, lane: number, { band, words }: Look): Span[] {
    const spans: Span[] = drawing.now === null ? [] : [[drawing.now - band / 2, drawing.now + band / 2]];
    for (const line of drawing.lines) {
        line.forEach((one, index) => {
            const other = line[index + 1];
            if (!other || one[1] === other[1] || Math.min(one[1], other[1]) !== lane) return;
            // From this line down to the other Mac's, wherever the person came from.
            const [above, below] = one[1] === lane ? [one, other] : [other, one];
            const at = (depth: number): number => above[0] + (below[0] - above[0]) * Math.min(1, depth / (below[1] - lane));
            const [begin, end] = [at(words - 12), at(words + 5)];
            spans.push([Math.min(begin, end), Math.max(begin, end)]);
        });
    }
    return spans;
}

/** What the spans leave between two margins, with some air beside them. */
function free(taken: readonly Span[], left: number, right: number): Span[] {
    const gaps: Span[] = [];
    let at = left;
    for (const [begin, end] of [...taken].sort(([one], [other]) => one - other)) {
        gaps.push([at, Math.min(begin - CLEAR, right)]);
        at = Math.max(at, end + CLEAR);
    }
    gaps.push([at, right]);
    return gaps.filter(([begin, end]) => end > begin);
}

/**
 * Where the words for a stretch begin: with it, or so that they end with it. If something is in the
 * way at that very point, the marker for one, they stand as near to the beginning as they can, but
 * always under a part of the stretch. Where nothing has room there are no words: the day's own
 * sentence has them.
 */
function beside(from: number, to: number, long: number, gaps: readonly Span[]): number | undefined {
    const near = gaps.filter(([begin, end]) => begin < to && end > from);
    return [from, to - long, ...near.map(([begin, end]) => Math.min(Math.max(from, begin), end - long))]
        .find((x) => near.some(([begin, end]) => begin <= x && x + long <= end));
}

let ruler: CanvasRenderingContext2D | null | undefined;

/** How long words are in these letters. Where nothing can measure them, Chinese letters count twice. */
function lengthOf(words: string, letters: "--label" | "--hour" = "--label"): number {
    ruler ??= document.createElement("canvas").getContext("2d");
    if (!ruler) return [...words].reduce((sum, letter) => sum + (letter > "\u2e7f" ? 14 : 7), 0);
    ruler.font = getComputedStyle(document.documentElement).getPropertyValue(letters);
    return ruler.measureText(words).width;
}

/** As much of these words as has room, and three dots if that is not all. */
function cut(words: string, room: number): string {
    if (lengthOf(words) <= room) return words;
    const letters = [...words];
    while (letters.length > 1 && lengthOf(`${letters.join("").trimEnd()}…`) > room) letters.pop();
    return `${letters.join("").trimEnd()}…`;
}

/** One-pixel lines sit on the pixel. */
function crisp(value: number): number {
    return Math.floor(value) + 0.5;
}
