/**
 * What the pages do while nothing happens. Counted, not timed: on a busy machine
 * times vary by a factor of four, while counts stay what they are.
 */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { today } from "../support/cortex";
import { Gallery, type Look, STAYING, VIDEO } from "../support/gallery";

const WATCHED_MS = 6_000;

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open(); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

const running = today("two Macs", 1);

/** Everything Chromium does for this page in six seconds. */
async function watch(page: Page): Promise<Record<string, number>> {
    // What was read to those who listen goes from the page once, ten seconds later.
    await page.waitForFunction(() => !document.querySelector("body > [role=status]")?.textContent, undefined, { timeout: 30_000 });
    // It may still be busy with the beginning. And at the full minute the marker of a day moves on.
    const left = 60_000 - (Date.now() % 60_000);
    await page.waitForTimeout(left < WATCHED_MS + 3_000 ? left + 1_000 : 1_500);
    const devtools = await page.context().newCDPSession(page);
    const counts: Record<string, number> = { FireAnimationFrame: 0, Paint: 0, Layout: 0, TimerFire: 0, FunctionCall: 0 };
    devtools.on("Tracing.dataCollected", ({ value }) => {
        for (const { name, ph } of value as unknown as { name: string; ph: string }[]) if (name in counts && "XIi".includes(ph)) counts[name] = (counts[name] ?? 0) + 1;
    });
    const over = new Promise((resolve) => { devtools.once("Tracing.tracingComplete", resolve); });
    await devtools.send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { includedCategories: ["devtools.timeline", "disabled-by-default-devtools.timeline"] } });
    await page.waitForTimeout(WATCHED_MS);
    await devtools.send("Tracing.end");
    await over;
    return counts;
}

const NOTHING = { FireAnimationFrame: 0, Paint: 0, Layout: 0 };

describe("at rest", () => {
    it.each<[string, Look]>([
        ["the new tab", { page: "newtab", running }],
        ["the new tab without Cortex", { page: "newtab", running, ui: { link: "down" } }],
        ["the new tab while somebody stays on one thing", { page: "newtab", running, ui: STAYING }],
        ["the new tab in a pause", { page: "newtab", running: today("paused", 1) }],
        ["the popup", { page: "popup", running }],
        ["the popup with a suggestion", { page: "popup", running, suggestion: "proposed" }],
        ["the popup while a step is being made", { page: "popup", running, suggestion: "working" }],
        ["the popup after it", { page: "popup", running, suggestion: "done" }],
        ["the new tab in the evening", { page: "newtab", running: today("day ended", 1) }],
        ["the popup in the evening", { page: "popup", running: today("day ended", 1) }],
        ["the setup page, once connected", { page: "setup", running }],
        ["the page that stands in", { page: "away", running, search: VIDEO, ui: STAYING }],
    ])("%s draws nothing", async (_, look) => {
        const page = await gallery.show(look);
        const counts = await watch(page);
        expect(counts).toMatchObject(NOTHING);
        // It waits for the full minute. Nothing else has a clock.
        expect(counts.TimerFire).toBe(0);
    });

    it.each(["newtab", "popup"] as const)("nobody asks the worker for anything: %s", async (page) => {
        const shown = await gallery.show({ page, running });
        const told = await shown.evaluate(() => (globalThis as unknown as { told: { type: string }[] }).told.map(({ type }) => type));
        // It only says that it is open.
        expect(told).toEqual(["look"]);
    });
});

describe("the look", () => {
    it("has the voice in it, and not a stand-in from the system", async () => {
        const page = await gallery.show({ page: "newtab", running });
        expect(await page.evaluate(() => [...document.fonts].filter(({ status }) => status === "loaded").map(({ family }) => family.replace(/"/g, "")))).toContain("Ysabeau Office");
    });

    it("draws the line of the day with nothing but moves", async () => {
        const page = await gallery.show({ page: "newtab", running, drawn: false });
        const moved = await page.evaluate(() => document.getAnimations().map((one) => (one.effect as KeyframeEffect).getKeyframes().flatMap((frame) => Object.keys(frame))).flat()
            .filter((name) => !["offset", "computedOffset", "easing", "composite"].includes(name)));
        expect(moved.length).toBeGreaterThan(0);
        expect(new Set(moved)).toEqual(new Set(["transform"]));
    });
});

describe("somebody who does not want things to move", () => {
    it("sees the line at once", async () => {
        const page = await gallery.show({ page: "newtab", running, drawn: false });
        await page.emulateMedia({ reducedMotion: "reduce" });
        expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
    });
});
