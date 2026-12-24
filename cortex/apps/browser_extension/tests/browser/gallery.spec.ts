/** Every page in every state, in both colour schemes. With SHOTS set to a folder, it leaves the pictures there. */
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { DAYS, SUGGESTIONS } from "../support/documents";
import { Gallery, LONGEST, LONGEST_CHINESE, press, states } from "../support/gallery";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const { SHOTS } = process.env;

let gallery: Gallery;
beforeAll(async () => {
    gallery = await Gallery.open();
    if (SHOTS) mkdirSync(SHOTS, { recursive: true });
});
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

/** Runs in the page: everything that is wrong with what one sees. */
function faults(): string[] {
    const found: string[] = [];
    const seen = [...document.querySelectorAll<HTMLElement | SVGElement>("body *")].filter((element) => element.getClientRects().length > 0 && !element.closest(".unseen"));
    const named = (element: Element) => `<${element.tagName.toLowerCase()} class="${element.getAttribute("class") ?? ""}"> ${element.textContent?.slice(0, 40) ?? ""}`;
    const mark = getComputedStyle(document.body).getPropertyValue("--mark").trim().toLowerCase();
    const [red = 0, green = 0, blue = 0] = [1, 3, 5].map((at) => parseInt(mark.slice(at, at + 2), 16));

    if (document.documentElement.lang !== "en") found.push("the page does not say in which language it is");
    if (!document.title) found.push("the page has no title");
    if (document.documentElement.scrollWidth > innerWidth) found.push(`it is ${document.documentElement.scrollWidth} wide in a window of ${innerWidth}`);
    const { bottom = 0 } = document.getElementById("app")?.getBoundingClientRect() ?? {};
    if (document.documentElement.scrollHeight > Math.ceil(Math.max(innerHeight, bottom + scrollY))) found.push("one can scroll beyond its end");
    const marked = seen.filter((element) => {
        const { backgroundColor, fill } = getComputedStyle(element);
        return [backgroundColor, element instanceof SVGElement ? fill : ""].includes(`rgb(${red}, ${green}, ${blue})`);
    });
    if (marked.length > 1) found.push(`the highlighter is in ${marked.length} places: ${marked.map(named).join("; ")}`);
    const main = seen.filter((element) => element.matches(".press.main, .press.marked"));
    if (main.length > 1) found.push(`${main.length} buttons stand out: ${main.map(named).join("; ")}`);
    if (document.querySelectorAll("h1, h2").length === 0) found.push("nothing says what this is");
    // Whatever is cut off can be read by pointing at it, and nothing else says twice what it says already.
    for (const element of seen.filter((one) => one.matches(".line, .goal, h1"))) element.dispatchEvent(new PointerEvent("pointerenter"));
    for (const element of seen) {
        const { textTransform, overflowX, overflowY, fontVariantCaps } = getComputedStyle(element);
        if (textTransform === "uppercase" || fontVariantCaps !== "normal") found.push(`in capitals: ${named(element)}`);
        // A field goes along with whoever writes in it.
        const cut = element instanceof HTMLElement && !(element instanceof HTMLInputElement)
            && ((overflowX !== "visible" && element.scrollWidth > element.clientWidth + 1) || (overflowY === "hidden" && element.scrollHeight > element.clientHeight + 1));
        if (cut && !element.closest("[title], .day")) {
            found.push(`cut off, and nobody can read the rest: ${named(element)}`);
        }
    }
    // The line below a field is the field's. No words stick to it, and no other line runs beside it.
    const field = document.querySelector(".writing input"), next = field?.nextElementSibling;
    if (field && next?.matches(".foot") && getComputedStyle(next).borderTopStyle !== "none") found.push(`a second line below the field: ${named(next)}`);
    if (field && next && next.getBoundingClientRect().top - field.getBoundingClientRect().bottom < (next.matches(".foot") ? 0 : 6)) found.push(`too close to the field: ${named(next)}`);
    // The name of a Mac stands before its line, and nothing that is drawn comes near it.
    for (const day of seen.filter((element) => element.matches("svg.day"))) {
        const column = Math.max(...[...day.querySelectorAll(".name")].map((name) => name.getBoundingClientRect().right));
        const near = [...day.querySelectorAll(".lane, .hour, .stay, .spoke, .under, .why, .now, .held")].filter((part) => part.getBoundingClientRect().width > 0 && part.getBoundingClientRect().left < column + 10);
        found.push(...near.map((part) => `on the names of the Macs: ${named(part)}`));
        const words = [...day.querySelectorAll("text")].map((element) => [named(element), element.getBoundingClientRect()] as const);
        for (const [index, [one, a]] of words.entries()) {
            if (a.left < 0 || a.right > innerWidth) found.push(`it reaches out of the window: ${one}`);
            for (const [other, b] of words.slice(index + 1)) if (Math.min(a.right, b.right) > Math.max(a.left, b.left) - 4 && Math.min(a.bottom, b.bottom) > Math.max(a.top, b.top) + 1) found.push(`they touch: ${one} and ${other}`);
        }
    }
    // What is selected is highlighted as well.
    if (marked.length > 0 && document.activeElement instanceof HTMLInputElement && document.activeElement.selectionEnd !== document.activeElement.selectionStart) found.push("the highlighter is on the selection and somewhere else");
    const own = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (own.nextNode()) if (/\b[A-Z]{5,}\b/.test(own.currentNode.textContent ?? "")) found.push(`in capitals: ${own.currentNode.textContent}`);
    const rows = [...document.querySelectorAll<HTMLElement>("button, a, h1, p, dt, dd, input")].filter((element) => element.getClientRects().length > 0 && !element.closest(".unseen"));
    for (const [index, one] of rows.entries()) for (const other of rows.slice(index + 1)) {
        if (one.contains(other) || other.contains(one)) continue;
        const [a, b] = [one.getBoundingClientRect(), other.getBoundingClientRect()];
        if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1) found.push(`on top of each other: ${named(one)} and ${named(other)}`);
    }
    return found;
}

