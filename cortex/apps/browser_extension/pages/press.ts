/** What a page asks for. */
import { renew } from "../between/build";
import { tell } from "../between/messages";
import type { Help } from "../between/standing";

/** Do what can be done from here while Cortex is not there. */
export function help(does: Help): void {
    if (does === "set up") void chrome.tabs.create({ url: chrome.runtime.getURL("setup.html") });
    else void tell({ type: does });
}

/**
 * This page is open. If Cortex was not there a moment ago, the worker looks again.
 * If nobody answers, the browser has kept an older worker, or none at all.
 */
export async function look(): Promise<void> {
    if (!await tell({ type: "look", build: BUILD })) await renew(BUILD);
}
