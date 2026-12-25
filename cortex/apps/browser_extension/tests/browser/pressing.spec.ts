/**
 * Presses that are on their way while the page becomes another one, with a real mouse and real
 * keys. A press counts once, and only for something that can have been seen there.
 */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import type { Press } from "../../between/messages";
import type { Snapshot } from "../../between/snapshot";
import { dayNamed, FILE, GOAL, suggestionNamed } from "../support/documents";
import { Gallery, type Look, press, reads, STAYING, told, VIDEO, writes } from "../support/gallery";

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open(); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

/** What was pressed, in a few words. */
const said = async (page: Page): Promise<string[]> => (await told(page) as Press[]).map((one) => (
    one.type === "suggestion" ? `${one.act.act} ${one.act.id}` : one.type === "pick up" ? `opens ${one.act.ids.join(", ")}` : one.type
));
const says = async (page: Page, change: Partial<Snapshot>): Promise<void> => {
    const { ui } = await page.evaluate(() => chrome.storage.session.get("ui")) as { ui: Snapshot };
    await writes(page, "session", { ui: { ...ui, ...change } });
};
const button = (page: Page, name: string | RegExp) => page.getByRole("button", { name, exact: true });

/** Take the pointer to a button or a link, and leave it there. */
async function pointAt(page: Page, name: string | RegExp): Promise<void> {
    const box = await button(page, name).or(page.getByRole("link", { name, exact: true })).first().boundingBox();
    if (!box) throw new Error(`there is no ${name}`);
    await page.mouse.move(box.x + Math.min(40, box.width / 2), box.y + box.height / 2);
}
async function click(page: Page, after = 0): Promise<void> {
    await page.waitForTimeout(after);
    await page.mouse.down();
    await page.mouse.up();
}

const [UNDONE, PROPOSED, DONE] = ["undone", "proposed", "done"].map((name) => suggestionNamed(name)) as [Snapshot["suggestion"] & object, Snapshot["suggestion"] & object, Snapshot["suggestion"] & object];
const LINK = new RegExp(dayNamed("two Macs").pick_up?.[1]?.title.slice(0, 12) ?? "?"), ROW = new RegExp(FILE);

describe("in the popup, a press that is on its way goes nowhere if something else comes", () => {
    it.each<[string, Look, string | RegExp, Partial<Snapshot>, string[]]>([
        ["a suggestion in the place of a row", { page: "popup" }, ROW, { suggestion: suggestionNamed("two steps") }, []],
        ["a suggestion in the place of a link", { page: "popup" }, LINK, { suggestion: PROPOSED }, []],
        ["another suggestion in the place of the last one", { page: "popup", suggestion: "undone" }, "Got it", { suggestion: { ...PROPOSED, id: "int_another" } }, []],
        ["the end of a stay in the place of its beginning", { page: "popup", ui: STAYING }, "Let them through", { stay: null, waiting: "Eleven sites will wait." }, []],
    ])("%s", async (_, look, name, change, counts) => {
        const page = await gallery.show(look), { length } = page.context().pages();
        await reads(page);
        await pointAt(page, name);
        await says(page, change);
        await click(page, 200);
        await page.waitForTimeout(100);
        expect([await said(page), page.context().pages().length, new URL(page.url()).pathname]).toEqual([counts, length, "/popup.html"]);
    });

    it("the day in the place of a suggestion that somebody has turned down", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "undone" });
        await reads(page);
        await pointAt(page, "Got it");
        await click(page);
        await click(page, 200);
        await page.waitForTimeout(100);
        expect([await said(page), new URL(page.url()).pathname]).toEqual([[`close ${UNDONE.id}`], "/popup.html"]);
    });

    it("a link that moves up because the row above it is gone", async () => {
        const page = await gallery.show({ page: "newtab" }), day = dayNamed("two Macs"), [, ...rest] = day.pick_up ?? [];
        await reads(page);
        await pointAt(page, ROW);
        await writes(page, "local", { day: { ...day, rev: 2, pick_up: rest } });
        const under = await page.evaluate(() => [...document.querySelectorAll(":hover")].at(-1)?.closest("a")?.textContent ?? null);
        await click(page, 200);
        await page.waitForTimeout(100);
        expect([under, new URL(page.url()).pathname]).toEqual([expect.stringMatching(LINK), "/newtab.html"]);
    });
});

