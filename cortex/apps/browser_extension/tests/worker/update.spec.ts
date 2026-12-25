/** The app replaces the files of the extension while the browser runs, and what earlier versions kept goes. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { ID } from "../support/chrome";
import { Extension } from "../support/extension";

afterEach(() => { vi.useRealTimers(); });

const LETTER = "https://example.org/letter", LECTURE = "https://www.youtube.com/watch?v=1";
const OURS = `chrome-extension://${ID}/`;

/** The app has put another build into the folder. */
function replaced({ chrome }: Extension, build = "second"): void {
    Object.assign(chrome.folder, { build, files: ["background.js", "manifest.json", "popup.html", "new.js"], missing: [] });
}

describe("another build in the folder", () => {
    it("is noticed when the worker starts, and loaded once", async () => {
        const extension = await Extension.up();
        await extension.sleeps();
        replaced(extension);
        await extension.wakes();
        expect(extension.chrome.reloads).toBe(1);
        for (let life = 0; life < 3; life += 1) {
            await extension.sleeps();
            await extension.wakes();
        }
        expect(extension.chrome.reloads).toBe(1);
    });

    it("is noticed when Cortex is met again: both of them were replaced", async () => {
        const extension = await Extension.up();
        await extension.hangsUp();
        replaced(extension);
        await extension.passes(500);
        await extension.meets();
        expect(extension.chrome.reloads).toBe(1);
    });

    it("is noticed when a page of it asks for the worker", async () => {
        const extension = await Extension.up();
        replaced(extension);
        await extension.press({ type: "look", build: "first" });
        expect(extension.chrome.reloads).toBe(0);
        await extension.press({ type: "look", build: "second" });
        expect(extension.chrome.reloads).toBe(1);
    });

    it("is loaded once also if that does not help", async () => {
        const extension = await Extension.up();
        extension.stubborn = true;
        replaced(extension);
        for (let life = 0; life < 3; life += 1) {
            await extension.sleeps();
            await extension.wakes();
            await extension.press({ type: "look", build: "second" });
        }
        expect(extension.chrome.reloads).toBe(1);
        // The next build is another matter.
        replaced(extension, "third");
        await extension.press({ type: "look", build: "third" });
        expect(extension.chrome.reloads).toBe(2);
    });

    it("is not loaded out of half a folder, and is as soon as the folder is whole", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        await extension.sleeps();
        replaced(extension);
        chrome.folder.missing.push("new.js");
        await extension.wakes();
        expect([chrome.reloads, await chrome.local.get("renewed")]).toEqual([0, {}]);
        chrome.folder.missing.length = 0;
        await extension.sleeps();
        await extension.wakes();
        expect(chrome.reloads).toBe(1);
    });

    it("waits for our pages to be back where they were, which takes the browser a moment", async () => {
        const extension = await Extension.up(), { chrome } = extension, [tab] = chrome.tabs;
        if (!tab) throw new Error("there is no window");
        await extension.goes(tab, LETTER);
        await extension.press({ type: "stay", minutes: 0 });
        expect(await extension.goes(tab, LECTURE)).toMatch(/away\.html/);
        chrome.around = async (call, work) => {
            if (call !== "tabs.goBack") return work();
            setTimeout(() => { void work(); }, 700);
            return undefined;
        };
        replaced(extension);
        await extension.press({ type: "look", build: "second" });
        expect(chrome.reloads).toBe(0);
        await extension.passes(1_000);
        expect([chrome.reloads, chrome.urls()]).toEqual([1, [LETTER]]);
    });

    it("costs nobody the tab in which our page stands: it goes back to where it was", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        await extension.press({ type: "stay", minutes: 0 });
        const tab = chrome.open(LETTER);
        expect(await extension.goes(tab, LECTURE)).toContain(`${OURS}away.html`);
        const fresh = chrome.open(LECTURE);
        await extension.settles();
        replaced(extension);
        await extension.sleeps();
        await extension.wakes();
        expect(chrome.reloads).toBe(1);
        expect([chrome.urls(), chrome.tabs.includes(tab), chrome.tabs.includes(fresh)]).toEqual([["https://example.org/first", LETTER], true, false]);
        // And they still stay on it.
        await extension.meets();
        expect((await extension.shown()).stay).not.toBeNull();
        expect(await extension.goes(tab, LECTURE)).toContain(`${OURS}away.html`);
    });

    it("does not go on before it is written down that our page is gone: the next click on that site leads to it again", async () => {
        const extension = await Extension.up(), { chrome } = extension, [tab] = chrome.tabs;
        if (!tab) throw new Error("there is no window");
        await extension.goes(tab, LETTER);
        await extension.press({ type: "stay", minutes: 0 });
        expect(await extension.goes(tab, LECTURE)).toMatch(/away\.html/);
        // The disk takes its time.
        chrome.around = async (call, work, args) => {
            if (call === "storage.local.set" && JSON.stringify(args).includes("staying")) await new Promise((resolve) => { setTimeout(resolve, 700); });
            return work();
        };
        replaced(extension);
        await extension.press({ type: "look", build: "second" });
        await extension.passes(5_000);
        expect([chrome.reloads, chrome.urls()]).toEqual([1, [LETTER]]);
        chrome.works();
        await extension.meets();
        expect(await extension.goes(tab, LECTURE)).toMatch(/away\.html/);
    });

    it("does not make Cortex forget what it did here", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: "https://docs.parser.test/split" });
        await extension.confirms(command);
        replaced(extension);
        await extension.sleeps();
        await extension.wakes();
        await extension.meets();
        // The mark of this run of the browser is gone, but the tab is there.
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
    });

    it("explains nothing: only somebody who installs it is shown the page for that", async () => {
        const extension = await Extension.up();
        replaced(extension);
        await extension.sleeps();
        await extension.wakes();
        expect(extension.chrome.urls()).toEqual(["https://example.org/first"]);
        extension.chrome.installed.happens({ reason: "install" });
        await extension.settles();
        expect(extension.chrome.urls()).toEqual(["https://example.org/first", `${OURS}setup.html`]);
    });
});

