/**
 * What this window shows of Cortex: where it stands, today, and the one
 * suggestion there is. The last two are its own documents, words included, and
 * are gone as soon as it cannot be heard. The panel and the status bar draw them.
 */
import type { DayView, SuggestionView } from "@shared/generated/cortex_schemas";
import { isObject, type Payload } from "@shared/wire/envelope";
import type { Link } from "./connection/connection";

export type Standing =
    | Link
    | "starting" // somebody has just started it
    | "missing"; // the app is not on this Mac

export interface Snapshot {
    readonly standing: Standing;
    readonly day: DayView | null;
    readonly suggestion: SuggestionView | null;
}

/** How long Cortex may take to start before the panel offers to start it again. */
const STARTING_MS = 60_000;
/** Its documents follow the greeting at once. Until then the picture need not change. */
const GREETING_MS = 1_000;
/** If there is still no day after this time, it does not know what a day is: it is of another age than this extension. */
const SILENCE_MS = 10_000;
const LONGEST_TIMER_MS = 2 ** 31 - 1;

/** Nothing that Cortex has said counts now. */
const without = (standing: Standing): Snapshot => ({ standing, day: null, suggestion: null });

/** Owns the snapshot. Everybody else only tells it what happened. */
export class Shown {
    private snapshot = without("looking");
    /** The latest word about a suggestion, whichever it was, also after it was put away. */
    private latest = -1;
    /** Puts the suggestion away when its time is over. */
    private over: NodeJS.Timeout | undefined;
    /** Ends the patience with a start or a greeting. */
    private late: NodeJS.Timeout | undefined;

    constructor(private readonly changed: (snapshot: Snapshot) => void) {}

    get now(): Snapshot {
        return this.snapshot;
    }

    dispose(): void {
        clearTimeout(this.over);
        clearTimeout(this.late);
    }

    /**
     * What Cortex said last was about a moment that is over once the line has turned. After a
     * greeting it tells everything anew, whether this window has just met it or greets it again.
     */
    turned(link: Link): void {
        clearTimeout(this.over);
        this.latest = -1;
        if (link === "down" && this.snapshot.standing === "starting") return;
        clearTimeout(this.late);
        if (link !== "up") {
            this.put(without(link));
            return;
        }
        this.snapshot = without(link);
        this.patient(GREETING_MS, () => {
            this.changed(this.snapshot);
            this.patient(SILENCE_MS - GREETING_MS, () => this.put({ ...this.snapshot, standing: "outdated" }));
        });
    }

    /** Somebody wants Cortex to start. */
    starting(): void {
        this.put(without("starting"));
        this.patient(STARTING_MS, () => this.put(without("down")));
    }

    missing(): void {
        clearTimeout(this.late);
        this.put(without("missing"));
    }

    day(payload: Payload): void {
        const { day } = this.snapshot;
        // An older document says nothing about now.
        if (!isDay(payload) || (day && payload.rev < day.rev)) return;
        clearTimeout(this.late);
        this.put({ ...this.snapshot, standing: "up", day: payload });
    }

    suggestion(payload: Payload): void {
        // All of them are numbered in one row, so an older one can be about another suggestion.
        if (!isSuggestion(payload) || payload.rev < this.latest) return;
        this.latest = payload.rev;
        clearTimeout(this.over);
        // It says itself when it is to be put away.
        const left = payload.ends == null ? LONGEST_TIMER_MS : Math.min(payload.ends - Date.now(), LONGEST_TIMER_MS);
        const goes = payload.phase === "gone" || left <= 0;
        this.suggest(goes ? null : payload);
        if (!goes) this.over = setTimeout(() => this.suggest(null), left);
    }

    /** It is drawn together with the day, and not before that is there. */
    private suggest(suggestion: SuggestionView | null): void {
        this.snapshot = { ...this.snapshot, suggestion };
        if (this.snapshot.day) this.changed(this.snapshot);
    }

    private patient(milliseconds: number, then: () => void): void {
        clearTimeout(this.late);
        this.late = setTimeout(then, milliseconds);
    }

    private put(snapshot: Snapshot): void {
        this.snapshot = snapshot;
        this.changed(snapshot);
    }
}

function isDay(payload: Payload): payload is Payload & DayView {
    return typeof payload.rev === "number" && typeof payload.title === "string" && isObject(payload.table);
}

function isSuggestion(payload: Payload): payload is Payload & SuggestionView {
    return typeof payload.rev === "number" && typeof payload.title === "string" && typeof payload.id === "string";
}
