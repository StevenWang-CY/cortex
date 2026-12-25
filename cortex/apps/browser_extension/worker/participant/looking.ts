/** What there is to see in this browser before anything is changed in it. */
import type { Refused } from "@countermand/participant";

export type Tab = chrome.tabs.Tab;

/** What the person has in front of them, or had when they went to another program. */
export async function inFront(): Promise<Tab | undefined> {
    const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    return tab;
}

/** Null if the browser says that there is no such tab. Any other trouble says nothing about the tab, and is not kept back. */
export async function tabOf(id: number): Promise<Tab | null> {
    return chrome.tabs.get(id).catch((error: unknown) => {
        if (/no tab with id/i.test(String(error))) return null;
        throw error;
    });
}

export function privately(): Refused {
    return { kind: "refused", code: "private_window", detail: "Cortex leaves private windows alone" };
}
