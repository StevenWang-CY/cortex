import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { opened, sealed } from "@shared/wire/envelope";
import { showing, whyClosed } from "@shared/wire/greeting";
import { inTime, Late } from "@shared/wire/in-time";
import { doubleClicks, pickUpAct, suggestionAct } from "@shared/wire/presses";

const BOOT = "11111111-1111-4111-8111-111111111111";

describe("an envelope", () => {
    it("holds what is said, when, by which process, and what it answers", () => {
        const before = Date.now();
        const message = JSON.parse(sealed("CONTEXT_RESPONSE", { a: [1] }, { boot: BOOT, sequence: 7, answers: "q-1" })) as Record<string, unknown>;
        expect(message).toEqual({
            type: "CONTEXT_RESPONSE", payload: { a: [1] }, sequence: 7, boot_id: BOOT, correlation_id: "q-1",
            schema_version: "2.0", protocol_version: "2.0",
            event_id: expect.stringMatching(/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/) as string,
            sent_at_unix_ms: expect.any(Number) as number, sent_at_mono_ns: expect.any(Number) as number,
        });
        for (const [at, since] of [[message.sent_at_unix_ms, before], [message.sent_at_mono_ns, 0]] as const) {
            expect(Number.isSafeInteger(at)).toBe(true);
            expect(at).toBeGreaterThanOrEqual(since);
        }
    });

    it("answers nobody unless it is an answer, and no two are the same", () => {
        const two = [1, 2].map((sequence) => JSON.parse(sealed("IDENTIFY", {}, { boot: BOOT, sequence })) as Record<string, unknown>);
        expect(two.map((message) => message.correlation_id)).toEqual([null, null]);
        expect(new Set(two.map((message) => message.event_id)).size).toBe(2);
    });

    it("is opened again as it was closed", () => {
        expect(opened(sealed("DAY_VIEW", { rev: 1 }, { boot: BOOT, sequence: 1, answers: "q" })))
            .toEqual({ type: "DAY_VIEW", payload: { rev: 1 }, correlation: "q", boot: BOOT });
    });

    it("may leave out what is not there", () => {
        expect(opened('{"type":"SOMETHING_NEW","payload":{}}')).toEqual({ type: "SOMETHING_NEW", payload: {}, correlation: null, boot: "" });
        expect(opened('{"type":"DAY_VIEW","payload":{},"correlation_id":"","boot_id":7}')).toMatchObject({ correlation: null, boot: "" });
    });

    it.each(["", "{", "null", "7", "[]", '"DAY_VIEW"', "{}", '{"type":"DAY_VIEW"}', '{"type":1,"payload":{}}', '{"type":"DAY_VIEW","payload":[]}', '{"type":"DAY_VIEW","payload":null}'])(
        "that nobody can read is nothing: %s", (text) => {
            expect(opened(text)).toBeNull();
        });
});

describe("the greeting", () => {
    it("shows the key and says which protocol is spoken", () => {
        expect(showing("the key")).toEqual({ auth_token: "the key", protocol_version: "2.0", supported_protocol_versions: ["2.0"] });
    });

    it.each([[1002, "outdated"], [1008, "refused"], [1011, "refused"], [1000, "down"], [1001, "down"], [1006, "down"], [1012, "down"]] as const)(
        "that ends with %i means %s", (code, why) => {
            expect(whyClosed(code)).toBe(why);
        });
});

describe("a press", () => {
    const act = { id: "s-1", act: "do" } as const;

    it("on a suggestion is the same one on the same document, however often it is made", async () => {
        const first = await suggestionAct(act, 7, "window_0001");
        expect(first).toEqual({ ...act, request_id: expect.stringMatching(/^[0-9a-f]{32}$/) as string });
        expect(await suggestionAct(act, 7, "window_0001")).toEqual(first);
        const others = [
            await suggestionAct(act, 8, "window_0001"),
            await suggestionAct(act, 7, "window_0002"),
            await suggestionAct({ ...act, act: "undo" }, 7, "window_0001"),
            await suggestionAct({ ...act, id: "s-2" }, 7, "window_0001"),
        ];
        expect(new Set([first, ...others].map((press) => press.request_id)).size).toBe(5);
    });

    it("on something to go on with is another one at another time", async () => {
        const ids = ["mac-1:a", "mac-1:b"] as [string, string];
        const first = await pickUpAct({ ids }, 1_000, "window_0001");
        expect(first).toEqual({ ids, request_id: expect.stringMatching(/^[0-9a-f]{32}$/) as string });
        expect(await pickUpAct({ ids }, 1_000, "window_0001")).toEqual(first);
        expect((await pickUpAct({ ids }, 1_001, "window_0001")).request_id).not.toBe(first.request_id);
        expect((await pickUpAct({ ids }, 1_000, "window_0002")).request_id).not.toBe(first.request_id);
        expect(await pickUpAct({ ids, tomorrow: true }, 2_000, "window_0001")).toMatchObject({ ids, tomorrow: true });
    });

    it("belongs to the one before it if it comes within a second and is on the same thing", () => {
        const again = doubleClicks();
        expect([again("a", 0), again("a", 999), again("a", 1_999), again("b", 2_000), again("a", 2_001)]).toEqual([false, true, false, false, false]);
    });
});

describe("what is waited for", () => {
    beforeEach(() => { vi.useFakeTimers(); });
    afterEach(() => {
        expect(vi.getTimerCount()).toBe(0);
        vi.useRealTimers();
    });

    it("comes back as it is if it comes in time, also if it went wrong", async () => {
        expect(await inTime(Promise.resolve(7), 1_000)).toBe(7);
        await expect(inTime(Promise.reject(new Error("no")), 1_000)).rejects.toThrow("no");
    });

    it("is given up after that, whatever comes of it later", async () => {
        let give = (_: string): void => undefined;
        const waiting = inTime(new Promise<string>((resolve) => { give = resolve; }), 1_000), told = vi.fn();
        void waiting.catch(told);
        await vi.advanceTimersByTimeAsync(999);
        expect(told).not.toHaveBeenCalled();
        await vi.advanceTimersByTimeAsync(1);
        give("after all");
        await expect(waiting).rejects.toThrow(Late);
    });
});
