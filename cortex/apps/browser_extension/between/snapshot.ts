/**
 * What the pages draw.
 *
 * The worker writes these two things into `chrome.storage`, the pages read and
 * follow them. A page never asks the worker: reading takes a third of a
 * millisecond even while the worker sleeps, and an answer from a worker that
 * has just woken up would be about nothing.
 */
import type { DayView, SuggestionView } from "@shared/generated/cortex_schemas";

/** Where Cortex stands, as seen from this browser. */
export type Link =
    | "unknown" // nobody has found out yet since the browser was started
    | "starting" // somebody has asked for it
    | "up" // it is there, and has said how the day stands
    | "stopping"
    | "down" // not running on this Mac
    | "unlinked" // the app has never introduced itself to this browser
    | "refused" // it runs, but does not take this browser
    | "outdated"; // it runs, but speaks another version

/** The person asked to be kept from distracting sites. */
export interface Stay {
    /** "16:20", or empty: until they let go. */
    readonly until: string;
    /** The same for a clock. */
    readonly ends: number | null;
}

/** One of the distracting sites, by the name people know it by, or by its host if they have named it themselves. */
export interface Site {
    readonly name: string;
    /** "once": they went there anyway, this time. */
    readonly waits: "yes" | "once" | "never";
}

export interface Snapshot {
    readonly link: Link;
    /** What somebody asked for from here and did not get. */
    readonly trouble: "start" | "stop" | "open" | null;
    /**
     * Somebody else may be looking at this screen, or nobody knows that yet. A day that
     * says so itself has nothing private in it. The words of any other are not for them.
     */
    readonly hide_words: boolean;
    readonly suggestion: SuggestionView | null;
    /** Null as well while Cortex is paused: then nobody is kept from anything. */
    readonly stay: Stay | null;
    readonly sites: readonly Site[];
    /** "Eleven sites wait until 16:20." While nobody stays on anything, what would be: "Eleven sites will wait." */
    readonly waiting: string;
}

/** Before the worker has written anything in this run of the browser. No words are shown until it has. */
export const UNKNOWN: Snapshot = { link: "unknown", trouble: null, hide_words: true, suggestion: null, stay: null, sites: [], waiting: "" };

/** In `chrome.storage.session`: it is about this moment, and gone when the browser is closed. */
export const SNAPSHOT = "ui";
/** In `chrome.storage.local`: the day so far stays true when Cortex is closed. */
export const DAY = "day";
/** In `chrome.storage.local`: false if the person wants their browser's own new tab. */
export const NEW_TAB = "new_tab";

export type { DayView, SuggestionView };
