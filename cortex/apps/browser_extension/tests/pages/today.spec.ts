import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DAY, type Link, SNAPSHOT, UNKNOWN } from "../../between/snapshot";
import { isStill, standing } from "../../between/standing";
import { follow, hidesWords, type Stored } from "../../pages/stored";
import { asOf, bare, dayOf, untilNextMinute } from "../../pages/today";
import { Chrome } from "../support/chrome";
import { dayNamed, momentOf } from "../support/documents";

const day = dayNamed("two Macs");
const now = momentOf(day);
const HOUR = 3_600_000;

describe("the day", () => {
    it("begins at four in the morning", () => {
        const at = (hour: number, minute = 0) => new Date(2026, 11, 22, hour, minute).getTime();
        expect([at(3, 59), at(4), at(23, 59)].map(dayOf)).toEqual(["2026-12-21", "2026-12-22", "2026-12-22"]);
        expect(dayOf(new Date(2027, 0, 1, 2).getTime())).toBe("2026-12-31");
    });

    it("goes on by itself: the marker follows the clock, and only on the sheet", () => {
        expect(asOf(day, now + 60_000)).toEqual({ ...day, table: { ...day.table, now: now + 60_000 } });
        expect(asOf(day, day.table.end + 1).table.now).toBeNull();
        expect(asOf(day, day.table.start - 1).table.now).toBeNull();
    });

    it("stands still while it is paused, and once it was ended", () => {
        for (const name of ["paused", "paused, and nobody knows for how long", "day ended"]) {
            const stopped = dayNamed(name);
            expect([0, 1, 90].map((minutes) => asOf(stopped, momentOf(stopped) + minutes * 60_000))).toEqual([stopped, stopped, stopped]);
        }
        // While Cortex only says nothing by itself, the day goes on.
        expect(asOf(dayNamed("quiet"), now + 60_000).table.now).toBe(now + 60_000);
    });

    it("has the time until which somebody stays on one thing, as long as that lies ahead", () => {
        const stay = { until: "16:20", ends: now + 52 * 60_000 }, agreed = { at: stay.ends, label: "16:20" };
        expect(asOf(day, now, stay).table).toEqual({ ...day.table, now, agreed });
        expect([asOf(day, stay.ends, stay), asOf(day, now, { until: "", ends: null }), asOf(day, now)].map(({ table }) => table.agreed ?? null)).toEqual([null, null, null]);
        // Also in a day on which nothing has been recorded yet. A pause has an end of its own.
        expect(asOf(null, new Date(2026, 11, 22, 9, 30).getTime(), stay).table.agreed).toEqual(agreed);
        expect(asOf(dayNamed("paused"), now, stay).table.agreed?.label).toBe("16:32");
    });

    it("is not yesterday", () => {
        const next = asOf(day, now + 24 * HOUR);
        const { title, asks, detail } = dayNamed("nothing yet");
        expect(next).toMatchObject({ title, asks, detail, table: { strokes: [], marks: [], spoken: "No work recorded." } });
        expect(next.week).toBeUndefined();
        expect(next.quieted).toBeUndefined();
        // Only what this browser can open by itself is left of it.
        expect((next.pick_up ?? []).map(({ id }) => id)).toEqual(["paper", "talk"]);
        expect(next.table.lanes).toEqual(day.table.lanes);
    });

    it("is a pause no longer than it lasted", () => {
        expect(asOf(dayNamed("paused"), now + 24 * HOUR).quieted).toBeUndefined();
    });

    it("is not over at four in the morning for whoever is still up", () => {
        const four = new Date(2026, 11, 23, 4).getTime(), up = { ...day, until: four + 90 * 60_000 };
        expect([up, day].map((one) => asOf(one, four + HOUR).title)).toEqual([day.title, dayNamed("nothing yet").title]);
        expect(asOf(up, four + 2 * HOUR).title).toBe(dayNamed("nothing yet").title);
        // Once they have ended it there is nobody on its line.
        const ended = { ...dayNamed("day ended"), until: four + 24 * HOUR };
        expect(asOf({ ...ended, table: { ...ended.table, now: null } }, four + HOUR).table.now).toBeNull();
    });

    it("is an empty sheet before the first one", () => {
        const first = asOf(null, new Date(2026, 11, 22, 9, 30).getTime());
        expect(first).toMatchObject({ title: dayNamed("nothing yet").title, day: "2026-12-22", pick_up: [] });
        expect(first.table.ticks?.map(({ at }) => new Date(at).getHours())).toEqual([8, 10, 12, 14, 16, 18]);
        expect(first.table.now).toBe(new Date(2026, 11, 22, 9, 30).getTime());
    });

    it("writes the hours as Cortex did", () => {
        const labels = (hours24: boolean) => asOf({ ...day, hours24 }, now + 24 * HOUR).table.ticks?.map(({ label }) => label);
        expect([labels(true), labels(false)]).toEqual([["8", "10", "12", "14", "16", "18"], ["8 am", "10 am", "noon", "2 pm", "4 pm", "6 pm"]]);
    });

    it("writes them as this browser does before Cortex has written any", () => {
        const twelve = new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hour12 === true;
        expect(asOf(null, now).table.ticks?.[0]?.label).toBe(twelve ? "8 am" : "8");
    });

    it("is bare when others look on: when somebody worked, and nothing else", () => {
        const { lanes = [], strokes = [], underlined = [], parts = [], spoken } = bare(day.table);
        expect([lanes.map(({ label }) => label), underlined, parts]).toEqual([["", ""], [], []]);
        expect(strokes.map((stroke) => Object.keys(stroke))).toEqual((day.table.strokes ?? []).map(() => ["lane", "start", "end"]));
        // It is read aloud, and names the Macs and what was hard going.
        expect(spoken).toBe("The lines of your day.");
    });

    it("wakes the page at the full minute", () => {
        expect(untilNextMinute(120_000)).toBe(60_000);
        expect(untilNextMinute(179_999)).toBe(1);
    });
});

