import { afterEach, describe, expect, it, vi } from "vitest";
import type { Snapshot } from "../../between/snapshot";
import { dayNamed, GOAL, momentOf } from "../support/documents";
import { Ours, SITES } from "../support/page";

const LECTURE = "https://www.youtube.com/watch?v=1";
const NOW = momentOf(dayNamed("two Macs"));
const STAYS: Partial<Snapshot> = { stay: { until: "", ends: null } };

let page: Ours;
/** What was done with the tab's history. */
let went: unknown[];
afterEach(() => { page.close(); });

/** The history of a tab that has shown so many pages before the site. It outlives the page. */
function past(before: number): void {
    let state: unknown = null;
    vi.stubGlobal("history", {
        length: before + 2, get state() { return state; },
        replaceState: (next: unknown) => { state = JSON.parse(JSON.stringify(next)); }, back: () => { went.push(-1); }, go: (by: number) => { went.push(by); },
    });
}

/** Our page stands in for a site. */
async function open({ before = 1, to = LECTURE, stands = STAYS, day = "two Macs" }: { before?: number; to?: string; stands?: Partial<Snapshot> | null; day?: string | null } = {}): Promise<void> {
    page = new Ours();
    went = [];
    vi.stubGlobal("location", { search: `?to=${encodeURIComponent(to)}`, replace: (address: string) => { went.push(address); } });
    past(before);
    if (day) await page.day(day);
    if (stands) await page.stands(stands);
    await page.run("away");
}
const line = () => document.querySelector("section p")?.textContent ?? null;
const main = () => [...document.querySelectorAll(".press.main")].map(({ textContent }) => textContent);

describe("our page in the place of a site that waits", () => {
    it("says whose idea this was, in the words of the day", async () => {
        await open();
        expect([page.title, line(), document.title]).toEqual([GOAL, "YouTube can wait. You asked Cortex to say so.", "YouTube can wait"]);
        expect([page.buttons, main(), went]).toEqual([["Go back", "Open it anyway", "Always let this site through"], ["Go back"], []]);
    });

    it("follows a goal that is changed meanwhile, and keeps the last one without Cortex", async () => {
        await open();
        await page.day("two Macs", { rev: 1e6, title: "write chapter two" });
        expect(page.title).toBe("write chapter two");
        await page.stands({ link: "down" });
        expect(page.title).toBe("write chapter two");
    });

    it("says for how long, and does without a goal", async () => {
        await open({ day: "no goal", stands: { stay: { until: "16:20", ends: NOW + 1 } } });
        expect([page.title, line()]).toEqual(["You asked to stay on this.", "YouTube can wait until 16:20."]);
    });

    it.each([["the day says so", "screen shared", {}], ["the snapshot says so", "two Macs", { hide_words: true }]] as const)("keeps the goal to itself while somebody else looks on: %s", async (_, day, change) => {
        await open({ day, stands: { ...STAYS, ...change } });
        expect(page.title).toBe("You asked to stay on this.");
        expect(document.body.innerHTML).not.toContain("parser");
    });

    it("shows in its mark whether anything is measured", async () => {
        await open();
        expect(page.parted).toBe(false);
        await page.stands({ link: "down" });
        expect(page.parted).toBe(true);
        await page.stands({ link: "up", stay: null });
        await page.day("paused", { rev: 1e6 });
        expect([page.parted, line()]).toEqual([true, "Paused until 16:32."]);
    });

    it("leads back to the page before the site, in one step", async () => {
        await open();
        await page.press("Go back");
        expect([went, page.told]).toEqual([[-2], []]);
    });

    it("lets the worker close a tab that had shown nothing before", async () => {
        await open({ before: 0 });
        await page.press("Go back");
        expect([went, page.told]).toEqual([[], [{ type: "back" }]]);
    });

    it.each([
        ["Open it anyway", { type: "anyway", url: LECTURE }], ["Always let this site through", { type: "site", name: "YouTube", waits: false }],
    ])("lets them through once the worker knows, and leaves no second copy of the site behind: %s", async (label, told) => {
        await open();
        let answer = (_: boolean): void => undefined;
        page.chrome.answers = () => new Promise((resolve) => { answer = resolve; });
        await page.press(label);
        expect([page.told, went]).toEqual([[told], []]);
        // Meanwhile it stays as it was. What it says next would only flash by.
        await page.stands({ sites: SITES.map((site) => (site.name === "YouTube" ? { ...site, waits: "once" } : site)) });
        expect(page.title).toBe(GOAL);
        answer(true);
        await page.settle();
        expect(went).toEqual([-1]);
    });

    it("lets them through although nobody hears it", async () => {
        await open();
        page.heard = false;
        await page.press("Open it anyway");
        expect(went).toEqual([-1]);
    });

    it("still finds its way after the history has grown", async () => {
        await open({ before: 0 });
        vi.stubGlobal("history", Object.assign(Object.create(history) as History, { length: 9 }));
        await page.run("away");
        await page.press("Go back");
        expect(page.told).toEqual([{ type: "back" }]);
    });

    it("goes to the site where somebody has opened our page by itself", async () => {
        await open({ before: -1 });
        await page.press("Open it anyway");
        expect(went).toEqual([LECTURE]);
    });

    it.each(["javascript:alert(1)", "chrome://settings/", "data:text/html,x", "https://evil.test/", ""])("goes nowhere but to a site that can wait: %j", async (to) => {
        await open({ before: -1, to });
        expect(page.buttons).toEqual(["Go back"]);
    });
});

