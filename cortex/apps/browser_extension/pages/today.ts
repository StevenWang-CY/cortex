/**
 * What of a document is still true at the time a page draws it.
 *
 * Cortex composes the day. A page only knows what time it is: it moves the
 * marker while nobody sends anything new, and it does not pass off yesterday as
 * today.
 */
import { QUESTION } from "@shared/ui/goal";
import { isPaused } from "@shared/wire/front";
import { hours24 } from "../between/hours";
import type { DayView, Stay } from "../between/snapshot";

/** A day begins at four in the morning, as in `cortex/services/presentation/day.py`. */
const NIGHT_ENDS = 4;
const [FIRST, LAST] = [8, 18];

/** The day a moment belongs to, as an ISO date. */
export function dayOf(now: number): string {
    const moment = new Date(now);
    moment.setHours(moment.getHours() - NIGHT_ENDS);
    return [moment.getFullYear(), moment.getMonth() + 1, moment.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

/**
 * Whether a document is about the day somebody is at. Whoever works past four in the morning is
 * still at the one before, so Cortex says until when it holds. Without that, the date tells.
 */
function holds({ day, until }: DayView, now: number): boolean {
    return until == null ? day === dayOf(now) : now < until;
}

/** The day at this moment. `stay`: until when somebody stays on one thing, which this browser alone knows. */
export function asOf(day: DayView | null, now: number, stay: Stay | null = null): DayView {
    if (!day || !holds(day, now)) return staying(blank(day, now), stay);
    // In a day that was paused or ended time stands still.
    if (isPaused(day)) return day;
    const { table } = day;
    return staying({ ...day, table: { ...table, now: now >= table.start && now <= table.end ? now : null } }, stay);
}

function staying(day: DayView, stay: Stay | null): DayView {
    const { table } = day;
    return stay?.ends && stay.ends > (table.now ?? Infinity) ? { ...day, table: { ...table, agreed: { at: stay.ends, label: stay.until } } } : day;
}

/** An empty sheet. All that is left of an earlier day are pages this browser can open by itself. */
function blank(earlier: DayView | null, now: number): DayView {
    const [year = 0, month = 1, date = 1] = dayOf(now).split("-").map(Number);
    const at = (hour: number) => new Date(year, month - 1, date, hour).getTime();
    const label = (hour: number) => (hours24(earlier) ? String(hour) : hour === 12 ? "noon" : `${hour % 12} ${hour < 12 ? "am" : "pm"}`);
    const hours = Array.from({ length: (LAST - FIRST) / 2 + 1 }, (_, index) => FIRST + 2 * index);
    const start = at(FIRST), end = at(LAST);
    return {
        rev: 0,
        title: QUESTION,
        asks: true,
        detail: "Your day will draw itself here.",
        day: dayOf(now),
        date: "",
        table: {
            start, end, now: now >= start && now <= end ? now : null,
            ticks: hours.map((hour) => ({ at: at(hour), label: label(hour) })),
            lanes: earlier?.table.lanes ?? [{ label: "" }],
            strokes: [], marks: [], spoken: "No work recorded.",
        },
        pick_up: (earlier?.pick_up ?? []).filter((row) => row.href) as NonNullable<DayView["pick_up"]>,
    };
}

/** The lines as anybody may see them, and hear them: without the names of the Macs, and without a word or a sign of how it went. */
export function bare(table: DayView["table"]): DayView["table"] {
    return {
        ...table, underlined: [], parts: [], spoken: "The lines of your day.",
        lanes: (table.lanes ?? []).map((lane) => ({ ...lane, label: "" })),
        strokes: (table.strokes ?? []).map(({ lane, start, end }) => ({ lane, start, end })),
    };
}

/** Milliseconds until the marker has to move. */
export function untilNextMinute(now: number): number {
    return 60_000 - now % 60_000;
}
