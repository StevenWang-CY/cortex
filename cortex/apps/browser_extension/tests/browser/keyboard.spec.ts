/** Everything on our pages can be reached and pressed without a mouse, one always sees where one is, and never has to begin at the top again. */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { dayNamed, GOAL, QUESTION, suggestionNamed } from "../support/documents";
import { Gallery, type Look, reads, sites, STAYING, told, VIDEO, writes } from "../support/gallery";

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open(); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

interface Stop { readonly name: string; readonly seen: boolean; readonly inside: boolean }

/** What has the keyboard, if anything has. */
const here = (page: Page): Promise<Stop | null> => page.evaluate(() => {
    const { activeElement: at } = document;
    if (!at || at === document.body) return null;
    const { outlineStyle, outlineWidth, outlineColor, boxShadow } = getComputedStyle(at);
    const { left, top, right, bottom } = at.getBoundingClientRect();
    const ring = outlineStyle !== "none" && parseFloat(outlineWidth) >= 2 && outlineColor === getComputedStyle(document.body).color;
    return {
        name: at.getAttribute("aria-label") ?? at.textContent ?? "",
        // A field shows its caret, and a heavier line below.
        seen: ring || (at instanceof HTMLInputElement && boxShadow !== "none"),
        inside: left >= 0 && top >= 0 && right <= innerWidth + 1 && bottom <= document.documentElement.scrollHeight,
    };
});
const named = async (page: Page) => (await here(page))?.name ?? null;

/** They read what is there, and then they hit a key that presses something. */
async function strikes(page: Page, key: "Enter" | "Space"): Promise<void> {
    await reads(page);
    await page.keyboard.press(key);
}

/** Go through the page with the Tab key, once around. */
async function walk(page: Page): Promise<Stop[]> {
    const stops: Stop[] = [];
    for (let step = 0; step < 40; step += 1) {
        await page.keyboard.press("Tab");
        const stop = await here(page);
        if (!stop || (stops.length > 1 && stop.name === stops[0]?.name)) break;
        stops.push(stop);
    }
    return stops;
}

/** Go on with the Tab key until this has the keyboard. */
async function goTo(page: Page, name: string): Promise<void> {
    for (let step = 0; step < 40; step += 1) {
        await page.keyboard.press("Tab");
        if (await named(page) === name) return;
    }
    throw new Error(`the Tab key does not lead to "${name}"`);
}

describe.each([false, true])("with the Tab key, dark: %s", (dark) => {
    it.each<[string, Look]>([
        ["the popup", { page: "popup" }], ["a suggestion", { page: "popup", suggestion: "proposed" }], ["something done", { page: "popup", suggestion: "done" }],
        ["the popup while somebody stays", { page: "popup", ui: STAYING }],
        ["the popup in the evening", { page: "popup", day: "day ended" }], ["the new tab in the evening", { page: "newtab", day: "day ended" }],
        ["the popup without Cortex", { page: "popup", ui: { link: "down" } }], ["the new tab", { page: "newtab" }], ["the setup page", { page: "setup", ui: { link: "down" }, day: null }],
        ["the page that stands in", { page: "away", search: VIDEO, ui: STAYING }], ["the page that stood in", { page: "away", search: VIDEO }],
    ])("%s is walked through, from top to bottom", async (_, look) => {
        const page = await gallery.show({ ...look, dark });
        const stops = await walk(page);
        const names = await page.evaluate(() => [...document.querySelectorAll("button, a[href], input")].map((one) => one.getAttribute("aria-label") ?? one.textContent));
        expect(stops.map(({ name }) => name)).toEqual(names);
        expect(stops.filter(({ seen, inside }) => !seen || !inside)).toEqual([]);
    });
});

