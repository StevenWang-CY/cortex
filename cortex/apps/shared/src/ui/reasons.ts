/** Why a stretch of the day is underlined, written under it. A page that is there to explain the lines does so. */
import type { Drawing } from "./geometry";
import { lengthOf } from "./measure";
import type { Size, SIZES } from "./timetable";

/** Between the words and whatever crosses the line they stand under. */
const CLEAR = 4;
/** The same at the first and the last hour. Any nearer, and the paper around the words would cut them. */
const EDGE = 2;

type Look = Pick<(typeof SIZES)[Size], "gap" | "band" | "words">;
type Span = readonly [from: number, to: number];

/** Why something is underlined, and where that begins. */
export interface Reason {
    readonly text: string;
    readonly x: number;
    readonly y: number;
}

/** Those that have room. At some sizes there is none at all, and then `words` is 0. */
export function reasonsOf(drawing: Drawing, look: Look): Reason[] {
    const found: Reason[] = [], [left, right] = drawing.hours;
    if (!look.words) return found;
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
