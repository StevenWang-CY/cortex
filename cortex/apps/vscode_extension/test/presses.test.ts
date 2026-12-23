import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Press } from "../src/panel/between";
import { Presses } from "../src/presses";
import { soon } from "./soon";

type Told = Parameters<Presses["tell"]>[0];

const ACT: Extract<Press, { type: "suggestion" }>["act"] = { id: "int_1", act: "do", manifest_sha256: "a".repeat(64), step_ids: ["docs", "file"] };
const on = (act: object = {}, rev = 3): Told => ({ type: "suggestion", rev, act: { ...ACT, ...act } });
const pick = (...ids: [string]): Told => ({ type: "pick up", act: { ids } });

type Said = [type: string, payload: Record<string, unknown>];
let said: Said[];
const pressesOf = (window: string) => new Presses(window, (type, payload) => said.push([type, payload as Said[1]]) > 0);
const names = (): unknown[] => said.map(([, { request_id: name }]) => name);
const passes = (milliseconds: number): void => { vi.setSystemTime(Date.now() + milliseconds); };
/** So many presses are on their way, and no more. A pause after them has overtaken none. */
async function all(presses: Presses, count: number): Promise<Said[]> {
    presses.tell({ type: "pause", act: { kind: "resume" } });
    await soon(() => expect(said.at(-1)?.[0]).toBe("PAUSE_ACT"));
    said.pop();
    expect(said).toHaveLength(count);
    return said;
}

beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: 1_900_000_000_000 });
    said = [];
});
afterEach(() => { vi.useRealTimers(); });

describe("a press on a suggestion", () => {
    it("carries exactly what was on the screen", async () => {
        const presses = pressesOf("window");
        presses.tell(on());
        expect(await all(presses, 1)).toEqual([["SUGGESTION_ACT", { ...ACT, request_id: expect.stringMatching(/^[0-9a-f]{32}$/) as string }]]);
    });

    it("is one press, however often it arrives", async () => {
        const presses = pressesOf("window");
        presses.tell(on());
        passes(60_000);
        presses.tell(on());
        await all(presses, 2);
        expect(new Set(names()).size).toBe(1);
    });

    it("is another one on another button, document, suggestion or in another window", async () => {
        const presses = pressesOf("window"), other = pressesOf("another window");
        presses.tell(on());
        presses.tell(on({ act: "undo" }));
        presses.tell(on({}, 4));
        presses.tell(on({ id: "int_2" }));
        // Together these two read alike.
        presses.tell(on({ id: "int_3" }, 11));
        presses.tell(on({ id: "int_31" }, 1));
        await all(presses, 6);
        other.tell(on());
        await all(other, 7);
        expect(new Set(names()).size).toBe(7);
    });
});

describe("a press on something to carry on with", () => {
    it("asks Cortex for it, and a double click asks once", async () => {
        const presses = pressesOf("window");
        presses.tell(pick("file"));
        passes(900);
        presses.tell(pick("file"));
        expect(await all(presses, 1)).toEqual([["PICK_UP_ACT", { ids: ["file"], request_id: expect.any(String) as string }]]);
    });

    it("asks again for the same thing a moment later, and at once for another", async () => {
        const presses = pressesOf("window");
        presses.tell(pick("file"));
        presses.tell(pick("paper"));
        passes(1_100);
        presses.tell(pick("paper"));
        expect((await all(presses, 3)).map(([, { ids }]) => ids)).toEqual([["file"], ["paper"], ["paper"]]);
        expect(new Set(names()).size).toBe(3);
    });

    it("can be about tomorrow, and that is not the same as now", async () => {
        const presses = pressesOf("window");
        presses.tell(pick("file"));
        presses.tell({ type: "pick up", act: { ids: ["file"], tomorrow: true } });
        expect((await all(presses, 2)).map(([, { ids, tomorrow }]) => [ids, tomorrow])).toEqual([[["file"], undefined], [["file"], true]]);
    });
});

it("a pause is passed on as it is", async () => {
    const presses = pressesOf("window");
    presses.tell({ type: "pause", act: { kind: "pause", minutes: 60 } });
    presses.tell({ type: "pause", act: { kind: "resume" } });
    await soon(() => expect(said).toEqual([["PAUSE_ACT", { kind: "pause", minutes: 60 }], ["PAUSE_ACT", { kind: "resume" }]]));
});

it("is said in the order in which it was made", async () => {
    const presses = pressesOf("window"), acts = ["do", "undo", "why", "later", "close"];
    for (const act of acts) presses.tell(on({ act }));
    expect((await all(presses, 5)).map(([, { act }]) => act)).toEqual(acts);
});
