import type { Timetable as Table } from "../generated/cortex_schemas";
import { type Drawing, layOut, pathOf } from "./geometry";

/** How a day is drawn at each size. All lengths in pixels. */
const SIZES = {
    page: { gap: 76, stroke: 8, ring: 5, head: 62, foot: 36, hours: true, names: true, notes: true, marker: true },
    window: { gap: 46, stroke: 5, ring: 3.2, head: 46, foot: 28, hours: true, names: true, notes: false, marker: true },
    popup: { gap: 26, stroke: 4.4, ring: 2.8, head: 18, foot: 16, hours: false, names: false, notes: false, marker: true },
    // One of many beside each other: the lines alone.
    small: { gap: 14, stroke: 3, ring: 0, head: 6, foot: 8, hours: false, names: false, notes: false, marker: false },
} as const;

const LETTER = 7;

export type Size = keyof typeof SIZES;

interface Props {
    table: Table;
    width: number;
    size: Size;
    /** Space at both ends of the hours. The Macs' lines run on to the edge. */
    margin?: number;
    /** Cortex is paused: the marker is held. */
    held?: boolean;
    /** Let the line draw itself. For the first look of the day. */
    draw?: boolean;
}

export function heightOf(size: Size, lanes: number): number {
    const { gap, head, foot } = SIZES[size];
    return head + gap * Math.max(0, lanes - 1) + foot;
}

export function Timetable({ table, width, size, margin = 0, held = false, draw = false }: Props) {
    const { gap, stroke, ring, head, foot, hours, names, notes, marker } = SIZES[size];
    const drawing = layOut(table, { width, top: head, gap, left: margin, right: margin });
    const height = heightOf(size, drawing.lanes.length);
    const top = hours ? 24 : 0;
    const bottom = height - (names ? 8 : 0);
    const now = marker ? drawing.now : null;
    const lanes = table.lanes ?? [];
    const stays = <path class="stay" d={pathOf(drawing.lines)} stroke-width={stroke} />;
    return (
        <svg class={`day ${size}`} role="img" aria-label={table.spoken} width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
            {marker && <path class="hour" d={drawing.ticks.map(([x]) => `M${crisp(x)} ${top}V${bottom}`).join("")} />}
            {hours && drawing.ticks.map(([x, label]) => (
                <text key={label} x={x} y={13} text-anchor="middle">{label}</text>
            ))}
            {now !== null && !held && (
                <rect class="now" x={now - stroke * 0.8} width={stroke * 1.6} y={top} height={bottom - top} />
            )}
            <path class="lane" d={drawing.lanes.map((y) => `M0 ${crisp(y)}H${width}`).join("")} />
            {names && lanes.length > 1 && lanes.map((lane, index) => {
                const y = drawing.lanes[index] ?? 0;
                const text = notes && lane.note ? `${lane.label}, ${lane.note}` : lane.label;
                const long = text.length * LETTER;
                const right = isFree(drawing, y, width - margin - long, width - margin) || !isFree(drawing, y, margin, margin + long);
                return (
                    <text
                        key={index} class={lane.here ? "name here" : "name"} y={y + stroke / 2 + 16}
                        x={right ? width - margin : margin} text-anchor={right ? "end" : "start"}
                    >
                        {text}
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
            {now !== null && held && <path class="held" d={bars(now, stroke, top, bottom)} />}
            {ring > 0 && drawing.marks.map(([x, y]) => (
                <circle key={x} class="spoke" cx={x} cy={y - gap * 0.27} r={ring} stroke-width={ring * 0.42} />
            ))}
        </svg>
    );
}

/** The marker, held: it parts into two bars, as on a pause key. */
function bars(now: number, stroke: number, top: number, bottom: number): string {
    return [now - stroke * 1.35, now + stroke * 0.45]
        .map((x) => `M${x} ${top}h${stroke * 0.9}V${bottom}h${-stroke * 0.9}Z`)
        .join("");
}

/** Whether a name fits below this line, between two points: no slant and no marker in the way. */
function isFree(drawing: Drawing, lane: number, from: number, to: number): boolean {
    const crossed = drawing.lines.some((line) => line.some(([x, y], index) => {
        const next = line[index + 1];
        return next !== undefined && y !== next[1] && Math.min(y, next[1]) === lane && next[0] > from - 8 && x < to + 8;
    }));
    return !crossed && !(drawing.now !== null && drawing.now > from - 8 && drawing.now < to + 8);
}

/** One-pixel lines sit on the pixel. */
function crisp(value: number): number {
    return Math.floor(value) + 0.5;
}
