/**
 * What of a document is still true at the time a page draws it.
 *
 * Cortex composes the day. A page only knows what time it is: it moves the
 * marker while nobody sends anything new, and it does not pass off yesterday as
 * today.
 */
import { QUESTION } from "@shared/ui/goal";
import { hours24 } from "../between/hours";
import type { DayView } from "../between/snapshot";

/** A day begins at four in the morning, as in `cortex/services/presentation/day.py`. */
const NIGHT_ENDS = 4;
const [FIRST, LAST] = [8, 18];
/** Cortex sends a new day once a minute while somebody works. */
const STILL_AT_IT_MS = 5 * 60_000;

/** The day a moment belongs to, as an ISO date. */
export function dayOf(now: number): string {
    const moment = new Date(now);
    moment.setHours(moment.getHours() - NIGHT_ENDS);
    return [moment.getFullYear(), moment.getMonth() + 1, moment.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

export function asOf(day: DayView | null, now: number): DayView {
    if (day?.day !== dayOf(now)) return blank(day, now);
    const { table } = day;
    return { ...day, table: { ...table, now: now >= table.start && now <= table.end ? now : null } };
}

/** An empty sheet. All that is left of an earlier day are pages this browser can open by itself. */
function blank(earlier: DayView | null, now: number): DayView {
    const [year = 0, month = 1, date = 1] = dayOf(now).split("-").map(Number);
    const at = (hour: number) => new Date(year, month - 1, date, hour).getTime();
    const label = (hour: number) => (hours24(earlier) ? String(hour) : `${hour % 12 || 12} ${hour < 12 ? "am" : "pm"}`);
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
            lanes: (earlier?.table.lanes ?? [{ label: "" }]).map((lane) => ({ ...lane, note: null })),
            strokes: [], marks: [], spoken: "No work recorded.",
        },
        pick_up: (earlier?.pick_up ?? []).filter((row) => row.href) as NonNullable<DayView["pick_up"]>,
    };
}

/** The lines as anybody may see them, and hear them: without the names of the Macs, and without a word or a sign of how it went. */
export function bare(table: DayView["table"]): DayView["table"] {
    return {
        ...table, underlined: [], parts: [], spoken: "The lines of your day.",
        lanes: (table.lanes ?? []).map((lane) => ({ ...lane, label: "", note: null })),
        strokes: (table.strokes ?? []).map(({ lane, start, end }) => ({ lane, start, end })),
    };
}

/** Whether there is something one could stay on: a goal, or a stretch of work that goes on now. */
export function hasSomethingToStayOn({ title_is_goal: goal, table }: DayView, now: number): boolean {
    const last = (table.strokes ?? []).at(-1);
    return goal === true || (last !== undefined && now - last.end < STILL_AT_IT_MS);
}

/** Milliseconds until the marker has to move. */
export function untilNextMinute(now: number): number {
    return 60_000 - now % 60_000;
}
