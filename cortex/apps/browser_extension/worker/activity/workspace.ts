/**
 * What is open here that could be carried on with on another Mac. Cortex asks
 * for it only while the person shares their workspace between their Macs.
 */
import type { OpenPage, WorkspaceReport } from "@shared/generated/cortex_schemas";
import { CREATED_WITHIN_MS } from "../participant/tabs";
import { cleanAddress, cleanTitle, decoded, isPrivate, titleOf } from "./clean";
import type { Readings } from "./readings";

type Tab = chrome.tabs.Tab;

const MOST = 5;

export class Workspace {
    /**
     * When each tab was opened that was opened behind. Chrome dates a tab nobody
     * has looked at by its creation, so without this a link that was opened for
     * later would count as read.
     */
    private readonly behind = new Map<number, number>();

    constructor(private readonly readings: Pick<Readings, "about">) {}

    opened({ id, active }: Tab): void {
        if (id !== undefined && !active) this.behind.set(id, Date.now());
    }

    /**
     * Five pages the person is not done with: first those in front in their
     * windows, then the others in the order in which they were looked at last, and
     * at the end those nobody has looked at yet.
     */
    async report(): Promise<WorkspaceReport> {
        const all = await chrome.tabs.query({});
        for (const id of this.behind.keys()) if (!all.some((tab) => tab.id === id)) this.behind.delete(id);
        const tabs = all
            .filter((tab) => !tab.incognito && !isPrivate(tab.url))
            .sort((one, other) => this.rank(one) - this.rank(other) || (other.lastAccessed ?? 0) - (one.lastAccessed ?? 0));
        const pages = new Map<string, OpenPage>();
        for (const tab of tabs) {
            const address = cleanAddress(tab.url);
            if (!address || pages.has(address)) continue;
            const known = await this.readings.about(address);
            if (known?.done) continue;
            pages.set(address, {
                url: address, title: titleOf(tab) || nameOf(address),
                detail: known?.detail ?? "", seen: Math.round(tab.lastAccessed ?? 0),
            });
            if (pages.size === MOST) break;
        }
        // The schema writes "at most five" as a choice between six tuples.
        return { pages: [...pages.values()] as WorkspaceReport["pages"] };
    }

    private rank({ id = -1, active, lastAccessed = 0 }: Tab): number {
        if (active) return 0;
        const opened = this.behind.get(id);
        return opened !== undefined && lastAccessed <= opened + CREATED_WITHIN_MS ? 2 : 1;
    }
}

/** What a page without a title is called: its file, or else its site. */
function nameOf(address: string): string {
    const { hostname, pathname } = new URL(address);
    const file = decoded(pathname.split("/").at(-1) ?? "");
    return /\.\w{2,5}$/.test(file) ? cleanTitle(file) : hostname;
}
