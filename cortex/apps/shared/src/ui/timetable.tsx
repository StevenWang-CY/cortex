import type { Lane, Timetable as Table, Underline } from "../generated/cortex_schemas";
import { clock } from "./clock";
import { type Drawing, layOut, shapeOf } from "./geometry";
import { lengthOf } from "./measure";
import type { reasonsOf } from "./reasons";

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

/** So far apart are words that stand beside one another, at least. */
const APART = 8;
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
    /** Cortex is paused: the marker parts into two bars, as on a pause key. The day's line ends at the first, and the second stands where the pause is over. */
    held?: boolean;
    /** Let the line draw itself, and each ring come with it. For the first look of the day. */
    draw?: boolean;
    /** Writes under a stretch why it is underlined. Without it only the pointer is told, because more than one may be looking. */
    reasons?: typeof reasonsOf;
    /** Macs whose names may not be written yet. There is room for them, so no line moves once they may. */
    unsaid?: readonly Lane[];
}

export function heightOf(size: Size, lanes: number): number {
    const { gap, head, foot } = SIZES[size];
    return head + gap * Math.max(0, lanes - 1) + foot;
}

export function Timetable({ table, width, size, margin = 0, hours24 = true, held = false, draw = false, reasons, unsaid = [] }: Props) {
    const { gap, stroke, under, band, ring, head, hours, names } = SIZES[size], lanes = table.lanes ?? [];
    const drawing = layOut(table, {
        width, top: head, gap, left: margin, right: margin, stroke, under,
        names: names ? [...lanes, ...unsaid].map(({ label }) => lengthOf(label)) : [],
    });
    const height = heightOf(size, drawing.lanes.length);
    const top = hours ? 24 : 0;
    const bottom = height - (names ? 8 : 0);
    const now = band ? drawing.now : null, bar = band * BAR;
    // Where that is over which was agreed on. The second bar of a pause stands there, but never nearer to the first than on a pause key.
    const end = now === null || !drawing.agreed ? null : Math.max(drawing.agreed[0], held ? now + bar : now);
    // What goes on for longer than the page is wide runs out of it, as the Macs' lines do.
    const over = end !== null && end <= width && drawing.agreed ? timeOver(held ? end + bar / 2 : end, drawing.agreed[1], width) : null;
    const from = (at: number): string => clock(at, hours24);
    // On the bars of a pause a ring would be a keyhole. One of that very moment stands to the left of them.
    const free = now !== null && held ? now - bar - 1.7 * ring : Infinity;
    const marks = drawing.marks.map(([x, y]) => [Math.min(x, free), y - gap * 0.27] as const);
    const stays = (
        <>
            <path class="stay" d={shapeOf(drawing.bodies)} />
            <path class="under" d={drawing.underlined.map(([from, to, y]) => `M${from} ${crisp(y)}H${to}`).join("")} />
        </>
    );
    const rings = ring > 0 && marks.map(([x, y], index) => (
        <circle key={index} class="spoke" cx={x} cy={y} r={ring} stroke-width={ring * 0.42} />
    ));
    const ends = drawing.lines.flat().map(([x]) => x), first = Math.min(...ends), last = Math.max(...ends);
    return (
        <svg class={`day ${size}`} role="img" aria-label={table.spoken} width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
            {band > 0 && <path class="hour" d={drawing.ticks.map(([x]) => `M${crisp(x)} ${top}V${bottom}`).join("")} />}
            {hours && written(drawing.ticks, over).map(([x, label]) => <text key={label} x={x} y={13} text-anchor="middle">{label}</text>)}
            {hours && over && <text class="until" x={over.x} y={13} text-anchor="middle">{over.time}</text>}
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
                    <div class="veil" style={{ width: `${last + NEAR}px`, "--way": `${last - first}px` }}>
                        <svg width={width} height={height}>{stays}{rings}</svg>
                    </div>
                </foreignObject>
            ) : stays}
            {now !== null && held && <path class="held" d={[now - bar, end ?? now + bar].map((x) => `M${x} ${top}h${bar}V${bottom}h${-bar}Z`).join("")} />}
            {now !== null && !held && end !== null && (
                <>
                    <path class="ahead" d={`M${Math.min(now + band / 2, end)} ${drawing.lanes[Math.max(0, lanes.findIndex(({ here }) => here))]}H${Math.min(end, width)}`} stroke-width={stroke} />
                    {over && <path class="end" d={`M${crisp(end)} ${top}V${bottom}`} />}
                </>
            )}
            {!draw && rings}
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
            {reasons?.(drawing, SIZES[size]).map(({ text, x, y }) => <text key={`${x} ${y}`} class="why" x={x} y={y}>{text}</text>)}
        </svg>
    );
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

/** The time at which something is over, and the middle of its words. */
interface Over {
    readonly time: string;
    readonly x: number;
}

/** Over its line, and whole even if that is the last one. */
function timeOver(x: number, time: string, width: number): Over {
    return { time, x: Math.min(x, width - (APART + lengthOf(time, "--hour")) / 2) };
}

/** The hours that are written. Every hour has its line, but one that would touch the time at which something is over gives way to that. */
function written(ticks: Drawing["ticks"], over: Over | null): Drawing["ticks"] {
    const every = sparse(ticks), touches = (x: number, label: string): boolean =>
        over !== null && Math.abs(x - over.x) < (lengthOf(label, "--hour") + lengthOf(over.time, "--hour")) / 2 + APART;
    return ticks.filter(([x, label], index) => index % every === 0 && !touches(x, label));
}

/** Where their numbers would touch, only every second hour has a number, or every third. */
function sparse(ticks: Drawing["ticks"]): number {
    const [first, second] = ticks;
    if (!first || !second) return 1;
    const widest = Math.max(...ticks.map(([, label]) => lengthOf(label, "--hour")));
    return Math.max(1, Math.ceil((widest + APART) / (second[0] - first[0])));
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