describe("what earlier versions kept", () => {
    const OLD = {
        cortex_daily_stats: {}, cortex_activities: [], cortex_leetcode_session: {}, cortex_sessions: [], cortex_auto_focus_state: {}, cortex_page_context_origins: [],
        cortex_pulse_motion_paused: true, cortex_onboarded: true, cortex_debug: true, cortex_newtab_disabled: false,
        "cortex.lastRecap": {}, "cortex.lastRecapTimestamp": 1, "cortex.dismissedRecapSessionId": "a", "cortex.lastTrends": {}, "cortex.lastTrendsTimestamp": 1,
    };

    async function after(kept: object): Promise<Extension> {
        const extension = new Extension(), { chrome } = extension;
        await chrome.local.set({ ...kept, journal: { entries: [] } });
        for (const name of ["cortex-keepalive", "cortex-activity-cleanup", "cortex-trends-refresh", "cortex-break-timer"]) await chrome.api.alarms.create(name, { periodInMinutes: 1 });
        await extension.wakes();
        return extension;
    }

    it("is cleared away, and nothing else, although the browser never says that there was an update", async () => {
        const { chrome } = await after(OLD);
        expect(Object.keys(await chrome.local.get()).sort()).toEqual(["cortex_client_instance_id_v1", "journal", "tidied"]);
        expect([...chrome.alarms.keys()]).toEqual(["reach"]);
    });

    it("still counts where the person had chosen something", async () => {
        const extension = await after({ cortex_newtab_disabled: true });
        expect(await extension.chrome.local.get("new_tab")).toEqual({ new_tab: false });
        await extension.sleeps();
        await extension.wakes();
        expect(await extension.chrome.local.get("new_tab")).toEqual({ new_tab: false });
    });

    it("is cleared away once, and later if the disk was full", async () => {
        const extension = new Extension(), { chrome } = extension;
        await chrome.local.set(OLD);
        chrome.diskIsFull();
        await extension.wakes();
        chrome.works();
        await extension.sleeps();
        await extension.wakes();
        expect(Object.keys(await chrome.local.get()).filter((name) => name in OLD)).toEqual([]);
        const removed = () => chrome.calls.filter((call) => call === "storage.local.remove").length;
        const before = removed();
        await extension.sleeps();
        await extension.wakes();
        expect(removed()).toBe(before);
    });
});
