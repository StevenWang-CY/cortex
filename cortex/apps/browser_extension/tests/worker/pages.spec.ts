/** Whether somebody can see one of our pages: Cortex hears of it, because then it looks more often whether others can see it too. */
import { afterEach, expect, it, vi } from "vitest";
import { IN_SIGHT } from "../../between/messages";
import { ID } from "../support/chrome";
import { Extension } from "../support/extension";

afterEach(() => { vi.useRealTimers(); });

const said = (extension: Extension) => extension.heard("PAGE_WATCH").map(({ payload }) => payload);
const OURS = `chrome-extension://${ID}/`;

it("Cortex hears when the first of them comes and when the last of them goes, and nothing in between", async () => {
    const extension = await Extension.up(), { chrome } = extension;
    expect(said(extension)).toEqual([]);
    const tab = chrome.line(IN_SIGHT, `${OURS}newtab.html`), popup = chrome.line(IN_SIGHT, `${OURS}popup.html`);
    expect(said(extension)).toEqual([{ page: "today", on: true }]);
    tab.disconnect();
    expect(said(extension)).toHaveLength(1);
    popup.disconnect();
    expect(said(extension)).toEqual([{ page: "today", on: true }, { page: "today", on: false }]);
});

it("a Cortex that comes later hears of it as soon as it is there, and each one anew", async () => {
    const extension = new Extension();
    extension.chrome.window();
    await extension.wakes();
    extension.chrome.line(IN_SIGHT, `${OURS}newtab.html`);
    await extension.meets();
    expect(said(extension)).toEqual([{ page: "today", on: true }]);
    // The worker ends, and the line with it. The page is there with another one as soon as it hears anything.
    await extension.sleeps();
    await extension.wakes();
    extension.chrome.line(IN_SIGHT, `${OURS}newtab.html`);
    await extension.meets();
    expect(said(extension).at(-1)).toEqual({ page: "today", on: true });
});

it.each([
    ["a script on a site", IN_SIGHT, "https://leetcode.com/problems/two-sum/"],
    ["a line for something else", "another", `${OURS}newtab.html`],
])("%s is no page of ours, and is let go at once", async (_, name, url) => {
    const extension = await Extension.up();
    expect(extension.chrome.line(name, url).open).toBe(false);
    expect(said(extension)).toEqual([]);
});
