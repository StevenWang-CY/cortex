/** Who may say what to the worker, and what becomes of a press. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Agreed } from "../../between/messages";
import { Presses } from "../../worker/presses";
import { type Frames, hear } from "../../worker/routes/frames";
import { route, type Tables } from "../../worker/routes/messages";
import { Chrome, ID } from "../support/chrome";

beforeEach(() => { Chrome.install(); });

const page = { id: ID, url: `chrome-extension://${ID}/popup.html` };
const site = { id: ID, url: "https://leetcode.com/problems/two-sum/", tab: { id: 1 } } as unknown as chrome.runtime.MessageSender;

describe("who may say what", () => {
    const start = vi.fn(), reading = vi.fn();
    const tables = { presses: { start, stop: () => false, look: () => { throw new Error("no"); } }, reports: { reading } } as unknown as Tables;
    beforeEach(() => { start.mockReset(); reading.mockReset(); });

    it("one of our own pages may press", async () => {
        await expect(route(tables, { type: "start" }, page)).resolves.toBe(true);
        expect(start).toHaveBeenCalledWith({ type: "start" }, page);
    });

    it("a web page may not, whatever it says", async () => {
        await expect(route(tables, { type: "start" }, site)).resolves.toBe(false);
        await expect(route(tables, { type: "start" }, { ...site, url: `https://example.org/?chrome-extension://${ID}/` })).resolves.toBe(false);
        await expect(route(tables, { type: "start" }, { id: ID })).resolves.toBe(false);
        expect(start).not.toHaveBeenCalled();
    });

    it("another extension may not say anything", async () => {
        await expect(route(tables, { type: "start" }, { ...page, id: "a".repeat(32) })).resolves.toBe(false);
        await expect(route(tables, { type: "reading" }, { ...site, id: undefined })).resolves.toBe(false);
    });

    it("a script on a site may report", async () => {
        await expect(route(tables, { type: "reading" }, site)).resolves.toBe(true);
        expect(reading).toHaveBeenCalledTimes(1);
    });

    it.each([null, undefined, "start", 7, {}, { type: 7 }, { type: "toString" }, { type: "__proto__" }, { type: "constructor" }])("%j is nothing", async (message) => {
        await expect(route(tables, message, page)).resolves.toBe(false);
        await expect(route(tables, message, site)).resolves.toBe(false);
    });

    it("the answer says if nothing came of it", async () => {
        await expect(route(tables, { type: "stop" }, page)).resolves.toBe(false);
    });
});

it("what Cortex says goes to whoever takes it, and what is not for a browser goes nowhere", () => {
    const today = vi.fn();
    const frames = { DAY_VIEW: today } as unknown as Frames;
    const frame = { payload: {}, correlation: null, boot: "" };
    for (const type of ["DAY_VIEW", "MACS_VIEW", "toString"]) hear(frames, { ...frame, type });
    expect(today).toHaveBeenCalledTimes(1);
});

describe("a press", () => {
    const said: [string, Record<string, unknown>][] = [];
    let now: number, there: boolean, presses: Presses;
    beforeEach(() => {
        said.length = 0;
        now = 0; there = true;
        presses = new Presses({
            say: (type, payload) => { said.push([type, payload as Record<string, unknown>]); return Promise.resolve(there); },
            instance: () => Promise.resolve("browser_one"), now: () => now,
        });
    });
    const act: Agreed = { id: "int_1", rev: 4, act: "do", manifest_sha256: "0".repeat(64), step_ids: ["a", "b"] };

    it("agrees to what was on the screen, and to nothing else", async () => {
        await presses.suggestion(act);
        expect(said).toEqual([["SUGGESTION_ACT", { id: "int_1", act: "do", manifest_sha256: "0".repeat(64), step_ids: ["a", "b"], request_id: expect.stringMatching(/^[0-9a-f]{32}$/) }]]);
    });

    it("on the same button of the same document is the same press", async () => {
        await presses.suggestion(act);
        await presses.suggestion(act);
        await presses.suggestion({ ...act, rev: 5 });
        await presses.suggestion({ ...act, act: "not_now" });
        const [first, again, later, other] = said.map(([, { request_id }]) => request_id);
        expect(again).toBe(first);
        expect(new Set([first, later, other]).size).toBe(3);
    });

    it("on a row twice in a moment is a double click", async () => {
        await presses.pickUp({ ids: ["file"] });
        await expect(presses.pickUp({ ids: ["file"] })).resolves.toBe(true);
        await presses.pickUp({ ids: ["file", "talk"] });
        now = 1_000;
        await presses.pickUp({ ids: ["file"] });
        expect(said.map(([, { ids }]) => ids)).toEqual([["file"], ["file", "talk"], ["file"]]);
        expect(new Set(said.map(([, { request_id }]) => request_id)).size).toBe(3);
    });

    it("on what tomorrow could begin with is another one than on the same thing today", async () => {
        await presses.pickUp({ ids: ["file"] });
        await presses.pickUp({ ids: ["file"], tomorrow: true });
        await expect(presses.pickUp({ ids: ["file"], tomorrow: true })).resolves.toBe(true);
        expect(said.map(([type, { request_id: _, ...act }]) => [type, act])).toEqual([["PICK_UP_ACT", { ids: ["file"] }], ["PICK_UP_ACT", { ids: ["file"], tomorrow: true }]]);
    });

    it("sets a goal of a decent length, or none", async () => {
        await presses.goal("  write chapter two ");
        await presses.goal("a".repeat(500));
        await presses.goal("   ");
        expect(said.map(([, { title }]) => (title as string).length)).toEqual([17, 200, 0]);
    });

    it("says when nobody heard it", async () => {
        there = false;
        await expect(presses.pause({ kind: "pause" })).resolves.toBe(false);
    });
});