describe("a press counts", () => {
    it("on something that has been under the pointer all along, although it has moved a little", async () => {
        const day = dayNamed("two Macs"), page = await gallery.show({ page: "popup", change: { detail: "Just begun." } });
        const top = async (): Promise<number> => (await button(page, ROW).boundingBox())?.y ?? 0;
        await reads(page);
        const before = await top();
        await page.mouse.move(60, before + 30);
        // The next minute has one line more to say, and pushes the rows down by it.
        await writes(page, "local", { day: { ...day, detail: `${day.detail} One hour five of it was in one piece.`, rev: 2 } });
        const moved = await top() - before;
        await click(page, 50);
        expect([moved > 10 && moved < 30, await said(page)]).toEqual([true, [`opens ${day.pick_up?.[0]?.id}`]]);
    });

    it.each<[string, Look, readonly string[], string, unknown[]]>([
        ["how long to pause", { page: "popup" }, ["Pause"], "15 min", ["pause"]], ["how long to pause, on a new tab", { page: "newtab" }, ["Pause"], "15 min", ["pause"]],
        ["how long to stay", { page: "popup" }, ["Stay on this"], "25 min", ["stay"]],
    ])("a double click opens a question and does not answer it, and one that comes later does: %s", async (_, look, presses, answer, counts) => {
        const page = await gallery.show(look);
        await reads(page);
        await button(page, presses[0] ?? "").dblclick();
        expect([await button(page, answer).isVisible(), await said(page)]).toEqual([true, []]);
        await press(page, answer);
        expect(await said(page)).toEqual(counts);
    });

    it("once for a double click on something that leaves the page as it is", async () => {
        const page = await gallery.show({ page: "popup" });
        await reads(page);
        await button(page, "Open Cortex").dblclick();
        expect(await said(page)).toEqual(["open"]);
    });

    it("a double click on the goal marks all of it", async () => {
        const page = await gallery.show({ page: "popup" });
        await reads(page);
        await button(page, GOAL).dblclick();
        await page.keyboard.type("write chapter two");
        expect(await page.getByRole("textbox").inputValue()).toBe("write chapter two");
    });

    it("not on the way through a page that has only just come in the place of a site", async () => {
        const page = await gallery.show({ page: "away", search: VIDEO, ui: STAYING });
        await pointAt(page, "Open it anyway");
        await page.reload();
        await click(page);
        await page.waitForTimeout(100);
        expect([await said(page), new URL(page.url()).pathname]).toEqual([[], "/away.html"]);
        const left = page.waitForEvent("framenavigated");
        await click(page, 450);
        await left;
    });
});

describe("a last word", () => {
    it("does not go from under the pointer, and goes as soon as that is elsewhere", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "undone" });
        await reads(page);
        await pointAt(page, "Got it");
        await says(page, { suggestion: null });
        await page.waitForTimeout(700);
        expect(await button(page, "Got it").isVisible()).toBe(true);
        await page.mouse.move(1, 1);
        await expect.poll(() => button(page, "Got it").count()).toBe(0);
        expect(await said(page)).toEqual([]);
    });

    it("does not go from under the keyboard", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "undone" });
        const here = () => page.evaluate(() => document.activeElement?.textContent);
        for (let stop = 0; stop < 5 && await here() !== "Got it"; stop += 1) await page.keyboard.press("Tab");
        await says(page, { suggestion: null });
        await page.waitForTimeout(700);
        expect(await here()).toBe("Got it");
        await page.keyboard.press("Shift+Tab");
        await expect.poll(() => button(page, "Got it").count()).toBe(0);
    });

    it("goes from somebody who has pressed something there with the mouse, and gone on", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "proposed" });
        await press(page, PROPOSED.main?.label ?? "");
        await says(page, { suggestion: { ...DONE, rev: 2 } });
        await button(page, "Got it").waitFor();
        await page.mouse.move(1, 1);
        await says(page, { suggestion: null });
        await expect.poll(() => button(page, "Got it").count()).toBe(0);
    });

    it("stays for a minute at most, whoever is on it", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "undone" });
        await reads(page);
        await pointAt(page, "Got it");
        await says(page, { suggestion: null });
        await page.waitForTimeout(600);
        const now = await page.evaluate(() => Date.now());
        await page.clock.setFixedTime(now + 59_000);
        await page.waitForTimeout(600);
        expect(await button(page, "Got it").isVisible()).toBe(true);
        await page.clock.setFixedTime(now + 61_000);
        await expect.poll(() => button(page, "Got it").count()).toBe(0);
    });

    it("says that it is too late where the Undo was, and moves nothing", async () => {
        const page = await gallery.show({ page: "popup", suggestion: "done" });
        await reads(page);
        await pointAt(page, DONE.main?.label ?? "");
        const before = await button(page, "Got it").boundingBox();
        await says(page, { suggestion: null });
        await expect.poll(() => page.locator(".late .note").textContent()).toBe("Too late to undo.");
        await click(page);
        expect([await said(page), await button(page, "Got it").boundingBox()]).toEqual([[], before]);
    });
});