interface Edge { readonly name: string; readonly left: number; readonly right: number; readonly top: number; readonly bottom: number }

/** Runs in the page: goes to one of the elements that cut off their own words, and says where it does so. */
function edge(index: number): Edge | null {
    const all = [...document.querySelectorAll("body *")].filter((element) => element instanceof HTMLElement);
    const element = all.filter((one) => getComputedStyle(one).overflowY !== "visible" && one.innerText.trim() !== "" && one.getClientRects().length > 0 && !one.closest(".unseen, .day"))[index];
    if (!element) return null;
    element.scrollIntoView({ block: "center" });
    const { left, right, top, bottom } = element.getBoundingClientRect();
    return { name: element.innerText.slice(0, 40), left, right, top, bottom };
}

/** Runs in the page: whether there is more than one colour in one of these rows of a picture. */
async function inked({ picture, rows }: { picture: string; rows: readonly number[] }): Promise<boolean> {
    const bitmap = await createImageBitmap(await (await fetch(`data:image/png;base64,${picture}`)).blob());
    const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d");
    if (!context) throw new Error("nothing to draw on");
    context.drawImage(bitmap, 0, 0);
    return rows.some((row) => {
        const pixels = new Uint32Array(context.getImageData(0, row, bitmap.width, 1).data.buffer);
        return pixels.some((pixel) => pixel !== pixels[0]);
    });
}

/** Where a text is cut off, neither the marks above its first line nor the tails of its last one are, and the tops of the next one do not show. */
async function frayed(page: Page): Promise<string[]> {
    const found: string[] = [];
    for (let index = 0; ; index += 1) {
        const one = await page.evaluate(edge, index);
        if (!one) return found;
        // A pixel of the page is two rows high here. The edge may lie within a row, and then this row shows faintly.
        const [top, bottom] = [one.top * 2, one.bottom * 2];
        for (const [side, rows] of [["upper", [Math.floor(top), Math.round(top)]], ["lower", [Math.round(bottom) - 1, Math.ceil(bottom) - 1]]] as const) {
            const y = Math.floor(Math.min(...rows) / 2);
            const picture = await page.screenshot({ clip: { x: Math.floor(one.left), y, width: Math.ceil(one.right - one.left), height: 2 } });
            if (await page.evaluate(inked, { picture: picture.toString("base64"), rows: rows.map((row) => row - y * 2) })) found.push(`frayed at its ${side} edge: ${one.name}`);
        }
    }
}

