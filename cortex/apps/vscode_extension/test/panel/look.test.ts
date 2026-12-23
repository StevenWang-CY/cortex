/** The panel in every state. With SHOTS set to a folder, it leaves pictures there. */
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import views from "../../../../../contracts/views.json";
import { named, type Shown, SideBar, STATES, up } from "./side-bar";
import { DEFAULTS, type ThemeName, THEMES } from "./themes";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const { SHOTS } = process.env;
const DAY = up(views.day["two Macs"]), DONE = up(views.day["two Macs"], views.suggestion.done);

let bar: SideBar;
beforeAll(async () => {
    bar = await SideBar.open();
    if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
afterEach(() => bar.clear());
afterAll(() => bar.close());

/** Leave a picture of the whole panel. */
async function picture({ page }: Shown, name: string): Promise<void> {
    const box = SHOTS ? await page.locator("#app").boundingBox() : null;
    if (SHOTS && box) await page.screenshot({ path: path.join(SHOTS, `${name.replace(/[^\w]+/g, "-")}.png`), clip: { ...box, height: Math.max(box.height, 1) } });
}

/** Runs in the page: whatever is cut off, squeezed or louder than it may be. */
function faults(): string[] {
    const found: string[] = [], wide = document.documentElement.clientWidth;
    const named = (element: Element): string => `<${element.tagName.toLowerCase()} class="${element.getAttribute("class") ?? ""}"> ${element.textContent.slice(0, 40)}`;
    const marked = document.querySelectorAll(".now, .press.marked").length;
    if (document.documentElement.scrollWidth > wide) found.push(`the page is ${document.documentElement.scrollWidth} wide in a panel of ${wide}`);
    if (marked > 1) found.push(`the highlighter is in ${marked} places`);
    if (document.querySelectorAll(".press.main, .press.marked").length > 1) found.push("more than one button stands out");
    for (const element of document.querySelectorAll<HTMLElement>("#app *")) {
        if (element.closest("svg, .unseen")) continue;
        const { left, right, width, height } = element.getBoundingClientRect(), { textOverflow, lineHeight } = getComputedStyle(element);
        if (left < -0.5 || right > wide + 0.5) found.push(`beyond the edge: ${named(element)}`);
        // Whatever ends in dots can be read in full by pointing at it, and the lines of the day run on to the edge.
        const isMeant = (textOverflow === "ellipsis" && element.closest("[title]")) || element.querySelector("svg");
        if (element.clientWidth > 0 && element.scrollWidth > element.clientWidth + 1 && !isMeant) found.push(`cut off: ${named(element)}`);
        if (width < 90 && height / parseFloat(lineHeight) > 2.5) found.push(`squeezed to ${Math.round(width)} px: ${named(element)}`);
    }
    return found;
}

/** Runs in the page: how many lines the titles take, and where one of them ends in the middle of a word. */
function torn(): { readonly lines: number; readonly found: readonly string[] } {
    const found: string[] = [];
    let lines = 0;
    for (const title of document.querySelectorAll(".title")) {
        const words = new Set([...new Intl.Segmenter(undefined, { granularity: "word" }).segment(title.textContent)].map(({ index }) => index));
        let line = Number.NEGATIVE_INFINITY, read = "";
        for (const node of title.childNodes) {
            const text = node.textContent ?? "";
            for (let index = 0; index < text.length; index += 1) {
                const range = document.createRange();
                range.setStart(node, index);
                range.setEnd(node, index + 1);
                const { top, height } = range.getBoundingClientRect();
                // The letters of one line are not all of the same height.
                if (top > line + height / 2) {
                    [line, lines] = [top, lines + 1];
                    if (!words.has(read.length)) found.push(`${read}|${text.slice(index)}`);
                }
                read += text.charAt(index);
            }
        }
    }
    return { lines, found };
}

interface Axe { run(): Promise<{ violations: { id: string; nodes: { html: string; failureSummary?: string }[] }[] }> }

async function complaints({ page }: Shown): Promise<string[]> {
    await page.evaluate(AXE);
    return page.evaluate(async () => {
        const { violations } = await (globalThis as unknown as { axe: Axe }).axe.run();
        return violations.flatMap(({ id, nodes }) => nodes.map(({ html, failureSummary = "" }) => `${id}: ${html.slice(0, 160)} ${failureSummary}`));
    });
}

describe.each([170, 220, 280, 320, 420, 900])("at %i px", (width) => {
    it("nothing is cut off, squeezed or too loud, in any state", async () => {
        const shown = await bar.show({ width, theme: "Light 2026" }), found: string[] = [];
        for (const { name, snapshot, presses } of STATES) {
            await shown.draw(snapshot, presses);
            found.push(...(await shown.page.evaluate(faults)).map((fault) => `${name}: ${fault}`));
            await picture(shown, `${width} ${name}`);
        }
        expect([found, shown.problems]).toEqual([[], []]);
    });
});

it("a Chinese title goes on in the next line only between two words", async () => {
    const found: string[] = [];
    let lines = 0;
    for (const width of [170, 280, 320, 420]) {
        const shown = await bar.show({ width });
        for (const name of ["a Chinese goal", "Chinese words in a suggestion"]) {
            await shown.draw(named(name).snapshot);
            const title = await shown.page.evaluate(torn);
            lines += title.lines;
            found.push(...title.found.map((place) => `${width} px: ${place}`));
        }
    }
    expect(found).toEqual([]);
    // Eight titles, and some of them had to go on in the next line.
    expect(lines).toBeGreaterThan(12);
});

it("the hours keep the margin that the words have, and the lines of the Macs run on to the edge", async () => {
    const shown = await bar.show({ width: 300 });
    await shown.draw(DAY);
    const places = await shown.page.evaluate(() => {
        const extent = (selector: string): readonly number[] => {
            const drawn = document.querySelector<SVGPathElement>(selector)?.getBBox();
            return drawn ? [Math.floor(drawn.x), Math.floor(drawn.x + drawn.width)] : [];
        };
        return { hours: extent(".hour"), macs: extent(".lane"), words: document.querySelector("h1")?.getBoundingClientRect().left };
    });
    expect(places).toEqual({ hours: [20, 280], macs: [0, 300], words: 20 });
});

describe.each(DEFAULTS)("in the theme '%s'", (theme) => {
    it("everything can be read, has a name and is in its place", async () => {
        const shown = await bar.show({ theme }), found: string[] = [];
        for (const { name, snapshot, presses } of STATES) {
            await shown.draw(snapshot, presses);
            found.push(...(await complaints(shown)).map((complaint) => `${name}: ${complaint}`));
        }
        expect(found).toEqual([]);
    });

    it("the lines of the Macs can be told from what is behind them", async () => {
        const shown = await bar.show({ theme });
        await shown.draw(DAY);
        const [paper, lane, stay] = await colours(shown, ["html", "background-color"], [".lane", "stroke"], [".stay", "fill"]);
        expect(contrast(lane, paper)).toBeGreaterThanOrEqual(3);
        expect(contrast(stay, paper)).toBeGreaterThanOrEqual(4.5);
    });
});

type Colour = readonly [red: number, green: number, blue: number];

/** How these look over the side bar, whatever they are made of. */
async function colours({ page }: Shown, ...asked: readonly (readonly [selector: string, property: string])[]): Promise<Colour[]> {
    return page.evaluate((wanted) => {
        const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
        if (!canvas) throw new Error("there is no canvas");
        const behind = getComputedStyle(document.documentElement).backgroundColor;
        return wanted.map(([selector, property]) => {
            const element = document.querySelector(selector);
            if (!element) throw new Error(`there is no ${selector}`);
            for (const colour of [behind, getComputedStyle(element).getPropertyValue(property)]) {
                canvas.fillStyle = colour;
                canvas.fillRect(0, 0, 1, 1);
            }
            const [red = 0, green = 0, blue = 0] = canvas.getImageData(0, 0, 1, 1).data;
            return [red, green, blue] as const;
        });
    }, asked);
}

function contrast(one: Colour | undefined, other: Colour | undefined): number {
    const light = (colour: Colour = [0, 0, 0]): number => {
        const [red = 0, green = 0, blue = 0] = colour.map((value) => (value <= 10.31 ? value / 3_294.6 : ((value / 255 + 0.055) / 1.055) ** 2.4));
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
    };
    const [bright = 0, dark = 0] = [light(one), light(other)].sort((left, right) => right - left);
    return (bright + 0.05) / (dark + 0.05);
}

const ALL = Object.keys(THEMES) as ThemeName[];

describe.each(ALL)("the colours of '%s'", (theme) => {
    it("are the only ones there are", async () => {
        const shown = await bar.show({ theme }), found: string[] = [];
        for (const { name, snapshot, presses } of STATES) {
            await shown.draw(snapshot, presses);
            found.push(...(await shown.page.evaluate(foreign, THEMES[theme].colours)).map((colour) => `${name}: ${colour}`));
        }
        expect(found).toEqual([]);
    });

    it("have a yellow in them that marks what can be taken back, and a label on it that can be read", async () => {
        const shown = await bar.show({ theme });
        await shown.draw(DONE);
        const [ground, label] = await colours(shown, [".press.marked", "background-color"], [".press.marked", "color"]);
        const [red = 0, green = 0, blue = 0] = ground ?? [];
        // Red and green alike, and much less blue: that is what yellow is.
        expect([Math.abs(red - green) < 60, Math.min(red, green) - blue > 80]).toEqual([true, true]);
        expect(contrast(label, ground)).toBeGreaterThanOrEqual(4.5);
        await picture(shown, `${theme} done`);
        await shown.draw(DAY);
        const [now] = await colours(shown, [".now", "fill"]);
        expect(now).toEqual(ground);
        await picture(shown, `${theme} day`);
    });
});

/** Runs in the page: every colour in it that is not the editor's. Only the label on the yellow is black or white. */
function foreign(editors: Readonly<Record<string, string>>): string[] {
    const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    const parts = (colour: string): readonly number[] => {
        if (!canvas) throw new Error("there is no canvas");
        canvas.clearRect(0, 0, 1, 1);
        // Thinned or not is no matter here.
        canvas.fillStyle = `rgb(from ${colour} r g b)`;
        canvas.fillRect(0, 0, 1, 1);
        return [...canvas.getImageData(0, 0, 1, 1).data].slice(0, 3);
    };
    const known = Object.values(editors).map(parts), found = new Set<string>();
    const isKnown = (colour: string, more: readonly (readonly number[])[] = []): boolean =>
        [...known, ...more].some((one) => one.every((value, index) => Math.abs(value - (parts(colour)[index] ?? 0)) <= 3));
    const COLOUR = /(?:rgba?|color|oklab|oklch|lab|lch)\([^)]*\)/g;
    for (const element of document.querySelectorAll("body, #app *")) {
        if (element.getClientRects().length === 0 || element.closest(".unseen")) continue;
        for (const part of [null, "::before", "::after"]) {
            const style = getComputedStyle(element, part);
            if (part && style.content === "none") continue;
            const drawn = element instanceof SVGElement ? [style.fill, style.stroke] : [style.color, style.backgroundColor, style.boxShadow, style.borderTopWidth === "0px" ? "" : style.borderTopColor];
            const marked = element.matches(".press.marked") ? [[0, 0, 0], [255, 255, 255]] : [];
            for (const colour of drawn.flatMap((value) => value.match(COLOUR) ?? [])) {
                if (!/(?:, 0\)|\/ 0\))$/.test(colour) && !isKnown(colour, marked)) found.add(`${colour} in <${element.tagName.toLowerCase()} class="${element.getAttribute("class") ?? ""}">${part ?? ""}`);
            }
        }
    }
    return [...found];
}
