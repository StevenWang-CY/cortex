/** What somebody has asked the system for holds on our pages as well: scrollbars that are always there, more contrast, few colours. */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { Gallery, type Look, VIDEO } from "../support/gallery";

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open({ bars: true }); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

/** As wide as those of macOS for whoever has a mouse. */
const BAR = 15, BARS = `::-webkit-scrollbar { width: ${BAR}px; height: ${BAR}px; }`;

describe("scrollbars that take room", () => {
    it.each<[string, Look]>([
        ["the new tab", { page: "newtab", height: 600 }], ["the new tab, narrow", { page: "newtab", width: 500, height: 600 }], ["the setup page", { page: "setup", height: 600 }],
    ])("%s is drawn for the room that is left, at once and not in a minute", async (_, look) => {
        const page = await gallery.show(look), left = (look.width ?? 1_280) - BAR;
        await page.addStyleTag({ content: BARS });
        await expect.poll(() => page.evaluate(() => [document.documentElement.clientWidth, document.querySelector("svg.day")?.getAttribute("width"), document.documentElement.scrollWidth])).toEqual([left, String(left), left]);
    });

    it("a new tab with room for everything has none", async () => {
        const page = await gallery.show({ page: "newtab", height: 900 });
        await page.addStyleTag({ content: BARS });
        expect(await page.evaluate(() => [document.documentElement.clientWidth, document.documentElement.clientHeight])).toEqual([1_280, 900]);
    });

    it("the popup gives some of its margin for one, and gets no second one below", async () => {
        const page = await gallery.show({ page: "popup", height: 300 });
        await page.addStyleTag({ content: BARS });
        const { wide, high, ends } = await page.evaluate(() => ({
            wide: document.documentElement.clientWidth, high: document.documentElement.clientHeight,
            ends: Math.max(...[...document.querySelectorAll("button, .line > *, .hour")].map((one) => one.getBoundingClientRect().right)),
        }));
        expect([wide, high, ends <= wide]).toEqual([360 - BAR, 300, true]);
    });
});

type Colour = readonly [red: number, green: number, blue: number];

/** How these look on the page, whatever they are made of. */
const colours = (page: Page, ...asked: readonly (readonly [selector: string, property: string])[]): Promise<Colour[]> => page.evaluate((wanted) => {
    const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    if (!canvas) throw new Error("there is no canvas");
    return wanted.map(([selector, property]) => {
        const element = document.querySelector(selector);
        if (!element) throw new Error(`there is no ${selector}`);
        for (const colour of [getComputedStyle(document.body).backgroundColor, getComputedStyle(element).getPropertyValue(property)]) {
            canvas.fillStyle = colour;
            canvas.fillRect(0, 0, 1, 1);
        }
        const [red = 0, green = 0, blue = 0] = canvas.getImageData(0, 0, 1, 1).data;
        return [red, green, blue] as const;
    });
}, asked);

function contrast(one: Colour | undefined, other: Colour | undefined): number {
    const light = (colour: Colour = [0, 0, 0]): number => {
        const [red = 0, green = 0, blue = 0] = colour.map((value) => (value <= 10.31 ? value / 3_294.6 : ((value / 255 + 0.055) / 1.055) ** 2.4));
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
    };
    const [bright = 0, dark = 0] = [light(one), light(other)].sort((left, right) => right - left);
    return (bright + 0.05) / (dark + 0.05);
}

describe.each([false, true])("more contrast, dark: %s", (dark) => {
    it.each<[string, Look, string]>([["the popup", { page: "popup" }, ".line > span"], ["the new tab", { page: "newtab" }, ".aside"]])("%s has lines that can be seen, and no faint words", async (_, look, faint) => {
        const page = await gallery.show({ ...look, dark });
        const measured = async () => {
            const [paper, rule, between, hour, words] = await colours(page, ["body", "background-color"], [".rows > li:first-child", "border-top-color"], [".rows > li:nth-child(2)", "border-top-color"], [".hour", "stroke"], [faint, "color"]);
            return { lines: Math.min(...[rule, hour].map((line) => contrast(line, paper))), between: contrast(between, paper), words: contrast(words, paper) };
        };
        const before = await measured();
        await page.emulateMedia({ contrast: "more" });
        const after = await measured();
        expect(after.lines).toBeGreaterThanOrEqual(3);
        expect(before.lines).toBeLessThan(2);
        // The finer line, between two rows, is then as strong as the one above them was before.
        expect(before.between).toBeLessThan(before.lines);
        expect(after.between).toBeGreaterThanOrEqual(before.lines);
        expect(after.words).toBeGreaterThan(Math.max(before.words, 6.5));
    });
});

describe.each([false, true])("few colours, dark: %s", (dark) => {
    /** How much ink there is in the place of a ring, from none to 1. */
    const inked = async (page: Page, index: number): Promise<number> => {
        const box = await page.locator(".stops > li").nth(index).boundingBox();
        if (!box) throw new Error("there is no step");
        const picture = (await page.screenshot({ clip: { x: box.x, y: box.y + 14, width: 9, height: 9 } })).toString("base64");
        return page.evaluate(async (data) => {
            const bitmap = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob());
            const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d");
            if (!context) throw new Error("nothing to draw on");
            context.drawImage(bitmap, 0, 0);
            const { data: pixels } = context.getImageData(0, 0, bitmap.width, bitmap.height);
            const light = Array.from({ length: pixels.length / 4 }, (_, at) => (pixels[at * 4] ?? 0) / 255);
            // The corners are paper, and the darkest or lightest of all is ink.
            const [paper = 0] = light;
            return light.reduce((sum, one) => sum + Math.abs(one - paper), 0) / light.length;
        }, picture);
    };

    it("one still sees how a step stands", async () => {
        const rings: number[] = [];
        for (const [suggestion, index] of [["proposed", 0], ["working", 1], ["done", 0], ["left after a failure", 1], ["uncertain", 1]] as const) {
            const page = await gallery.show({ page: "popup", suggestion, dark });
            await page.emulateMedia({ forcedColors: "active", colorScheme: dark ? "dark" : "light" });
            rings.push(await inked(page, index));
        }
        const [proposed = 0, working = 0, done = 0, failed = 0, unsure = 0] = rings;
        expect(Math.min(...rings)).toBeGreaterThan(0.1);
        // A ring, one with a point in it, a full one, one with a stroke through it, a broken one.
        expect([working > proposed, done > 1.4 * working, failed > proposed, unsure < proposed]).toEqual([true, true, true, true]);
    });

    it("a filled button has an edge", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "done", dark });
        await page.emulateMedia({ forcedColors: "active", colorScheme: dark ? "dark" : "light" });
        expect(await page.locator(".press.marked").evaluate((one) => getComputedStyle(one).borderTopWidth)).toBe("1px");
    });
});

it("the page that stands in says all of it at once where there is little room", async () => {
    const page = await gallery.show({ page: "away", search: VIDEO, width: 500, height: 500 });
    await page.addStyleTag({ content: BARS });
    expect(await page.evaluate(() => [document.documentElement.scrollHeight <= innerHeight, document.documentElement.scrollWidth <= innerWidth])).toEqual([true, true]);
});
