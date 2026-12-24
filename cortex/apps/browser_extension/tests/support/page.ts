/** One of our own pages, in a browser made of memory. */
import { JUST_NOW_MS } from "@shared/ui/once";
import { vi } from "vitest";
import type { Press } from "../../between/messages";
import { DAY, type DayView, NEW_TAB, type Snapshot, SNAPSHOT, type SuggestionView, UNKNOWN } from "../../between/snapshot";
import { NAMES } from "../../worker/focus/sites";
import { Chrome } from "./chrome";
import { dayNamed, momentOf, suggestionNamed } from "./documents";
import { Listeners } from "./listeners";

const PAGES = {
    popup: () => import("../../pages/popup/main"),
    newtab: () => import("../../pages/newtab/main"),
    setup: () => import("../../pages/setup/main"),
    away: () => import("../../pages/away/main"),
};

/** Nobody has said anything about any of them. */
export const SITES: Snapshot["sites"] = NAMES.map((name) => ({ name, waits: "yes" }));

export class Ours {
    readonly chrome = Chrome.install();
    /** Whether the worker takes what is said to it. */
    heard = true;
    private readonly listeners = new Listeners();
    private readonly sized: (() => void)[] = [];
    private hidden = false;

    /** It is the moment for which the contract's days were written. */
    constructor(day = "two Macs") {
        vi.useFakeTimers({ now: momentOf(dayNamed(day)) });
        localStorage.clear();
        sessionStorage.clear();
        Object.defineProperty(document, "hidden", { configurable: true, get: () => this.hidden });
        // What happens is dated by the same clock as everything else here.
        vi.spyOn(Event.prototype, "timeStamp", "get").mockImplementation(() => performance.now());
        const { sized } = this;
        vi.stubGlobal("ResizeObserver", class {
            constructor(private readonly changed: () => void) {}
            observe(): void { sized.push(this.changed); }
        });
        this.width(1_280);
        this.chrome.answers = () => this.heard;
    }

    /** The window is made as wide as this, or a scrollbar takes some of it. */
    width(width: number): void {
        vi.spyOn(document.documentElement, "clientWidth", "get").mockReturnValue(width);
        for (const changed of this.sized) changed();
    }

    /** Open the page, in the place of the one that was open before. */
    async run(page: keyof typeof PAGES): Promise<void> {
        this.leave();
        document.body.innerHTML = '<div id="app"></div>';
        vi.resetModules();
        await PAGES[page]();
        await this.settle();
    }

    // -- what the worker writes ---------------------------------------------------------

    async stands(change: Partial<Snapshot> = {}): Promise<void> {
        const before = (await this.chrome.session.get(SNAPSHOT))[SNAPSHOT] as Snapshot | undefined;
        await this.chrome.session.set({ [SNAPSHOT]: { ...UNKNOWN, link: "up", hide_words: false, sites: SITES, waiting: "Eleven sites will wait.", ...before, ...change } });
        await this.settle();
    }

    async day(name: string | null, change: Partial<DayView> = {}): Promise<void> {
        if (name === null) await this.chrome.local.remove(DAY);
        else await this.chrome.local.set({ [DAY]: { ...dayNamed(name), ...change } });
        await this.settle();
    }

    async suggests(name: string | null, change: Partial<SuggestionView> = {}): Promise<void> {
        await this.stands({ suggestion: name === null ? null : { ...suggestionNamed(name), ...change } });
    }

    async newTab(wanted: boolean): Promise<void> {
        await this.chrome.local.set({ [NEW_TAB]: wanted });
        await this.settle();
    }

    // -- what a person sees and does -----------------------------------------------------

    get text(): string { return document.getElementById("app")?.textContent ?? ""; }
    get title(): string { return (document.querySelector(".slip h2") ?? document.querySelector("h1"))?.textContent ?? ""; }
    /** The mark has parted into two bars. */
    get parted(): boolean { return document.querySelector('.brand path[d^="M7.5"]') !== null; }
    /** The last that was read to those who listen. */
    get news(): string { return document.querySelector("body > [role=status]")?.textContent ?? ""; }
    get buttons(): string[] { return [...document.querySelectorAll("button")].map((button) => button.textContent ?? ""); }

    button(name: string): HTMLButtonElement {
        const found = [...document.querySelectorAll("button")].find((button) => button.textContent === name);
        if (!found) throw new Error(`no button "${name}", but ${this.buttons.join(", ")}`);
        return found;
    }

    /** They read it, and then they press it. */
    async press(...names: string[]): Promise<void> {
        for (const name of names) {
            await this.passes(JUST_NOW_MS);
            this.button(name).click();
            await this.settle();
        }
    }

    async key(key: string, on: Element | null = document.activeElement): Promise<void> {
        on?.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
        await this.settle();
    }

    async look(there: boolean): Promise<void> {
        this.hidden = !there;
        document.dispatchEvent(new Event("visibilitychange"));
        await this.settle();
    }

    /** What the page has said to the worker, but for "look". */
    get told(): Press[] {
        return (this.chrome.told as Press[]).filter(({ type }) => type !== "look");
    }

    async passes(milliseconds: number): Promise<void> {
        await vi.advanceTimersByTimeAsync(milliseconds);
        await this.settle();
    }

    async settle(): Promise<void> {
        await vi.advanceTimersByTimeAsync(0);
    }

    close(): void {
        this.leave();
        vi.useRealTimers();
        document.body.innerHTML = "";
        document.title = "";
    }

    private leave(): void {
        this.listeners.clear();
        this.sized.length = 0;
        this.chrome.changed.forget();
        const now = Date.now();
        // All pages share one Preact, and it waits for a frame it has asked for.
        vi.advanceTimersByTime(50);
        // Clearing the timers also sets the clock back.
        vi.clearAllTimers();
        vi.setSystemTime(now);
    }
}
