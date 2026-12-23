import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { InFront } from "@shared/generated/cortex_schemas";
import { Front, isPaused } from "@shared/wire/front";

const at = (path: string): InFront => ({ file: { repository: "github.com/somebody/thing", path } });

let said: string[];
let hears: boolean;
let front: Front;

beforeEach(() => {
    vi.useFakeTimers();
    said = [];
    hears = true;
    front = new Front((word) => {
        if (hears) said.push(word.file?.path ?? "nothing");
        return hears;
    });
});

afterEach(() => {
    expect(vi.getTimerCount()).toBe(0);
    vi.useRealTimers();
});

it("tells at once what is in front, and nothing twice", () => {
    front.listens(true);
    expect(said).toEqual(["nothing"]);
    vi.advanceTimersByTime(1_000);
    front.is(at("a.ts"));
    front.is(at("a.ts"));
    expect(said).toEqual(["nothing", "a.ts"]);
    vi.advanceTimersByTime(60_000);
    front.is(at("a.ts"));
    expect(said).toEqual(["nothing", "a.ts"]);
});

it("tells once a second at most, and the last of it always", () => {
    front.is(at("a.ts"));
    front.listens(true);
    for (const path of ["b.ts", "c.ts", "d.ts"]) {
        vi.advanceTimersByTime(300);
        front.is(at(path));
    }
    expect(said).toEqual(["a.ts"]);
    vi.advanceTimersByTime(99);
    expect(said).toEqual(["a.ts"]);
    vi.advanceTimersByTime(1);
    expect(said).toEqual(["a.ts", "d.ts"]);
    front.is(at("e.ts"));
    vi.advanceTimersByTime(999);
    expect(said).toEqual(["a.ts", "d.ts"]);
    vi.advanceTimersByTime(1);
    expect(said).toEqual(["a.ts", "d.ts", "e.ts"]);
});

it("does not mention a place that was left again within the second", () => {
    front.is(at("a.ts"));
    front.listens(true);
    front.is(at("b.ts"));
    front.is(at("a.ts"));
    vi.advanceTimersByTime(5_000);
    expect(said).toEqual(["a.ts"]);
});

it("says nothing while Cortex does not listen, and then what is in front, once more", () => {
    front.is(at("a.ts"));
    expect(said).toEqual([]);
    front.listens(true);
    front.is(at("b.ts"));
    front.listens(false);
    vi.advanceTimersByTime(5_000);
    front.is(at("c.ts"));
    front.is({});
    front.is(at("a.ts"));
    expect(said).toEqual(["a.ts"]);
    front.listens(true);
    front.listens(true);
    expect(said).toEqual(["a.ts", "a.ts"]);
});

it("does not count what could not be sent", () => {
    front.listens(true);
    vi.advanceTimersByTime(1_000);
    hears = false;
    front.is(at("a.ts"));
    hears = true;
    front.is(at("a.ts"));
    expect(said).toEqual(["nothing", "a.ts"]);
});

it("is a pause if somebody has paused Cortex or ended the day, and not if it only is quiet", () => {
    const kinds = ["pause", "day", "quiet"] as const;
    expect(kinds.map((kind) => isPaused({ quieted: { kind, title: "" } }))).toEqual([true, true, false]);
    expect([isPaused({ quieted: null }), isPaused({})]).toEqual([false, false]);
});
