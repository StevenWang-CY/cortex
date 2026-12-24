/**
 * Closes a tab somebody was on, once.
 *
 * A page into which they have typed something may ask them before it lets itself
 * be closed. Chrome then shows its question, and says nothing to us until they
 * have agreed; if they say no, it never does. Told to close the same tab a second
 * time, it does so without a question, and what they had typed is lost. So no such
 * tab is told twice, not even by the next worker.
 *
 * Cortex repeats an undo that has not worked. As long as it is the same one, nobody
 * has said anything new, and the page still asks. Another one is another press: whoever
 * wants the page closed once more has seen the question, and has not agreed.
 */
import { inTime, Late } from "@shared/wire/in-time";

const KEPT = "told_to_close";
/** Chrome closes a tab at once. After this time it is waiting for somebody. */
const AT_ONCE_MS = 5_000;

/** The undo at hand. */
export interface Undoing {
    readonly id: string;
    /** Carry it out once more. */
    readonly again: () => void;
}

export type Closing =
    | "told" // Chrome has done it, or has said that it cannot. Look which of the two.
    | "asks" // the page asks the person first
    | "told before";

export async function closeOnce(tab: number, { id, again }: Undoing): Promise<Closing> {
    const { [KEPT]: kept } = await chrome.storage.session.get(KEPT);
    const before = (kept as Readonly<Record<string, string>> | undefined) ?? {};
    if (before[tab] !== undefined) return before[tab] === id ? "asks" : "told before";
    await chrome.storage.session.set({ [KEPT]: { ...before, [tab]: id } });
    const closing = chrome.tabs.remove(tab);
    try {
        await inTime(closing, AT_ONCE_MS);
    } catch (error) {
        if (error instanceof Late) {
            // They may still agree. Then the same undo finds the tab closed, and says so.
            closing.then(again, () => undefined);
            return "asks";
        }
    }
    await chrome.storage.session.set({ [KEPT]: before });
    return "told";
}
