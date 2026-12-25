/** Whatever language a goal is in, it is written in Cortex's own letters, or in regular ones that the system lends. */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { suggestionNamed } from "../support/documents";
import { Gallery, type Look, STAYING, TONGUES, VIDEO } from "../support/gallery";

const VOICE = "Ysabeau Office";

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open(); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

interface Font { readonly familyName: string; readonly postScriptName?: string; readonly isCustomFont: boolean }

/** What the letters of the goal are really taken from. */
async function fontsOf(page: Page): Promise<Font[]> {
    const devtools = await page.context().newCDPSession(page);
    await devtools.send("DOM.enable");
    await devtools.send("CSS.enable");
    const { root } = await devtools.send("DOM.getDocument");
    const { nodeId } = await devtools.send("DOM.querySelector", { nodeId: root.nodeId, selector: "h1" });
    const { fonts } = await devtools.send("CSS.getPlatformFontsForNode", { nodeId });
    return fonts;
}
/** Our files, each by the first letter in it. Of all others the page has no file, and the system lends them. */
const FILES = { "U+0": "voice", "U+180": "voice-latin", "U+370": "voice-greek", "U+400": "voice-cyrillic" };
const loaded = (page: Page): Promise<string[]> => page.evaluate((files) => (
    [...document.fonts].filter(({ status }) => status === "loaded").flatMap(({ unicodeRange }) => Object.entries(files).filter(([first]) => unicodeRange.toUpperCase().split("-")[0] === first).map(([, name]) => name)).sort()
), FILES);

const { Arabic, Hebrew, Thai, Tamil, ...own } = TONGUES;

describe.each(["popup", "newtab"] as const)("a goal in the %s", (where) => {
    it.each(Object.entries({
        ...own, English: "finish the failing parser test", Polish: "Zakończ żółty rozdział", Ukrainian: "Закінчити їхній ґрунтовний звіт №7", Kazakh: "Ғылыми жұмысты аяқтау",
        Yoruba: "Ṣe àtúnṣe ìdánwò kí ọ̀sán tó pọ́n", Azerbaijani: "Əvvəlcə testi düzəlt", Hawaiian: "ʻōlelo Hawaiʻi",
    }))("is all in Cortex's own letters: %s", async (_, title) => {
        const page = await gallery.show({ page: where, change: { title } });
        const fonts = await fontsOf(page);
        expect([new Set(fonts.map(({ familyName }) => familyName)), fonts.every(({ isCustomFont }) => isCustomFont)]).toEqual([new Set([VOICE]), true]);
    });

    // Another system has no such fonts to lend.
    it.runIf(process.platform === "darwin").each(Object.entries({ Arabic, Hebrew, Thai, Tamil, Malayalam: "ഉച്ചയ്ക്ക് മുമ്പ്", Sinhala: "දහවල්", Amharic: "ከምሳ በፊት" }))("is not bold where the letters are lent: %s", async (_, title) => {
        const page = await gallery.show({ page: where, change: { title } });
        const names = (await fontsOf(page)).map(({ postScriptName = "" }) => postScriptName).filter((name) => !name.startsWith("Ysabeau"));
        expect(names.length).toBeGreaterThan(0);
        expect(names.filter((name) => /bold|medium/i.test(name))).toEqual([]);
    });
});

interface Placed { readonly lines: readonly string[]; readonly indent: number }

/** Runs in the page: how the letters of this element stand in each of its lines, from left to right, and how far from its left edge they begin. */
function placed(selector: string): Placed {
    const element = document.querySelector(selector);
    if (!element) throw new Error(`there is no ${selector}`);
    const letters: { readonly letter: string; readonly left: number; readonly row: number }[] = [];
    const nodes = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    while (nodes.nextNode()) {
        const node = nodes.currentNode as Text;
        for (let at = 0; at < node.length; at += 1) {
            const range = document.createRange();
            range.setStart(node, at);
            range.setEnd(node, at + 1);
            const { left, top, height } = range.getBoundingClientRect();
            letters.push({ letter: node.data[at] ?? "", left, row: Math.round((top + height / 2) / 12) });
        }
    }
    const rows = [...new Set(letters.map(({ row }) => row))].sort((one, other) => one - other);
    return {
        lines: rows.map((which) => letters.filter(({ row }) => row === which).sort((one, other) => one.left - other.left).map(({ letter }) => letter).join("").trim()),
        indent: Math.min(...letters.map(({ left }) => left)) - element.getBoundingClientRect().left,
    };
}

/** The same words as an eye finds them that goes from left to right. */
const seen = (text: string): string => [...text].reverse().join("").replace("yp.resrap", "parser.py");

describe.each([["Arabic", Arabic], ["Hebrew", Hebrew]])("words in %s", (_, words) => {
    const row = { id: "file", title: words, detail: words }, proposed = suggestionNamed("proposed");
    it.each<[string, Look, string]>([
        ["a goal", { page: "newtab", change: { title: words } }, ".goal"], ["a goal in the popup", { page: "popup", change: { title: words } }, ".goal"],
        ["a goal that a site waits for", { page: "away", search: VIDEO, ui: STAYING, change: { title: words } }, "h1"],
        ["the title of a row", { page: "newtab", change: { pick_up: [row] } }, ".line > strong"], ["the place of a row", { page: "newtab", change: { pick_up: [row] } }, ".line > span"],
        ["a step", { page: "popup", ui: { suggestion: { ...proposed, ends: null, steps: [{ id: "docs", text: words, where: "docs.python.org", state: "proposed" }] } } }, ".stops strong"],
    ])("run from the right, with names in them that do not, and begin at the left like everything else: %s", async (what, look, selector) => {
        const page = await gallery.show({ ...look, width: 2_400 });
        // All of it in one line, in a line that is longer.
        await page.addStyleTag({ content: `body { width: auto !important; } ${selector}, .headline { max-width: none !important; font-size: 24px !important; } .line { grid-template-columns: max-content max-content !important; }` });
        const { lines, indent } = await page.evaluate(placed, selector);
        expect([lines, indent < 4]).toEqual([[seen(words)], true]);
        if (what === "a step") expect((await page.locator(selector).boundingBox())?.width).toBeGreaterThan(800);
    });
});

it.each<[string, readonly string[]]>([
    ["finish the failing parser test", []], ["naïve café, Größe", []], ["把分布式系统那一章写完", []],
    ["Исправить падающий тест", ["voice-cyrillic"]], ["Διορθώστε τον αναλυτή", ["voice-greek"]], ["Sửa lỗi phân tích", ["voice-latin"]],
])("a page loads no letters that are not on it: %s", async (title, more) => {
    const page = await gallery.show({ page: "newtab", day: "nothing yet", change: { title, title_is_goal: true } });
    expect(await loaded(page)).toEqual(["voice", ...more]);
});
