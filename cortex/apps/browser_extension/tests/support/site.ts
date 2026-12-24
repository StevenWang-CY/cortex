/** A page of somebody else's site with one of our scripts on it. */
import { vi } from "vitest";
import type { Report } from "../../between/messages";
import { Chrome } from "./chrome";
import { Listeners } from "./listeners";

export class Site {
    readonly chrome = Chrome.install();
    private readonly added = new Listeners();
    private hidden = false;

    constructor(address: string, content = "") {
        vi.useFakeTimers();
        vi.stubGlobal("navigation", new EventTarget());
        Object.defineProperty(document, "hidden", { configurable: true, get: () => this.hidden });
        this.at(address);
        document.body.innerHTML = content;
    }

    /** Let the script begin, as if the browser had just put it there. */
    async run(script: "leetcode" | "reading"): Promise<void> {
        vi.resetModules();
        if (script === "leetcode") await import("../../contents/leetcode");
        else await import("../../contents/reading");
    }

    /** The site changes its address without loading anew. */
    goes(address: string): void {
        navigation.dispatchEvent(Object.assign(new Event("navigate"), { destination: { url: address } }));
        this.at(address);
        navigation.dispatchEvent(new Event("currententrychange"));
    }

    /** What was told is answered. */
    async settles(): Promise<void> { await vi.advanceTimersByTimeAsync(0); }

    hide(): void { this.turn(true); }
    show(): void { this.turn(false); }
    passes(milliseconds: number): void { vi.advanceTimersByTime(milliseconds); }

    /** The extension was switched off or loaded anew. This script goes on, and belongs to nobody. */
    leftAlone(): void { this.chrome.seen.runtime.id = undefined; }

    get reports(): Report[] { return this.chrome.told as Report[]; }
    /** What of the whole page is listened to: "document: click". */
    get listened(): readonly string[] { return this.added.names; }

    close(): void {
        this.added.clear();
        vi.clearAllTimers();
        vi.useRealTimers();
        document.body.innerHTML = "";
        document.title = "";
    }

    private turn(hidden: boolean): void {
        this.hidden = hidden;
        document.dispatchEvent(new Event("visibilitychange"));
    }

    /** The document stands still in the tests, so its address is told instead. */
    private at(address: string): void {
        const { hostname, origin, pathname, search, hash } = new URL(address);
        vi.stubGlobal("location", { hostname, origin, pathname, search, hash, href: address });
    }
}
