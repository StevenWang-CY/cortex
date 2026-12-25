/**
 * Which run of the browser this is.
 *
 * Chrome gives a tab a new number every time it starts, so a number that was
 * written down is worth something only within one run. The mark lies in the
 * session's storage, which ends with the run. It ends as well when the extension
 * is loaded anew: then a tab stays open that could have been closed, and never
 * the other way round.
 */
const KEPT = "run";

/** No run of any browser has this mark. */
export const NO_RUN = "";

export async function thisRun(): Promise<string> {
    const { [KEPT]: kept } = await chrome.storage.session.get(KEPT);
    if (typeof kept === "string") return kept;
    const mark = crypto.randomUUID();
    await chrome.storage.session.set({ [KEPT]: mark });
    return mark;
}
