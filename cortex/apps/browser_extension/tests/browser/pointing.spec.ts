/** What the pointer shows of a line that it rests on: the whole of what is cut, and where a link leads. Nothing is said twice. */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { dayNamed, GOAL } from "../support/documents";
import { Gallery, LONGEST, LONGEST_CHINESE } from "../support/gallery";

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open(); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

const [FILE, PAPER] = dayNamed("two Macs").pick_up ?? [];

/** What it shows once the pointer has come to this. */
async function shows(page: Page, selector: string): Promise<string | null> {
    await page.locator(selector).first().hover();
    return page.locator(selector).first().evaluate((one) => one.closest("[title]")?.getAttribute("title") ?? null);
}

describe.each(["popup", "newtab"] as const)("in the %s", (where) => {
    it("a goal is shown in full only where it is cut", async () => {
        for (const [title, cut] of [[GOAL, false], [LONGEST, true], [LONGEST_CHINESE, true]] as const) {
            const page = await gallery.show({ page: where, change: { title } });
            expect([title, await shows(page, ".goal")]).toEqual([title, cut ? title : null]);
        }
    });

    it("a link shows its address, and first what is cut of it", async () => {
        const page = await gallery.show({ page: where }), long = "A title that is so long that nobody has ever seen the end of it in any window, however wide it was made";
        expect(await shows(page, ".rows button.line")).toBeNull();
        expect((await shows(page, ".rows a.line"))?.split("\n").at(-1)).toBe(PAPER?.href);
        const other = await gallery.show({ page: where, change: { pick_up: [{ id: "talk", title: "A talk", detail: "", href: "https://example.org/talk" }, { ...FILE, id: "file", title: long, detail: "" }] } });
        expect([await shows(other, "a.line"), await shows(other, "button.line")]).toEqual(["https://example.org/talk", long]);
    });

    it("what was cut in a narrow window is shown no more once there is room", async () => {
        const page = await gallery.show({ page: where, change: { title: LONGEST } });
        expect(await shows(page, ".goal")).toBe(LONGEST);
        await page.evaluate(() => chrome.storage.local.get("day").then(({ day }) => chrome.storage.local.set({ day: { ...(day as object), title: "write", rev: 1e6 } })));
        await page.mouse.move(1, 1);
        expect(await shows(page, ".goal")).toBeNull();
    });
});
