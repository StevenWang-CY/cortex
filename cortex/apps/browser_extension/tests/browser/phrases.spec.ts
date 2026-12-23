/** Large words in Chinese and Japanese: their lines end between words, at whatever width. */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { Gallery, type Look, LONGEST_CHINESE, STAYING, VIDEO } from "../support/gallery";

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open(); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

const GOALS = [
    "把分布式系统那一章写完，再把参考文献和那一张没有画完的图检查一遍", LONGEST_CHINESE.slice(0, 90),
    "分散システムの章を書き終えて、それから参考文献をもう一度確認する", "写完「分布式系统」第三章（共识算法）的初稿",
];

/** Runs in the page: how the text of this element is broken into lines, and which breaks fall inside a word. */
function broken(selector: string): { readonly lines: number; readonly inside: readonly string[] } {
    const element = document.querySelector(selector);
    if (!element) throw new Error(`there is no ${selector}`);
    const letters: { readonly letter: string; readonly top: number }[] = [];
    const nodes = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    while (nodes.nextNode()) {
        const node = nodes.currentNode as Text;
        for (let at = 0; at < node.length; at += 1) {
            const range = document.createRange();
            range.setStart(node, at);
            range.setEnd(node, at + 1);
            letters.push({ letter: node.data[at] ?? "", top: Math.round(range.getBoundingClientRect().top) });
        }
    }
    const text = letters.map(({ letter }) => letter).join("");
    const inside: string[] = [];
    for (const { segment, index, isWordLike } of new Intl.Segmenter(undefined, { granularity: "word" }).segment(text)) {
        if (!isWordLike) continue;
        const tops = letters.slice(index, index + segment.length).map(({ top }) => top);
        if (new Set(tops).size > 1) inside.push(segment);
    }
    return { lines: new Set(letters.map(({ top }) => top)).size, inside };
}

const WIDTHS = [420, 500, 640, 760, 900, 1_024, 1_180, 1_280, 1_440, 1_680, 1_920];
const PLACES: readonly (readonly [string, string, readonly number[], (goal: string) => Look])[] = [
    ["the popup", ".goal", [360], (title) => ({ page: "popup", change: { title } })],
    ["a new tab", "h1", WIDTHS, (title) => ({ page: "newtab", change: { title } })],
    ["the page that stands in", "h1", WIDTHS, (title) => ({ page: "away", search: VIDEO, ui: STAYING, change: { title } })],
    ["the button for tomorrow", ".evening .press", [360], (name) => ({ page: "popup", day: "day ended", change: { begin: { id: "file", title: `Begin tomorrow at ${name}` } } })],
    ["what has come of it", ".evening .begun", WIDTHS, (name) => ({ page: "newtab", day: "tomorrow is set", change: { begin: { id: "file", title: "", note: `Tomorrow begins at ${name}.` } } })],
];

describe.each(PLACES)("in %s", (_, selector, widths, look) => {
    it.each(GOALS)("no line ends inside a word: %s", async (goal) => {
        let page: Page | null = null, wrapped = 0;
        for (const width of widths) {
            if (page) await page.setViewportSize({ width, height: 800 });
            else page = await gallery.show({ ...look(goal), width });
            const { lines, inside } = await page.evaluate(broken, selector);
            expect([width, inside]).toEqual([width, []]);
            if (lines > 1) wrapped += 1;
        }
        // Otherwise there was nothing to see here.
        expect(wrapped).toBeGreaterThan(0);
    });
});