describe("when the site no longer waits", () => {
    it("the page stays, says that the time is over, and offers the way on", async () => {
        await open({ stands: { stay: { until: "15:29", ends: NOW + 60_000 } } });
        await page.passes(61_000);
        await page.stands({ stay: null });
        expect([page.title, line(), document.title]).toEqual(["YouTube no longer waits.", "The time is over.", "YouTube no longer waits"]);
        // The one that stands out comes first. Whoever was about to press another there presses nothing (`pressOnce`).
        expect([page.buttons, main(), went]).toEqual([["Go on to YouTube", "Go back"], ["Go on to YouTube"], []]);
        await page.press("Go on to YouTube");
        expect([page.told, went]).toEqual([[], [-1]]);
    });

    it("the page knows that also when the browser was closed in between", async () => {
        await open({ stands: { stay: { until: "15:29", ends: NOW + 60_000 } } });
        vi.setSystemTime(NOW + 3_600_000);
        await page.stands({ stay: null });
        await page.run("away");
        expect(line()).toBe("The time is over.");
    });

    it.each<[string, Partial<Snapshot>, string | null]>([
        ["they let go", { stay: null }, null],
        ["it was opened anyway in another tab", { sites: SITES.map((site) => (site.name === "YouTube" ? { ...site, waits: "once" } : site)) }, null],
        ["it is let through for good", { sites: SITES.map((site) => (site.name === "YouTube" ? { ...site, waits: "never" } : site)) }, null],
    ])("because %s", async (_, change, why) => {
        await open();
        await page.stands(change);
        expect([page.title, line(), went]).toEqual(["YouTube no longer waits.", why, []]);
    });

    it("because Cortex is paused, and it waits again afterwards", async () => {
        await open();
        await page.day("paused", { rev: 1e6 });
        await page.stands({ stay: null });
        expect([page.title, line(), went]).toEqual(["YouTube no longer waits.", "Paused until 16:32.", []]);
        await page.press("Go on to YouTube");
        expect([page.told, went]).toEqual([[], [-1]]);
        window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
        await page.day("two Macs", { rev: 1e6 + 1 });
        await page.stands(STAYS);
        expect(page.buttons[1]).toBe("Open it anyway");
    });
});

describe("the line of the day on it", () => {
    const WAITS: Partial<Snapshot> = { stay: { until: "16:20", ends: NOW + 52 * 60_000 } };
    /** The time up to which it is drawn, whether there is a marker and what lies ahead, and how many Macs have names. */
    const drawn = () => [document.querySelector(".day .until")?.textContent ?? null, ...["now", "ahead", "name"].map((kind) => document.querySelectorAll(`.day .${kind}`).length)];

    it("shows until when the site waits, as the sentence says it", async () => {
        await open({ stands: WAITS });
        expect([line(), drawn()]).toEqual(["YouTube can wait until 16:20. You asked Cortex to say so.", ["16:20", 1, 1, 2]]);
        await page.stands(STAYS);
        expect([line(), drawn()]).toEqual(["YouTube can wait. You asked Cortex to say so.", [null, 1, 0, 2]]);
        await page.stands({ ...WAITS, sites: SITES.map((site) => ({ ...site, waits: "never" })) });
        expect([page.title, drawn()]).toEqual(["YouTube no longer waits.", [null, 1, 0, 2]]);
    });

    it("names no Mac while somebody else looks on, and says nothing while nobody can say how the day stands", async () => {
        await open({ stands: { ...WAITS, hide_words: true } });
        expect(drawn()).toEqual(["16:20", 1, 1, 0]);
        await page.stands({ hide_words: false, link: "down" });
        expect(drawn()).toEqual([null, 0, 0, 2]);
    });

    it("goes on every minute, and is as wide as the window", async () => {
        await open({ stands: WAITS });
        const marker = () => Number(document.querySelector(".day .now")?.getAttribute("x")), before = marker();
        await page.passes(60_000);
        expect(marker()).toBeGreaterThan(before);
        expect(vi.getTimerCount()).toBe(1);
        page.width(900);
        await page.settle();
        expect(document.querySelector(".day")?.getAttribute("viewBox")).toMatch(/^0 0 900 /);
    });
});

it("claims nothing before anybody knows, and goes nowhere: there are the lines of the day, and not a word", async () => {
    await open({ stands: null });
    const seen = () => [page.title, line(), page.buttons, went, document.querySelectorAll(".day .lane").length, document.querySelectorAll(".day .name, .day .until").length];
    expect(seen()).toEqual(["YouTube", null, [], [], 1, 0]);
    await page.stands({ link: "unknown", ...STAYS });
    expect(seen()).toEqual(["YouTube", null, [], [], 1, 0]);
    await page.stands({ link: "down" });
    expect(page.title).toBe(GOAL);
});
