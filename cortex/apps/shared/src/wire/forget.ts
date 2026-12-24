/** What of it is to go when somebody has had some days erased. */
import type { Entry } from "@countermand/journal";
import type { Payload } from "./envelope";
import { LONGEST_PERMISSION_MS } from "./manifest";
import { LET_GO_AFTER_MS } from "./receipts";

/** From when, and until when. Unix milliseconds. */
export type Span = readonly [first: number, until: number];

/** It throws if nobody can tell which are meant. Then nothing may go: it cannot be brought back. */
export function daysIn({ between }: Payload): readonly Span[] {
    if (!Array.isArray(between) || !between.every(isSpan)) throw new Error("nobody can tell which days are to go");
    return between;
}

export function isIn(days: readonly Span[], at: number): boolean {
    return days.some(([first, until]) => first <= at && at < until);
}

/** Whether somebody has agreed to this change on one of these days, as far as anybody can still tell. */
export function wasAgreedIn(days: readonly Span[], now: number): (entry: Entry) => boolean {
    return ({ ends }) => {
        // No permission lasts for an hour. The first version did not say when one ended, only until when it is remembered.
        const latest = ends > now + 12 * LONGEST_PERMISSION_MS ? ends - LET_GO_AFTER_MS : ends;
        return days.some(([first, until]) => first < latest && latest - LONGEST_PERMISSION_MS < until);
    };
}

function isSpan(value: unknown): value is Span {
    return Array.isArray(value) && value.length === 2 && value.every(Number.isFinite) && value[0] < value[1];
}