describe("what is stored", () => {
    let chrome: Chrome, drawn: Stored[];
    beforeEach(() => { chrome = Chrome.install(); drawn = []; });
    afterEach(() => {
        vi.useRealTimers();
        Reflect.deleteProperty(document, "fonts");
    });
    const start = () => follow((stored) => { drawn.push(stored); });

    it("is drawn once at first, and then whenever it changes", async () => {
        await chrome.local.set({ [DAY]: day });
        await start();
        await chrome.session.set({ [SNAPSHOT]: { ...UNKNOWN, link: "up" } });
        await chrome.local.set({ journal: {} });
        expect(drawn.map(({ ui, day: today }) => [ui.link, today?.title])).toEqual([["unknown", day.title], ["up", day.title]]);
    });

    it("is the newer word when it changes while it is being read", async () => {
        await chrome.session.set({ [SNAPSHOT]: { ...UNKNOWN, link: "down" } });
        const reading = start();
        await chrome.session.set({ [SNAPSHOT]: { ...UNKNOWN, link: "up" } });
        await reading;
        expect(drawn.at(-1)?.ui.link).toBe("up");
    });

    it.each([["is drawn as soon as the typeface has come", true], ["is drawn without the typeface if that takes a second", false]])("%s", async (_, comes) => {
        vi.useFakeTimers();
        let hasCome: (faces: readonly unknown[]) => void = () => undefined;
        const load = () => new Promise((resolve) => { hasCome = resolve; });
        Object.defineProperty(document, "fonts", { configurable: true, value: { load } });
        const reading = start();
        await vi.advanceTimersByTimeAsync(900);
        expect(drawn).toEqual([]);
        if (comes) hasCome([]);
        else await vi.advanceTimersByTimeAsync(100);
        await reading;
        expect(drawn).toHaveLength(1);
    });

    it("counts as unknown before the worker has said anything", async () => {
        await start();
        expect(drawn).toEqual([{ ui: UNKNOWN, day: null, newTab: true }]);
    });

    it("has words that anybody may read if others look on, but nobody knows whether they do until Cortex has spoken", () => {
        const known = { ...UNKNOWN, link: "up", hide_words: false } as const, shared = dayNamed("screen shared");
        expect([hidesWords({ ui: UNKNOWN, day }), hidesWords({ ui: UNKNOWN, day: shared }), hidesWords({ ui: UNKNOWN, day: null })]).toEqual([true, true, true]);
        expect([hidesWords({ ui: known, day }), hidesWords({ ui: { ...known, hide_words: true }, day: shared }), hidesWords({ ui: { ...known, link: "down" }, day })]).toEqual([false, false, false]);
        // The disk was full, and what lies there is still the day before that.
        expect([hidesWords({ ui: { ...known, hide_words: true }, day }), hidesWords({ ui: { ...known, hide_words: true }, day: null })]).toEqual([true, true]);
        // The words are back in the snapshot first, and a moment later in the day.
        expect(hidesWords({ ui: known, day: shared })).toBe(false);
    });
});

describe("where Cortex stands", () => {
    it("is Cortex's own to say while it is there", () => {
        expect([standing({ link: "up", trouble: "stop" }), standing({ link: "unknown", trouble: "stop" })]).toEqual([null, null]);
    });

    it("nothing is measured while it is paused, after the day has ended, and while it is not there", () => {
        const stands = (link: Link, name: string | null) => isStill({ link, trouble: null }, name === null ? null : dayNamed(name));
        expect(["paused", "day ended", "tomorrow is set"].map((name) => stands("up", name))).toEqual([true, true, true]);
        expect(["two Macs", "quiet", "screen shared", null].map((name) => stands("up", name))).toEqual([false, false, false, false]);
        expect((["starting", "stopping", "down", "unlinked", "refused", "outdated"] as const).map((link) => stands(link, "two Macs"))).toEqual(Array.from({ length: 6 }, () => true));
        // Whatever was the last that was heard: nobody knows yet.
        expect(["two Macs", "paused"].map((name) => stands("unknown", name))).toEqual([false, false]);
    });

    it("comes with something to do wherever this browser can do something", () => {
        const does = (["starting", "stopping", "down", "unlinked", "refused", "outdated"] as const).map((link) => [link, standing({ link, trouble: null })?.button?.does ?? null]);
        expect(does).toEqual([["starting", null], ["stopping", null], ["down", "start"], ["unlinked", "set up"], ["refused", "open"], ["outdated", "set up"]]);
    });

    it("says what did not work, and not while it is tried again", () => {
        expect(standing({ link: "down", trouble: "start" })).toMatchObject({ title: "Cortex didn’t start.", button: { does: "start" } });
        expect(standing({ link: "down", trouble: "stop" })).toMatchObject({ title: "Cortex may still be running.", button: { does: "stop" } });
        expect(standing({ link: "refused", trouble: "open" })).toMatchObject({ title: "Cortex didn’t come forward.", button: { does: "open" } });
        expect(standing({ link: "starting", trouble: "start" })?.title).toBe("Starting Cortex.");
        // What is known now says more than what did not work before.
        expect(standing({ link: "outdated", trouble: "start" })?.title).toBe("Cortex and this extension don’t fit together.");
    });
});
