/** A new tab is opened a hundred times a day. It has to be complete the first time it is painted. */
import type { Page } from "playwright-core";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { UNKNOWN } from "../../between/snapshot";
import { Browser } from "../support/browser";
import { Cortex } from "../support/cortex";
import { dayNamed, GOAL } from "../support/documents";
import { Gallery, writes } from "../support/gallery";
import { Web } from "../support/web";

interface Seen {
    readonly first: number;
    readonly largest: number;
    readonly what: string;
    /** What has moved, from where to where. */
    readonly moved: readonly string[];
}
interface Shift extends PerformanceEntry {
    readonly sources: readonly { readonly node: Node | null; readonly previousRect: DOMRectReadOnly; readonly currentRect: DOMRectReadOnly }[];
}

function look(page: Page): Promise<Seen> {
    return page.evaluate(() => new Promise<Seen>((resolve) => {
        const seen = { first: 0, largest: 0, what: "", moved: new Array<string>() };
        const box = ({ x, y, width, height }: DOMRectReadOnly) => [x, y, width, height].map(Math.round).join(" ");
        const watch = (type: string, take: (entry: PerformanceEntry & { element?: Element }) => void) => {
            new PerformanceObserver((list) => { list.getEntries().forEach(take); }).observe({ type, buffered: true });
        };
        watch("paint", (entry) => { if (entry.name === "first-contentful-paint") seen.first = entry.startTime; });
        watch("largest-contentful-paint", (entry) => { seen.largest = entry.startTime; seen.what = entry.element?.textContent ?? ""; });
        watch("layout-shift", (entry) => {
            for (const { node, previousRect, currentRect } of (entry as Shift).sources) {
                seen.moved.push(`${node?.nodeName ?? "something"} ${node?.textContent?.slice(0, 40) ?? ""}: ${box(previousRect)} to ${box(currentRect)} at ${Math.round(entry.startTime)} ms, of ${innerWidth} ${innerHeight}`);
            }
        });
        // On a slow Mac the browser says later what it has painted. Whatever moves does so in the moment after that.
        const look = (tries: number) => { setTimeout(() => { if (seen.largest > 0 || tries === 0) resolve(seen); else look(tries - 1); }, 300); };
        look(20);
    }));
}

describe("in a real browser", () => {
    let web: Web, cortex: Cortex, browser: Browser;
    beforeAll(async () => {
        web = await Web.open();
        cortex = new Cortex();
        await cortex.start();
        browser = await Browser.open({ cortex, web });
        await browser.finds("up");
    });
    afterAll(async () => { await browser.close(); await cortex.stop(); await web.close(); });

    it.each(["newtab.html", "popup.html"])("%s is all there from the first paint on, every time, and nothing in it moves", async (name) => {
        const { title, detail } = dayNamed("two Macs");
        for (let time = 0; time < 8; time += 1) {
            // Every other time the worker sleeps. A page does not need it for that.
            if (time % 2 === 1) await browser.sleep();
            const page = name === "newtab.html" ? await browser.newTab() : await browser.page(name);
            await page.getByText(title).first().waitFor();
            await page.waitForTimeout(300);
            const { first, largest, what, moved } = await look(page);
            expect([title, detail], `the ${time}th time`).toContain(what);
            expect([largest - first, moved], `the ${time}th time`).toEqual([0, []]);
            await page.close();
        }
    });
});

it("nothing moves in it either for whoever has a mouse, where macOS shows a scrollbar that takes room", async () => {
    const web = await Web.open(), cortex = new Cortex();
    await cortex.start();
    const browser = await Browser.open({ cortex, web, hasMouse: true });
    try {
        await browser.finds("up");
        // Once there is more than the window has room for, and once there is not.
        for (const [height, goesOn] of [[500, true], [1_000, false]] as const) {
            const page = await browser.newTab();
            await page.setViewportSize({ width: 1_280, height });
            await page.reload();
            await page.getByText(dayNamed("two Macs").title).first().waitFor();
            const { moved } = await look(page);
            const found = await page.evaluate(() => [document.documentElement.scrollHeight > innerHeight, document.body.clientWidth, document.querySelector("svg.page")?.getBoundingClientRect().width]);
            expect([moved, ...found], `${height} px high`).toEqual([[], goesOn, 1_265, 1_265]);
        }
    } finally {
        await browser.close();
        await cortex.stop();
        await web.close();
    }
});

it("the lines stand still when the words come, once in every run of the browser", async () => {
    const gallery = await Gallery.open();
    try {
        for (const [width, height] of [[1_280, 800], [1_440, 900], [1_920, 1_080]] as const) {
            const page = await gallery.show({ page: "newtab", ui: UNKNOWN, width, height });
            const top = () => page.locator("svg.page").evaluate((lines) => lines.getBoundingClientRect().top);
            const across = () => page.locator("svg.page .lane").getAttribute("d");
            const before = await top(), from = await across();
            await writes(page, "session", { ui: { ...UNKNOWN, link: "up", hide_words: false } });
            await page.getByText(GOAL).waitFor();
            expect(Math.abs(await top() - before)).toBeLessThan(1);
            expect([await page.locator("svg.page .name").count(), await across()]).toEqual([2, from]);
        }
    } finally {
        await gallery.close();
    }
});
