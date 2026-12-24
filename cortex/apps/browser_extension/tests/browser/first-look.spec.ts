/** A new tab is opened a hundred times a day. It has to be complete the first time it is painted. */
import type { Page } from "playwright-core";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { UNKNOWN } from "../../between/snapshot";
import { Browser } from "../support/browser";
import { Cortex } from "../support/cortex";
import { dayNamed, GOAL } from "../support/documents";
import { Gallery, writes } from "../support/gallery";
import { Web } from "../support/web";

interface Seen { readonly first: number; readonly largest: number; readonly what: string; readonly moved: number }

function look(page: Page): Promise<Seen> {
    return page.evaluate(() => new Promise<Seen>((resolve) => {
        const seen = { first: 0, largest: 0, what: "", moved: 0 };
        const watch = (type: string, take: (entry: PerformanceEntry & { element?: Element; value?: number }) => void) => {
            new PerformanceObserver((list) => { list.getEntries().forEach(take); }).observe({ type, buffered: true });
        };
        watch("paint", (entry) => { if (entry.name === "first-contentful-paint") seen.first = entry.startTime; });
        watch("largest-contentful-paint", (entry) => { seen.largest = entry.startTime; seen.what = entry.element?.textContent ?? ""; });
        watch("layout-shift", (entry) => { seen.moved += entry.value ?? 0; });
        setTimeout(() => { resolve(seen); }, 300);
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
            await page.waitForTimeout(300);
            const { first, largest, what, moved } = await look(page);
            expect([title, detail], `the ${time}th time`).toContain(what);
            expect([largest - first, moved]).toEqual([0, 0]);
            await page.close();
        }
    });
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
