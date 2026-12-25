import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Payload } from "@shared/wire/envelope";
import views from "../../../../contracts/views.json";
import { APART } from "../src/apart";
import { Shown, type Snapshot } from "../src/snapshot";
import { StatusBar } from "../src/status-bar";
import { newWorld, type World } from "./editor/vscode";

const DAY: Payload = views.day["two Macs"];
const PROPOSED: Payload = views.suggestion.proposed;
const NOTHING = { day: null, suggestion: null };
const SECOND = 1_000, MINUTE = 60 * SECOND, DAYS = 24 * 60 * MINUTE;

let drawn: Snapshot[];
let shown: Shown;

beforeEach(() => {
    vi.useFakeTimers({ now: views.day["two Macs"].table.now });
    drawn = [];
    shown = new Shown((snapshot) => drawn.push(snapshot));
});
afterEach(() => {
    shown.dispose();
    vi.useRealTimers();
});

const standing = (): string => shown.now.standing;
const title = (): unknown => shown.now.day?.title;

describe("today", () => {
    beforeEach(() => shown.turned("up"));

    it("is what Cortex said last", () => {
        shown.day({ ...DAY, rev: 4, title: "one" });
        shown.day({ ...DAY, rev: 5, title: "two" });
        expect(title()).toBe("two");
        expect(drawn).toHaveLength(2);
    });

    it("is not replaced by something older that arrives late", () => {
        shown.day({ ...DAY, rev: 5, title: "new" });
        shown.day({ ...DAY, rev: 4, title: "old" });
        expect(title()).toBe("new");
    });

    it("is gone as soon as Cortex cannot be heard, and begins anew with it", () => {
        shown.day({ ...DAY, rev: 900 });
        shown.suggestion(PROPOSED);
        shown.turned("down");
        expect(shown.now).toEqual({ standing: "down", ...NOTHING });
        shown.turned("up");
        shown.day({ ...DAY, rev: 1, title: "from another daemon" });
        expect(title()).toBe("from another daemon");
    });

    it("may be the first of a line that was never seen to break", () => {
        shown.day({ ...DAY, rev: 900 });
        shown.turned("up");
        expect(shown.now).toEqual({ standing: "up", ...NOTHING });
    });

    it.each([{}, { rev: 1 }, { rev: "1", title: "a", table: {} }, { rev: 1, title: 2, table: {} }, { rev: 1, title: "a", table: null }])(
        "is not made of %j", (payload) => {
            shown.day(payload);
            expect(shown.now.day).toBeNull();
        });
});

