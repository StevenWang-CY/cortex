import { afterEach, describe, expect, it, vi } from "vitest";
import { dayNamed } from "../support/documents";
import { Ours } from "../support/page";

let page: Ours;
afterEach(() => { page.close(); });
const open = async () => { page = new Ours(); await page.run("setup"); };
const looks = () => page.chrome.told.length;

describe("the setup page", () => {
    it.each([
        ["unknown", "Looking for Cortex.", []], ["starting", "Looking for Cortex.", []], ["down", "Now open Cortex.", ["Open Cortex"]], ["unlinked", "Now open Cortex.", []],
        ["refused", "Now open Cortex.", ["Open Cortex"]], ["outdated", "Now get the latest Cortex.", []],
    ] as const)("%s", async (link, title, buttons) => {
        await open();
        await page.stands({ link });
        expect([page.title, page.buttons]).toEqual([title, buttons]);
        expect(document.querySelectorAll("a")).toHaveLength(link === "starting" || link === "unknown" ? 0 : 1);
        // The mark closes when Cortex is there.
        expect(page.parted).toBe(link !== "unknown");
        await page.day("two Macs");
        await page.stands({ link: "up" });
        expect(page.parted).toBe(false);
    });

    it.each(["down", "refused"] as const)("opens the app, which is where one goes on: %s", async (link) => {
        await open();
        await page.stands({ link });
        await page.press("Open Cortex");
        expect(page.told).toEqual([{ type: "open" }]);
    });

    it("looks for Cortex every three seconds until it is there, and then rests", async () => {
        await open();
        await page.stands({ link: "down" });
        expect(looks()).toBe(1);
        await page.passes(9_000);
        expect(looks()).toBe(4);
        await page.day("two Macs");
        await page.stands({ link: "up" });
        expect(page.title).toBe("This is your day.");
        await page.passes(60_000);
        expect([looks(), vi.getTimerCount()]).toEqual([4, 0]);
    });

    it("does not look while nobody looks at it", async () => {
        await open();
        await page.look(false);
        const before = looks();
        await page.passes(60_000);
        expect(looks()).toBe(before);
    });

    it("says what is seen, changed and sent before anything is, and where Cortex passes it on", async () => {
        await open();
        expect([...document.querySelectorAll("dt")].map(({ textContent }) => textContent)).toEqual(["Sees", "Changes", "Sends", "New tab"]);
        expect([...document.querySelectorAll("dd")][2]?.textContent).toBe(
            "To Cortex on this Mac, and nowhere else. Cortex passes on titles and sites if you switch on Claude, and open pages if you link your Macs and choose to.");
    });

    it("shows the day without its words while somebody else looks on", async () => {
        await open();
        await page.day("two Macs");
        await page.stands({ hide_words: true });
        for (const { label } of dayNamed("two Macs").table.lanes ?? []) expect(page.text).not.toContain(label);
    });
});
