/**
 * Closes a tab somebody was on, once.
 *
 * A page into which they have typed something may ask them before it lets itself
 * be closed. Chrome then shows its question, and says nothing to us until they
 * have agreed; if they say no, it never does. Told to close the same tab a second
 * time, it does so without a question, and what they had typed is lost. So no such
 * tab is told twice, not even by the next worker.
 */
import { inTime, Late } from "@shared/wire/in-time";

const KEPT = "told_to_close";
/** Chrome closes a tab at once. After this time it is waiting for somebody. */
const AT_ONCE_MS = 5_000;

export type Closing =
    | "told" // Chrome has done it, or has said that it cannot. Look which of the two.
    | "asks" // the page asks the person first
    | "told before";

export async function closeOnce(tab: number): Promise<Closing> {
    const { [KEPT]: kept } = await chrome.storage.session.get(KEPT);
    const before = (kept as readonly number[] | undefined) ?? [];
    if (before.includes(tab)) return "told before";
    await chrome.storage.session.set({ [KEPT]: [...before, tab] });
    try {
        await inTime(chrome.tabs.remove(tab), AT_ONCE_MS);
    } catch (error) {
        if (error instanceof Late) return "asks";
    }
    await chrome.storage.session.set({ [KEPT]: before });
    return "told";
}