describe("the suggestion", () => {
    const proposed = { ...PROPOSED, rev: 3, ends: null };
    const phase = (): unknown => shown.now.suggestion?.phase;
    beforeEach(() => {
        shown.turned("up");
        shown.day(DAY);
    });

    it("follows its documents, each only forward", () => {
        shown.suggestion(proposed);
        shown.suggestion({ ...proposed, rev: 4, phase: "working" });
        shown.suggestion({ ...proposed, rev: 3 });
        expect(phase()).toBe("working");
        expect(title()).toBe(DAY.title);
        expect(drawn.map(({ suggestion }) => suggestion?.phase)).toEqual([undefined, "proposed", "working"]);
    });

    it.each([{}, { rev: 1, title: "a" }, { rev: 1, id: "a" }, { title: "a", id: "a" }, { rev: "1", title: "a", id: "a" }])("is not made of %j", (payload) => {
        shown.suggestion(payload);
        expect(shown.now.suggestion).toBeNull();
    });

    it("is the latest one, and not an older one that was about something else", () => {
        const next = { ...proposed, id: "int_next" };
        shown.suggestion({ ...next, rev: 9 });
        shown.suggestion({ ...proposed, rev: 8 });
        expect(shown.now.suggestion?.id).toBe("int_next");
        shown.suggestion({ ...proposed, rev: 10 });
        expect(shown.now.suggestion?.id).toBe(PROPOSED.id);
        shown.suggestion({ ...proposed, rev: 11, phase: "gone" });
        shown.suggestion({ ...next, rev: 9 });
        expect(shown.now.suggestion).toBeNull();
    });

    it("goes when Cortex says so, and does not come back with something older", () => {
        shown.suggestion(proposed);
        shown.suggestion({ ...proposed, rev: 5, phase: "gone" });
        expect(shown.now.suggestion).toBeNull();
        shown.suggestion({ ...proposed, rev: 4, phase: "done" });
        expect(shown.now.suggestion).toBeNull();
    });

    it("begins anew with another Cortex, though that may count from the beginning", () => {
        shown.suggestion({ ...proposed, rev: 7 });
        shown.turned("down");
        shown.turned("up");
        shown.day(DAY);
        shown.suggestion({ ...proposed, rev: 1, phase: "done" });
        expect(phase()).toBe("done");
    });

    it("is drawn together with the day, and not before that is there", () => {
        shown.turned("down");
        shown.turned("up");
        drawn = [];
        shown.suggestion(proposed);
        expect(drawn).toEqual([]);
        shown.day(DAY);
        expect(drawn).toMatchObject([{ day: { title: DAY.title }, suggestion: { id: PROPOSED.id } }]);
    });

    it("goes by itself when its time is over", () => {
        shown.suggestion({ ...proposed, ends: Date.now() + 5_000 });
        vi.advanceTimersByTime(4_999);
        expect(phase()).toBe("proposed");
        vi.advanceTimersByTime(1);
        expect(shown.now).toMatchObject({ day: { title: DAY.title }, suggestion: null });
    });

    it("is not shown if its time is over already", () => {
        shown.suggestion({ ...proposed, ends: Date.now() - 1 });
        expect(shown.now.suggestion).toBeNull();
    });

    it("gets the time its latest document gives it", () => {
        shown.suggestion({ ...proposed, ends: Date.now() + 5_000 });
        shown.suggestion({ ...proposed, rev: 4, phase: "done", ends: Date.now() + 60_000 });
        vi.advanceTimersByTime(30_000);
        expect(phase()).toBe("done");
    });

    it("may stay for longer than a timer can count", () => {
        shown.suggestion({ ...proposed, ends: Date.now() + 40 * DAYS });
        vi.advanceTimersByTime(20 * DAYS);
        expect(phase()).toBe("proposed");
    });

    it.each<[string, () => void]>([
        ["it goes", () => shown.suggestion({ ...proposed, rev: 4, phase: "gone" })],
        ["the line breaks", () => shown.turned("down")],
        ["the window closes", () => shown.dispose()],
    ])("leaves no timer behind when %s", (_what, happens) => {
        shown.suggestion({ ...proposed, ends: Date.now() + 5_000 });
        happens();
        expect(vi.getTimerCount()).toBe(0);
    });
});

