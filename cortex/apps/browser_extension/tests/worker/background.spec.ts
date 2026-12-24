/** The worker as a whole: that everything is joined to everything it needs. What each part does is told in the other files. */
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Press } from "../../between/messages";
import { dayNamed, suggestionNamed } from "../support/documents";
import { Extension } from "../support/extension";

afterEach(() => { vi.useRealTimers(); });

it("listens to everything before it has read anything, or Chrome would not wake it for that", async () => {
    const extension = new Extension(), { chrome } = extension;
    chrome.around = () => new Promise(() => undefined);
    await extension.wakes();
    const events = {
        message: chrome.message, alarm: chrome.alarm, installed: chrome.installed, startup: chrome.startup, command: chrome.command, committed: chrome.committed, led: chrome.led, created: chrome.created,
        activated: chrome.activated, updated: chrome.updated, focus: chrome.focus,
    };
    expect(Object.entries(events).filter(([, { heard }]) => heard !== 1)).toEqual([]);
});

it("keeps what it knows from the scripts on other people's pages", async () => {
    const extension = new Extension();
    await extension.wakes();
    expect(extension.chrome.local.access).toBe("TRUSTED_CONTEXTS");
});

it("starts with the browser, although nobody needs it yet", async () => {
    const extension = await Extension.up();
    await extension.sleeps();
    const lines = extension.chrome.calls.length;
    extension.chrome.startup.happens();
    await extension.settles();
    expect(extension.chrome.calls.length).toBeGreaterThan(lines);
    expect(extension.line.readyState).toBe(0);
});

describe("what somebody presses", () => {
    it.each<[Press, string, object]>([
        [{ type: "pause", act: { kind: "pause", minutes: 15 } }, "PAUSE_ACT", { kind: "pause", minutes: 15 }],
        [{ type: "goal", title: " write " }, "GOAL_SET", { title: "write" }],
        [{ type: "pick up", act: { ids: ["file"] } }, "PICK_UP_ACT", { ids: ["file"] }],
        [{ type: "pick up", act: { ids: ["file"], tomorrow: true } }, "PICK_UP_ACT", { ids: ["file"], tomorrow: true }],
        [{ type: "suggestion", act: { id: "int_1", rev: 1, act: "do", manifest_sha256: "0", step_ids: ["a"] } }, "SUGGESTION_ACT", { id: "int_1", act: "do", manifest_sha256: "0", step_ids: ["a"] }],
    ])("goes to Cortex: %j", async (message, type, payload) => {
        const extension = await Extension.up();
        expect(await extension.press(message)).toBe(true);
        expect(extension.line.sent.at(-1)).toMatchObject({ type, payload });
    });

    it("wakes the worker, and waits for the line for three seconds", async () => {
        const extension = await Extension.up();
        await extension.sleeps();
        await extension.press({ type: "goal", title: "write" });
        await extension.passes(2_900);
        await extension.meets();
        expect(extension.heard("GOAL_SET")).toHaveLength(1);
        await extension.sleeps();
        await extension.press({ type: "goal", title: "read" });
        await extension.passes(3_100);
        await extension.meets();
        expect(extension.heard("GOAL_SET")).toHaveLength(1);
    });

    it("counts once if it is a double click, and again a second later", async () => {
        const extension = await Extension.up();
        const picks = async () => { await extension.press({ type: "pick up", act: { ids: ["file"] } }); return extension.heard("PICK_UP_ACT").length; };
        expect([await picks(), await picks()]).toEqual([1, 1]);
        await extension.passes(1_100);
        expect(await picks()).toBe(2);
        await extension.press({ type: "pick up", act: { ids: ["paper"] } });
        const names = extension.heard("PICK_UP_ACT").map(({ payload }) => payload.request_id);
        expect(new Set(names).size).toBe(3);
    });

    it("has a name by which Cortex knows it again, and tells it from the same press in another browser", async () => {
        const act = { id: "int_1", act: "do" as const, manifest_sha256: "0", step_ids: ["a"] };
        const nameIn = async (browser: string, rev = 1) => {
            const extension = new Extension();
            await extension.chrome.local.set({ cortex_client_instance_id_v1: browser });
            await extension.wakes();
            await extension.meets();
            await extension.press({ type: "suggestion", act: { ...act, rev } });
            return extension.heard("SUGGESTION_ACT")[0]?.payload.request_id;
        };
        const name = await nameIn("browser_at_home");
        expect(await nameIn("browser_at_home")).toBe(name);
        expect(await nameIn("browser_at_work")).not.toBe(name);
        expect(await nameIn("browser_at_home", 2)).not.toBe(name);
    });

    it("from the keyboard pauses, and then resumes", async () => {
        const extension = await Extension.up();
        const strikes = async () => {
            extension.chrome.command.happens("pause-cortex");
            await extension.settles();
            return extension.heard("PAUSE_ACT").at(-1)?.payload;
        };
        expect(await strikes()).toEqual({ kind: "pause" });
        await extension.says("DAY_VIEW", { ...dayNamed("paused"), rev: 1e6 });
        expect(await strikes()).toEqual({ kind: "resume" });
    });

    it("counts from none but our own pages", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const tab = chrome.open("https://www.youtube.com/watch?v=1");
        const before = extension.line.sent.length;
        for (const press of [{ type: "pause", act: { kind: "pause" } }, { type: "stop" }, { type: "stay", minutes: 25 }, { type: "suggestion", act: { act: "do" } }]) {
            expect(await extension.reports(press as never, tab)).toBe(false);
        }
        expect(extension.line.sent).toHaveLength(before);
        expect((await extension.shown()).stay).toBeNull();
    });
});