describe("whoever presses with the keyboard stays where they are", () => {
    it.each(["popup", "newtab"] as const)("a pause is thought better of, and chosen: %s", async (name) => {
        const page = await gallery.show({ page: name });
        await goTo(page, "Pause");
        await strikes(page, "Enter");
        expect(await named(page)).toBe("15 min");
        await page.keyboard.press("Escape");
        expect(await named(page)).toBe("Pause");
        await strikes(page, "Enter");
        await goTo(page, "Never mind");
        await strikes(page, "Space");
        expect(await named(page)).toBe("Pause");
        await strikes(page, "Enter");
        await page.keyboard.press("Tab");
        expect(await named(page)).toBe("1 hour");
        await strikes(page, "Space");
        expect(await told(page)).toEqual([{ type: "pause", act: { kind: "pause", minutes: 60 } }]);
        // The button waits for the answer, and nothing can have the keyboard meanwhile.
        await reads(page);
        await writes(page, "local", { day: { ...dayNamed("paused"), rev: 2 } });
        expect(await here(page)).toMatchObject({ name: "Resume", seen: true });
        await strikes(page, "Enter");
        expect((await told(page)).at(-1)).toEqual({ type: "pause", act: { kind: "resume" } });
        await page.waitForTimeout(100);
        await writes(page, "local", { day: { ...dayNamed("two Macs"), rev: 3 } });
        expect(await named(page)).toBe("Pause");
    });

    it("something is done, and can be taken back with the next key", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "proposed" });
        await goTo(page, "Open it");
        await strikes(page, "Enter");
        await page.waitForTimeout(100);
        await writes(page, "session", { ui: { ...(await snapshot(page)), suggestion: { ...suggestionNamed("working"), rev: 2 } } });
        expect(await named(page)).toBeNull();
        await writes(page, "session", { ui: { ...(await snapshot(page)), suggestion: { ...suggestionNamed("done"), rev: 3 } } });
        expect(await here(page)).toMatchObject({ name: suggestionNamed("done").main?.label, seen: true });
        await strikes(page, "Enter");
        expect((await told(page)).map((press) => (press as { act: { act: string } }).act.act)).toEqual(["do", "undo"]);
    });

    it("where tomorrow begins is settled, and the next key goes on from there", async () => {
        const page = await gallery.show({ page: "popup", day: "day ended" }), { begin } = dayNamed("day ended");
        await goTo(page, `${begin?.title}${begin?.detail}`);
        await strikes(page, "Enter");
        expect(await told(page)).toEqual([{ type: "pick up", act: { ids: [begin?.id], tomorrow: true } }]);
        await page.waitForTimeout(100);
        await writes(page, "local", { day: { ...dayNamed("tomorrow is set"), rev: 2 } });
        // A sentence stands there now. From the top it would be "Open Cortex".
        await page.keyboard.press("Tab");
        expect(await named(page)).toBe("Resume");
    });

    it("a key that is held down does not press what comes next", async () => {
        const page = await gallery.show({ page: "popup" });
        await goTo(page, "Pause");
        await reads(page);
        await page.keyboard.down("Enter");
        expect(await named(page)).toBe("15 min");
        await page.keyboard.down("Enter");
        await page.keyboard.down("Enter");
        await page.keyboard.up("Enter");
        expect([await named(page), await told(page)]).toEqual(["15 min", []]);
    });

    it("a goal is written, or left as it is", async () => {
        const page = await gallery.show({ page: "popup" }), words = "write chapter two";
        await goTo(page, GOAL);
        await strikes(page, "Enter");
        expect(await named(page)).toBe(QUESTION);
        await page.keyboard.press("Escape");
        expect(await named(page)).toBe(GOAL);
        await strikes(page, "Enter");
        // What was there is selected, so typing replaces it. Whoever writes fast need not wait for anything.
        await page.keyboard.type(words);
        await page.keyboard.press("Enter");
        expect(await told(page)).toEqual([{ type: "goal", title: words }]);
        // It stands there already, and Return hit a second time does not open the field again.
        await page.keyboard.press("Enter");
        expect([await named(page), await page.getByRole("textbox").count()]).toEqual([words, 0]);
    });

    it("they stay on something, look which sites wait, and let go", async () => {
        const page = await gallery.show({ page: "popup" });
        await goTo(page, "Stay on this");
        await strikes(page, "Enter");
        expect(await named(page)).toBe("25 min");
        await page.keyboard.press("Escape");
        expect(await named(page)).toBe("Stay on this");
        await strikes(page, "Enter");
        await strikes(page, "Enter");
        expect(await told(page)).toEqual([{ type: "stay", minutes: 25 }]);
        await writes(page, "session", { ui: { ...(await snapshot(page)), ...STAYING } });
        expect(await named(page)).toBe("Let them through");

        await page.keyboard.press("Shift+Tab");
        await goTo(page, "Eleven sites wait until 16:20.");
        await strikes(page, "Enter");
        expect(await named(page)).toBe("Eleven sites wait until 16:20.");
        await page.keyboard.press("Tab");
        expect(await named(page)).toBe("9GAGwaits");
        await page.keyboard.press("Escape");
        expect(await named(page)).toBe("Eleven sites wait until 16:20.");
        await strikes(page, "Enter");
        // Whoever has pressed one of many stays on that one.
        await goTo(page, "Redditwaits");
        await strikes(page, "Enter");
        expect((await told(page)).at(-1)).toEqual({ type: "site", name: "Reddit", waits: false });
        await writes(page, "session", { ui: { ...(await snapshot(page)), sites: sites({ Reddit: "never" }) } });
        expect(await named(page)).toBe("Redditlet through");
        // And one more, and whoever has a second one can go on writing.
        await goTo(page, "Another site");
        await page.keyboard.type("weibo.com");
        await strikes(page, "Enter");
        expect([(await told(page)).at(-1), await named(page), await page.getByRole("textbox").inputValue()]).toEqual([{ type: "another site", address: "weibo.com" }, "Another site", ""]);
        await goTo(page, "Done");
        await strikes(page, "Enter");
        expect(await named(page)).toBe("Eleven sites wait until 16:20.");
    });
});

