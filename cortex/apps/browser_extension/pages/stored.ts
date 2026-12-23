/**
 * How a page learns what to draw: it reads what the worker has written and
 * follows it. It never asks the worker.
 */
import { DAY, type DayView, NEW_TAB, type Snapshot, SNAPSHOT, UNKNOWN } from "../between/snapshot";

export interface Stored {
    readonly ui: Snapshot;
    readonly day: DayView | null;
    /** Whether a new tab shows the day. */
    readonly newTab: boolean;
}

const NOTHING: Stored = { ui: UNKNOWN, day: null, newTab: true };

/** Call `draw` with what is stored now, and again whenever that changes. */
export async function follow(draw: (stored: Stored) => void): Promise<void> {
    let stored = NOTHING;
    let read = false;
    const take = (found: Readonly<Record<string, unknown>>): void => {
        stored = {
            ui: SNAPSHOT in found ? (found[SNAPSHOT] as Snapshot | undefined) ?? UNKNOWN : stored.ui,
            day: DAY in found ? (found[DAY] as DayView | undefined) ?? null : stored.day,
            newTab: NEW_TAB in found ? found[NEW_TAB] !== false : stored.newTab,
        };
    };
    const changed: Record<string, unknown> = {};
    chrome.storage.onChanged.addListener((changes) => {
        for (const [name, { newValue }] of Object.entries(changes)) changed[name] = newValue;
        if (!read || ![SNAPSHOT, DAY, NEW_TAB].some((name) => name in changes)) return;
        take(Object.fromEntries(Object.entries(changes).map(([name, { newValue }]) => [name, newValue])));
        draw(stored);
    });
    const [session, local] = await Promise.all([
        chrome.storage.session.get(SNAPSHOT),
        chrome.storage.local.get([DAY, NEW_TAB]),
    ]);
    // What changed while we were reading is newer than what we read.
    take({ ...session, ...local, ...changed });
    read = true;
    draw(stored);
}

/**
 * Whether this page leaves the words of the day out itself. While somebody else may be
 * looking on, Cortex sends a day with nothing private in it, and that is drawn like any
 * other. But nobody knows whether they do until Cortex has spoken. And if the disk was
 * full when that day should be written, the one from before still lies there.
 */
export function hidesWords({ ui, day }: Pick<Stored, "ui" | "day">): boolean {
    return ui.link === "unknown" || (ui.hide_words && day?.hide_words !== true);
}