it("nothing Cortex says can do harm by what it is", async () => {
    const extension = await Extension.up();
    for (const type of ["SETTINGS_SYNC", "DAY_VIEW", "SUGGESTION_VIEW", "INTERVENTION_APPLY", "INTERVENTION_RESTORE", "INTERVENTION_TRANSACTION_STATE", "INTERVENTION_RECEIPT_REJECTED", "SOMETHING_NEW"]) {
        await extension.says(type, { nonsense: true });
    }
    await extension.says("DAY_VIEW", { ...dayNamed("no goal"), rev: 1e6 });
    await extension.says("SUGGESTION_VIEW", { ...suggestionNamed("proposed"), rev: 1e6 });
    expect(await extension.day()).toMatchObject({ title: "Working since 13:58." });
    expect((await extension.does({ target: "https://docs.parser.test/" }))[0]).toMatchObject({ status: "succeeded" });
});

it("says no if what somebody asked for went wrong, and does not leave them waiting", async () => {
    const extension = await Extension.up(), [tab] = extension.chrome.tabs;
    extension.chrome.refuses(/^tabs\./, "the browser is busy");
    expect(await extension.press({ type: "back" }, "away.html", tab)).toBe(false);
});

it("says in the log what went wrong, in words, and never what it was about", async () => {
    const extension = await Extension.up(), [tab] = extension.chrome.tabs;
    extension.chrome.refuses(/^tabs\./, "the browser is busy");
    await extension.press({ type: "back" }, "away.html", tab);
    await extension.does({ target: "https://docs.parser.test/secret-plan" });
    expect(extension.log.join("\n")).not.toContain("secret-plan");
    for (const line of extension.log) expect(line).toMatch(/^\[cortex\] /);
});

it("does nothing at all while nothing happens", async () => {
    const extension = await Extension.up();
    await extension.passes(1_000);
    const { calls } = extension.chrome, before = calls.length;
    await extension.passes(600_000);
    const later = calls.slice(before);
    // Three calls a minute keep the worker there. Twice a minute it looks for a line it already has.
    expect(new Set(later)).toEqual(new Set(["runtime.getPlatformInfo"]));
    expect(later.length).toBeLessThanOrEqual(31);
    expect(extension.line.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY", "ACTIVITY_SYNC", "IN_FRONT"]);
});