describe("where Cortex stands", () => {
    it("is not a matter of guessing before it was looked for", () => expect(standing()).toBe("looking"));

    it("does not flicker while Cortex greets us", () => {
        shown.turned("down");
        drawn = [];
        shown.turned("up");
        expect(drawn).toEqual([]);
        shown.day(DAY);
        expect(drawn).toHaveLength(1);
        vi.advanceTimersByTime(2 * SECOND);
        expect(drawn).toHaveLength(1);
    });

    it("is said if the greeting takes longer than a moment", () => {
        shown.turned("up");
        vi.advanceTimersByTime(SECOND - 1);
        expect(drawn).toEqual([]);
        vi.advanceTimersByTime(1);
        expect(drawn).toEqual([{ standing: "up", ...NOTHING }]);
    });

    it.each([["nothing", () => undefined, null], ["only of a suggestion", () => shown.suggestion({ ...PROPOSED, ends: null }), { id: PROPOSED.id }]])(
        "is another version, if it answers and then says %s", (_what, says, suggestion) => {
            shown.turned("up");
            says();
            vi.advanceTimersByTime(10 * SECOND - 1);
            expect(standing()).toBe("up");
            vi.advanceTimersByTime(1);
            expect(standing()).toBe("outdated");
            expect(drawn.at(-1)?.standing).toBe("outdated");
            // It was only slow.
            shown.day(DAY);
            expect(shown.now).toMatchObject({ standing: "up", day: { title: DAY.title }, suggestion });
        });

    it("is not called anything else because the first day was all it had to say for hours", () => {
        shown.turned("up");
        shown.day(DAY);
        vi.advanceTimersByTime(3_600_000);
        expect(standing()).toBe("up");
        shown.turned("down");
        vi.advanceTimersByTime(3_600_000);
        expect(standing()).toBe("down");
        shown.missing();
        vi.advanceTimersByTime(3_600_000);
        expect(standing()).toBe("missing");
    });

    it("is starting until it is heard, for as long as a start may take", () => {
        shown.turned("down");
        // Pressed twice, half a minute apart.
        shown.starting();
        vi.advanceTimersByTime(MINUTE / 2);
        shown.starting();
        shown.turned("down");
        vi.advanceTimersByTime(MINUTE - 1);
        expect(standing()).toBe("starting");
        vi.advanceTimersByTime(1);
        expect([standing(), vi.getTimerCount()]).toEqual(["down", 0]);
    });

    it("leaves no timer behind when the window closes", () => {
        shown.starting();
        shown.dispose();
        expect(vi.getTimerCount()).toBe(0);
    });

    it("is missing for as long as nothing else is known, if a start has shown that", () => {
        shown.turned("down");
        shown.starting();
        shown.missing();
        vi.advanceTimersByTime(2 * MINUTE);
        expect(drawn.map((one) => one.standing)).toEqual(["down", "starting", "missing"]);
    });

    it("is no longer starting once it is there", () => {
        shown.starting();
        shown.turned("up");
        shown.day(DAY);
        vi.advanceTimersByTime(2 * MINUTE);
        expect(shown.now).toMatchObject({ standing: "up", day: { title: DAY.title } });
    });

    it("can be that it does not know us, or speaks another version", () => {
        shown.starting();
        shown.turned("refused");
        expect(standing()).toBe("refused");
        shown.turned("outdated");
        expect(standing()).toBe("outdated");
        vi.advanceTimersByTime(2 * MINUTE);
        expect(standing()).toBe("outdated");
    });
});

describe("the status bar", () => {
    let world: World;
    let bar: StatusBar;
    beforeEach(() => {
        world = newWorld();
        bar = new StatusBar("cortex.today.focus");
    });
    const item = () => world.statusBar[0];
    const up = (day: object): Snapshot => ({ standing: "up", day: day as Snapshot["day"], suggestion: null });

    it("is one item with one word, and opens the panel", () => {
        expect(world.statusBar).toHaveLength(1);
        expect(item()).toMatchObject({ text: "Cortex", name: "Cortex", command: "cortex.today.focus", visible: true });
        bar.dispose();
        expect(item()?.gone).toBe(true);
    });

    // Its name alone would read as if it were there.
    it.each(Object.entries({
        starting: "Starting Cortex", up: "Starting Cortex", down: "Cortex isn’t running", missing: "Cortex isn’t on this Mac",
        refused: "Cortex isn’t connected", outdated: "Cortex isn’t connected",
    } satisfies Record<keyof typeof APART, string>))("says while Cortex is %s: %s", (standing, text) => {
        const name = standing as keyof typeof APART;
        bar.show({ standing: name, ...NOTHING });
        // In the colour of everything there: the one for what is disabled cannot be read on most status bars.
        expect(item()).toMatchObject({ text, tooltip: APART[name].title, color: undefined, backgroundColor: undefined });
    });

    it.each(Object.entries(views.day))("in the state '%s'", (state, day) => {
        bar.show(up(day));
        const expected: Record<string, string> = {
            paused: "Paused until 16:32", "paused, and nobody knows for how long": "Paused", "paused into the evening": "Paused until 18:50",
            "day ended": "Done for today", "tomorrow is set": "Done for today",
        };
        expect(item()).toMatchObject({ text: expected[state] ?? "Cortex", color: undefined, backgroundColor: undefined });
    });

    it("says no more than its name before Cortex was looked for", () => {
        bar.show({ standing: "looking", ...NOTHING });
        expect(item()).toMatchObject({ text: "Cortex", tooltip: "Cortex" });
    });

    it.each(["two Macs", "screen shared"] as const)("says what the day is about, in the state '%s'", (state) => {
        const { title: said, detail } = views.day[state];
        bar.show(up(views.day[state]));
        expect(item()?.tooltip).toBe(`${said}\n${detail}`);
    });

    it("says until when it is quiet, if asked", () => {
        bar.show(up(views.day.quiet));
        expect(item()?.tooltip).toContain("No suggestions until 15:45.");
    });
});
