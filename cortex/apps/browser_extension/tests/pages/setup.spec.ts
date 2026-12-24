import { afterEach, describe, expect, it, vi } from "vitest";
import { dayNamed } from "../support/documents";
import { Ours } from "../support/page";

let page: Ours;
afterEach(() => { page.close(); });
const open = async () => { page = new Ours(); await page.run("setup"); };
const looks = () => page.chrome.told.length;
const textOf = (selector: string) => [...document.querySelectorAll(selector)].map(({ textContent }) => textContent);

describe("the setup page", () => {
    const CONNECT = "In the app, under Settings, Browser and editor, connect this browser. Then this page goes on by itself.";
    it.each([
        ["unknown", "Looking for Cortex.", /^The app does the work\. /, [], []], ["starting", "Looking for Cortex.", /^The app does the work\. /, [], []],
        ["down", "Now open Cortex.", /^The app isn’t running on this Mac\. Open it, and this page goes on by itself\. No app yet\? Get it\.$/, ["Open it"], ["Get it."]],
        ["unlinked", "Now open Cortex.", new RegExp(`^${CONNECT} No app yet\\? Get it\\.$`), [], ["Get it."]],
        ["refused", "Now open Cortex.", new RegExp(`^${CONNECT} Open the app\\.$`), ["Open the app."], []],
        ["outdated", "Now get the latest Cortex.", /Get the latest, and once they fit together this page goes on by itself\.$/, [], ["Get the latest"]],
    ] as const)("%s", async (link, title, says, buttons, links) => {
        await open();
        await page.stands({ link });
        expect([page.title, textOf("section p"), page.buttons, textOf("a")]).toEqual([title, [expect.stringMatching(says)], buttons, links]);
        // What there is to do stands in the sentence that asks for it. Nothing is drawn before there is a day.
        expect(document.querySelectorAll(".press, svg.day")).toHaveLength(0);
        // The mark closes when Cortex is there.
        expect(page.parted).toBe(link !== "unknown");
        await page.day("two Macs");
        await page.stands({ link: "up" });
        expect(page.parted).toBe(false);
    });

    it.each([["down", "Open it"], ["refused", "Open the app."]] as const)("opens the app, which is where one goes on: %s", async (link, button) => {
        await open();
        await page.stands({ link });
        await page.press(button);
        expect(page.told).toEqual([{ type: "open" }]);
    });

    it("shows an example, and says so, until there is something in the day", async () => {
        await open();
        await page.day("nothing yet");
        await page.stands();
        const example = () => textOf(".example").length, spoken = () => document.querySelector("svg.day")?.getAttribute("aria-label") ?? "";
        expect([page.title, example(), document.querySelectorAll("svg.day .stay")[0]?.getAttribute("d") !== ""]).toEqual(["Your day will be a line.", 1, true]);
        expect(spoken()).toMatch(/^An example: /);
        // It is over, so nobody is measuring anything in it.
        expect(document.querySelectorAll("svg.day .now")).toHaveLength(0);
        await page.day("two Macs", { rev: 1e6 });
        expect([page.title, example(), spoken()]).toEqual(["This is your day.", 0, dayNamed("two Macs").table.spoken]);
    });

    it("ends where the day is shown: in a new tab", async () => {
        await open();
        await page.day("nothing yet");
        await page.stands();
        expect(textOf(".press.main")).toEqual(["Open a new tab"]);
        page.chrome.window();
        const { length } = page.chrome.urls();
        await page.press("Open a new tab");
        expect([page.chrome.urls().length, page.told]).toEqual([length + 1, []]);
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

    it("says what is seen, changed and sent before anything is, and who decides what goes on from there", async () => {
        await open();
        expect([...document.querySelectorAll("dt")].map(({ textContent }) => textContent)).toEqual(["Sees", "Changes", "Sends", "New tab"]);
        expect([...document.querySelectorAll("dd")][2]?.textContent).toBe(
            "To Cortex on this Mac, and nowhere else. What Cortex passes on, you decide there.");
    });

    it("shows the day without its words while somebody else looks on", async () => {
        await open();
        await page.day("two Macs");
        await page.stands();
        const lines = () => document.querySelector(".day .lane")?.getAttribute("d");
        const known = lines();
        await page.stands({ hide_words: true });
        for (const { label } of dayNamed("two Macs").table.lanes ?? []) expect(page.text).not.toContain(label);
        expect(known).toBeDefined();
        expect(lines()).toBe(known);
    });
});