interface Axe { run(): Promise<{ violations: { id: string; nodes: { html: string; failureSummary?: string }[] }[] }> }

async function complaints(page: Page): Promise<string[]> {
    await page.evaluate(AXE);
    return page.evaluate(async () => {
        const { violations } = await (globalThis as unknown as { axe: Axe }).axe.run();
        return violations.flatMap(({ id, nodes }) => nodes.map(({ html, failureSummary = "" }) => `${id}: ${html.slice(0, 160)} ${failureSummary}`));
    });
}

describe.each([["light", false], ["dark", true]] as const)("in the %s", (scheme, dark) => {
    it.each(states(Object.keys(DAYS), Object.keys(SUGGESTIONS)).map((state) => [state.name, state] as const))("%s", async (name, state) => {
        const page = await gallery.show({ ...state, dark });
        await press(page, ...state.presses ?? []);
        // That nobody has heard it is only known a moment later, and moves what stands below.
        if (state.deaf) await page.locator(".trouble").waitFor();
        const app = await page.locator("#app").boundingBox();
        if (SHOTS && app) {
            const file = path.join(SHOTS, `${name.replace(/[^\w]+/g, "-")}-${scheme}.png`);
            await page.screenshot(state.page === "popup" ? { path: file, clip: app } : { path: file, fullPage: true });
        }
        expect(await page.evaluate(faults)).toEqual([]);
        expect(await frayed(page)).toEqual([]);
        expect(await complaints(page)).toEqual([]);
        if (state.page === "popup") {
            // Chrome shows no more than this much of a popup without scrolling.
            expect(app?.width).toBe(360);
            expect(app?.height).toBeLessThanOrEqual(600);
        }
        if (state.page === "away") {
            // Whoever has asked to be kept from a site sees at once how to go on, and how to go back.
            const below = await page.evaluate(() => [...document.querySelectorAll("button")].filter((button) => button.getBoundingClientRect().bottom > innerHeight).map(({ textContent }) => textContent));
            expect(below).toEqual([]);
        }
    });
});

it.each([["English", LONGEST], ["Chinese", LONGEST_CHINESE]])("cuts a long goal in %s between two lines, in a window of any width", async (_, title) => {
    const page = await gallery.show({ page: "newtab", change: { title } });
    for (let width = 400; width <= 1_720; width += 55) {
        await page.setViewportSize({ width, height: 900 });
        await page.evaluate(() => new Promise((resolve) => { requestAnimationFrame(() => { requestAnimationFrame(resolve); }); }));
        expect({ width, frayed: await frayed(page) }).toEqual({ width, frayed: [] });
    }
});

it.each([["an afternoon", {}], ["the twelve-hour clock", { hours24: false }], ["the evening", { day: "day ended" }]] as const)("a new tab has room for each of its parts in a window of any width: %s", async (_, { day, ...change }: { day?: string; hours24?: boolean }) => {
    const page = await gallery.show({ page: "newtab", ...(day ? { day } : {}), change });
    for (let width = 500; width <= 1_720; width += 60) {
        await page.setViewportSize({ width, height: 900 });
        await page.evaluate(() => new Promise((resolve) => { requestAnimationFrame(() => { requestAnimationFrame(resolve); }); }));
        const found = await page.evaluate(() => {
            const wrapped = [...document.querySelectorAll<HTMLElement>(".over .press, .over h2, .week p, header .press")]
                .filter((one) => { const words = document.createRange(); words.selectNodeContents(one); return new Set([...words.getClientRects()].map(({ top }) => Math.round(top))).size > 1 || one.scrollWidth > one.clientWidth; })
                .map(({ textContent }) => textContent);
            const [first, second] = [...document.querySelectorAll(".below > *")].map((one) => one.getBoundingClientRect());
            return { wrapped, columns: first && second && second.left > first.right ? 2 : 1, wide: document.documentElement.scrollWidth };
        });
        expect({ width, ...found }).toEqual({ width, wrapped: [], columns: width > 860 ? 2 : 1, wide: width });
    }
});
