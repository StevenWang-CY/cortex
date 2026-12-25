/**
 * A tab that was brought forward. To take that back is to go back to the tab the person
 * came from, whatever it shows by now. Wherever else they have gone since, they stay.
 */
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { suggestionOf } from "@shared/wire/manifest";
import { type Already, type Gone, type Left, type Made, type Ready, type Refused, sameMoment, type Stuck, type Undone, type Unsure } from "@countermand/participant";
import { digestOf } from "../address";
import { inFront, privately, tabOf } from "./looking";

/** What it takes to go back. */
export type Raised = {
    readonly kind: "raised";
    readonly tab: number;
    /** What was in front in its window. */
    readonly over: number;
    /** The window the person was in, if that was another one. */
    readonly from: number | null;
    readonly since: number;
    /** The run of the browser in which the tabs have these numbers. */
    readonly run: string;
};

/** A tab is named by its number and its page together: numbers move on, and pages are open twice. */
export async function lookAt(act: ManifestAction, run: string): Promise<Ready | Already | Refused> {
    const { tab_id: id, page } = suggestionOf(act).metadata ?? {};
    const tab = typeof id === "number" ? await tabOf(id) : null;
    if (!tab?.id || (typeof page === "string" && page !== await digestOf(tab.url))) {
        return { kind: "refused", code: "tab_unavailable", detail: "That tab is no longer there" };
    }
    const front = await inFront();
    if (tab.incognito || front?.incognito) return privately();
    if (front?.id === tab.id) return { kind: "already", seen: { tab: tab.id }, detail: "That tab was in front already" };
    const [over] = await chrome.tabs.query({ active: true, windowId: tab.windowId });
    if (over?.id === undefined) return { kind: "refused", code: "tab_unavailable", detail: "That tab is no longer there" };
    const wanted: Raised = {
        kind: "raised", tab: tab.id, over: over.id, from: front && front.windowId !== tab.windowId ? front.windowId : null, since: Date.now(), run,
    };
    return { kind: "ready", inverse: wanted };
}

export async function raise(wanted: Raised): Promise<Made | Unsure> {
    const { windowId } = await chrome.tabs.update(wanted.tab, { active: true }) ?? {};
    if (wanted.from !== null && windowId !== undefined) await chrome.windows.update(windowId, { focused: true });
    return (await tabOf(wanted.tab))?.active
        ? { kind: "made", seen: { tab: wanted.tab }, detail: "The tab is in front" }
        : { kind: "unsure", code: "not_in_front", detail: "The tab did not come to the front" };
}

export async function putBack(made: Raised, asked: boolean, run: string): Promise<Undone | Gone | Left | Stuck> {
    const stays = (detail: string): Left => ({ kind: "left", seen: { tab: made.tab }, detail });
    const [over, tab] = [await tabOf(made.over), await tabOf(made.tab)];
    // Nobody knows the run again either once the extension was loaded anew. But then both tabs are there.
    if (made.run !== run && !(over && tab)) return stays("The browser was started anew since");
    if (over?.active) return { kind: "gone", seen: { tab: made.over }, detail: "You had gone back already" };
    if (!tab?.active) return stays("You have moved on to another tab since");
    if (!asked && !sameMoment(made.since, Date.now())) return stays("You have been there since, so it stays in front");
    if (!over) return stays("The tab you came from is no longer there");
    await chrome.tabs.update(made.over, { active: true });
    // The window may be gone. The tab is back either way.
    if (made.from !== null) await chrome.windows.update(made.from, { focused: true }).catch(() => undefined);
    return (await tabOf(made.over))?.active
        ? { kind: "undone", seen: { tab: made.over }, detail: "You are back where you were" }
        : { kind: "stuck", code: "not_in_front", detail: "The earlier tab did not come back" };
}