describe("nobody is brought anywhere", () => {
    it("a new tab leaves the keyboard to the address bar, whatever happens", async () => {
        const page = await gallery.show({ page: "newtab" });
        for (const [index, name] of ["two Macs", "paused", "two Macs"].entries()) {
            expect(await named(page)).toBeNull();
            await writes(page, "local", { day: { ...dayNamed(name), rev: index + 2 } });
        }
        expect(await named(page)).toBeNull();
    });

    it("whoever has gone on to something else is left there", async () => {
        const page = await gallery.show({ page: "popup" });
        await goTo(page, "Pause");
        await strikes(page, "Enter");
        await strikes(page, "Enter");
        // What they went on to goes as well, and that is no reason to bring them back.
        await goTo(page, "Stay on this");
        await writes(page, "local", { day: { ...dayNamed("paused"), rev: 2 } });
        expect(await named(page)).toBeNull();
    });

    it("whoever has gone back to the text beside our page goes on writing, whatever comes of what they pressed", async () => {
        const page = await gallery.show({ page: "popup" });
        // As in the editor, where such a page lies in a frame of its own.
        await page.setContent('<textarea></textarea><iframe src="/popup.html" width="360" height="600"></iframe>');
        const [ours] = page.mainFrame().childFrames(), text = page.locator("textarea");
        if (!ours) throw new Error("there is no frame");
        for (const name of ["Pause", "1 hour"]) {
            await ours.getByRole("button", { name, exact: true }).waitFor();
            await reads(page);
            await ours.getByRole("button", { name, exact: true }).click();
        }
        await text.click();
        await writes(ours, "local", { day: { ...dayNamed("paused"), rev: 2 } });
        await ours.getByRole("button", { name: "Resume", exact: true }).waitFor();
        await page.keyboard.type("and then");
        expect(await text.inputValue()).toBe("and then");
    });
});

const snapshot = (page: Page) => page.evaluate(async () => (await chrome.storage.session.get("ui")).ui as object);
