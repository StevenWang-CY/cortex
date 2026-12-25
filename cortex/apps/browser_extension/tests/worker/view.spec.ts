/** What the pages are given to draw, through the whole worker. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { clock } from "@shared/ui/clock";
import type { Link } from "../../between/snapshot";
import type { State } from "../../worker/connection/connection";
import type { Phase } from "../../worker/lifecycle/lifecycle";
import { readDay, readSuggestion } from "../../worker/view/documents";
import { linkOf } from "../../worker/view/view";
import { waiting } from "../../worker/view/words";
import { dayNamed, DAYS, suggestionNamed, SUGGESTIONS } from "../support/documents";
import { Extension } from "../support/extension";

afterEach(() => { vi.useRealTimers(); });

const day = (name: string, rev: number, change: object = {}) => ({ ...dayNamed(name), rev, ...change });
const suggestion = (name: string, rev: number, change: object = {}) => ({ ...suggestionNamed(name), rev, ...change });

describe("where Cortex stands", () => {
    it.each<[State, Phase, boolean, "yes" | "not yet" | "never", Link]>([
        ["open", "idle", true, "yes", "up"], ["open", "idle", true, "never", "outdated"],
        ["closed", "idle", true, "not yet", "down"], ["closed", "idle", false, "not yet", "unlinked"],
        ["unlinked", "idle", true, "not yet", "unlinked"], ["refused", "idle", true, "not yet", "refused"], ["outdated", "idle", true, "not yet", "outdated"],
        ["closed", "starting", true, "not yet", "starting"], ["opening", "starting", true, "not yet", "starting"],
        ["open", "starting", true, "not yet", "starting"], ["open", "starting", true, "yes", "up"],
        ["open", "stopping", true, "yes", "stopping"], ["closed", "stopping", true, "not yet", "stopping"],
    ])("%s, %s, linked %s, spoken %s: %s", (connection, phase, linked, spoken, link) => {
        expect(linkOf({ connection, phase, trouble: null, linked }, spoken, "unknown")).toBe(link);
    });

    it.each<Link>(["unknown", "down", "refused", "up"])("is what it was while that is being found out: %s", (before) => {
        for (const connection of ["opening", "open"] as const) expect(linkOf({ connection, phase: "idle", trouble: null, linked: true }, "not yet", before)).toBe(before);
    });

    it("is unknown when the browser has just started, and nobody claims that Cortex is on its way", async () => {
        const extension = new Extension();
        await extension.wakes();
        expect(await extension.shown()).toMatchObject({ link: "unknown", trouble: null, hide_words: true });
        extension.line.accept();
        await extension.settles();
        expect(await extension.shown()).toMatchObject({ link: "unknown", hide_words: true });
    });

    it("is known when Cortex has said how the day stands", async () => {
        const extension = new Extension();
        await extension.wakes();
        await extension.meets({ day: null });
        expect((await extension.shown()).link).toBe("unknown");
        await extension.says("DAY_VIEW", dayNamed("two Macs"));
        expect(await extension.shown()).toMatchObject({ link: "up", hide_words: false });
    });

    it("is another matter if Cortex never says so: it does not know what a day is", async () => {
        const extension = new Extension();
        await extension.wakes();
        await extension.meets({ day: null });
        await extension.passes(9_000);
        expect((await extension.shown()).link).toBe("unknown");
        await extension.passes(1_000);
        expect((await extension.shown()).link).toBe("outdated");
        await extension.says("DAY_VIEW", dayNamed("two Macs"));
        expect((await extension.shown()).link).toBe("up");
    });

    it("begins anew with every line: what is said counts from there, and so does the time in which nothing is", async () => {
        const extension = await Extension.up();
        await extension.hangsUp();
        await extension.passes(500);
        await extension.meets({ day: null });
        expect((await extension.shown()).link).toBe("down");
        await extension.passes(6_000);
        await extension.hangsUp();
        await extension.passes(5_000);
        // More than ten seconds without a day, but on two lines.
        await extension.meets({ day: null });
        expect((await extension.shown()).link).toBe("down");
        await extension.passes(9_000);
        expect((await extension.shown()).link).toBe("down");
        await extension.passes(1_000);
        expect((await extension.shown()).link).toBe("outdated");
    });

    it("does not change while a worker that has slept finds its way back", async () => {
        const extension = await Extension.up();
        const seen: string[] = [];
        extension.chrome.changed.addListener(({ ui }, area) => { if (area === "session" && ui) seen.push(JSON.stringify(ui.newValue)); });
        extension.chrome.session.writes.length = 0;
        await extension.naps();
        expect(seen).toEqual([]);
        // It does not even write down once more what stands there already.
        expect(extension.chrome.session.writes).toEqual([]);
    });
});

describe("the documents", () => {
    it("are kept where they belong: the day on the disk, the suggestion for the moment", async () => {
        const extension = await Extension.up();
        await extension.says("SUGGESTION_VIEW", suggestionNamed("proposed"));
        expect(await extension.day()).toEqual(dayNamed("two Macs"));
        expect((await extension.shown()).suggestion).toEqual(suggestionNamed("proposed"));
        expect(JSON.stringify(await extension.chrome.local.get())).not.toContain(suggestionNamed("proposed").title);
    });

    it("never go back to an earlier word", async () => {
        const extension = await Extension.up({ day: day("paused", 5) });
        await extension.says("DAY_VIEW", day("two Macs", 4));
        await extension.says("SUGGESTION_VIEW", suggestion("done", 9));
        await extension.says("SUGGESTION_VIEW", suggestion("working", 8));
        expect(await extension.day()).toMatchObject({ title: "Paused until 16:32." });
        expect((await extension.shown()).suggestion).toMatchObject({ phase: "done" });
    });

    it("begin anew with another Cortex, which counts from the beginning", async () => {
        const extension = await Extension.up({ day: day("two Macs", 90) });
        await extension.says("SUGGESTION_VIEW", suggestion("proposed", 90));
        await extension.hangsUp();
        await extension.passes(500);
        await extension.meets({ day: day("paused", 1) });
        expect((await extension.shown()).suggestion).toBeNull();
        await extension.says("SUGGESTION_VIEW", suggestion("two steps", 1));
        expect(await extension.day()).toMatchObject({ rev: 1 });
        expect((await extension.shown()).suggestion).toMatchObject({ rev: 1 });
    });

    it("that nobody can draw are left out, and the last good one stays", async () => {
        const extension = await Extension.up();
        await extension.says("DAY_VIEW", { rev: 1e6 });
        await extension.says("SUGGESTION_VIEW", { rev: 1e6 });
        expect(await extension.day()).toEqual(dayNamed("two Macs"));
        expect((await extension.shown()).suggestion).toBeNull();
    });

    it("are drawn again after the disk was full, although they are the same", async () => {
        const extension = await Extension.up();
        extension.chrome.diskIsFull();
        await extension.says("DAY_VIEW", day("no goal", 1e6));
        extension.chrome.works();
        await extension.says("DAY_VIEW", day("no goal", 1e6));
        expect(await extension.day()).toMatchObject({ title: "Working since 13:58." });
    });

    it.each(Object.entries(DAYS))("day: %s can be drawn", (_, value) => { expect(readDay(value)).toEqual(value); });
    it.each(Object.entries(SUGGESTIONS))("suggestion: %s can be drawn", (_, value) => { expect(readSuggestion(value)).toEqual(value); });

    it.each([
        ["title", 7], ["rev", "1"], ["rev", Number.NaN], ["day", null], ["table", null], ["table", { start: 1 }], ["quieted", { kind: "nap", title: "" }],
        ["table", { ...dayNamed("two Macs").table, strokes: [{ lane: -1, start: 1, end: 2 }] }], ["table", { ...dayNamed("two Macs").table, start: -1 }],
    ])("a day with %s %j cannot", (name, value) => { expect(readDay({ ...dayNamed("two Macs"), [name]: value })).toBeNull(); });

    it.each<[string, unknown]>([
        ["pick_up", [{ id: "a" }]], ["pick_up", "none"], ["week", [{}]], ["recent_goals", [7]], ["recent_goals", "all"], ["detail", { html: "" }], ["continue_from", 7], ["date", []], ["hours24", "no"],
        ["told", "a long day"], ["told", [7]], ["told", [{}]], ["begin", "tomorrow"], ["begin", { id: "file" }], ["begin", { id: 7, title: "Begin" }], ["begin", []],
    ])("a day with %s %j can, without that", (name, value) => {
        const { [name]: _, ...rest } = dayNamed("two Macs") as unknown as Record<string, unknown>;
        expect(readDay({ ...rest, [name]: value })).toEqual(rest);
    });

    it("a day loses only the small thing in it that is of the wrong kind", () => {
        const { table, ...rest } = dayNamed("two Macs");
        const read = readDay({
            ...rest, table: { ...table, lanes: [{ label: "A", note: { a: 1 }, here: "yes" }] },
            pick_up: [{ id: "a", title: "A", href: 7, note: [], detail: "soon" }],
        });
        expect([read?.table.lanes, read?.pick_up]).toEqual([[{ label: "A" }], [{ id: "a", title: "A", detail: "soon" }]]);
        // What is in the place of the button only if it is a sentence.
        expect(readDay({ ...rest, table, begin: { id: "a", title: "Begin", note: { a: 1 }, href: null } })?.begin).toEqual({ id: "a", title: "Begin", href: null });
    });

    it.each<[unknown, boolean | undefined]>([[true, true], [false, false], [undefined, undefined], ["no", true], [0, true], [{}, true]])(
        "whoever says %j about hidden words means %j", (said, meant) => { expect(readDay({ ...dayNamed("two Macs"), hide_words: said })?.hide_words).toBe(meant); });

    it.each([
        ["phase", "sleeping"], ["steps", [{}]], ["steps", [{ id: "a", text: "A", where: "", state: "lost" }]], ["main", { act: "format", label: "Do it" }], ["ends", "soon"], ["id", undefined], ["step_ids", [1]],
    ])("a suggestion with %s %j cannot", (name, value) => { expect(readSuggestion({ ...suggestionNamed("proposed"), [name]: value })).toBeNull(); });

    it.each([["why", "because"], ["asides", [{ act: "format", label: "" }]], ["note", 7], ["text", null]])("a suggestion with %s %j can, without that", (name, value) => {
        const read = readSuggestion({ ...suggestionNamed("proposed"), [name]: value }) as unknown as Record<string, unknown> | null;
        expect(read).not.toBeNull();
        expect(read?.[name] ?? null).toBeNull();
    });
});

describe("a suggestion", () => {
    async function proposed(): Promise<Extension> {
        const extension = await Extension.up();
        await extension.says("SUGGESTION_VIEW", suggestionNamed("proposed"));
        return extension;
    }

    it("goes when Cortex takes it away", async () => {
        const extension = await proposed();
        await extension.says("SUGGESTION_VIEW", suggestion("proposed", 1e6, { phase: "gone" }));
        expect((await extension.shown()).suggestion).toBeNull();
    });

    it("stays where it is while the worker wakes up, for somebody has just opened the popup to see it", async () => {
        const extension = await proposed(), { suggestion: before } = await extension.shown();
        await extension.sleeps();
        await extension.wakes();
        extension.line.accept();
        await extension.settles();
        expect(before).not.toBeNull();
        expect((await extension.shown()).suggestion).toEqual(before);
        // Whether it still stands, only Cortex can say. If there is one, it says so whenever it is met.
        await extension.naps();
        expect((await extension.shown()).suggestion).toBeNull();
    });

    it("goes when somebody quits Cortex", async () => {
        const extension = await proposed();
        await extension.press({ type: "stop" });
        expect(await extension.shown()).toMatchObject({ link: "stopping", suggestion: null });
    });

    it("goes when nobody could say yes to it any more", async () => {
        const extension = await proposed();
        await extension.hangsUp();
        expect((await extension.shown()).suggestion).toBeNull();
        await extension.passes(500);
        await extension.meets();
        expect((await extension.shown()).suggestion).toBeNull();
    });
});

describe("while somebody stays on something", () => {
    it("it is said in one line, which counts the sites", async () => {
        const extension = await Extension.up();
        expect(await extension.shown()).toMatchObject({ stay: null, waiting: "Eleven sites will wait." });
        await extension.press({ type: "stay", minutes: 0 });
        expect(await extension.shown()).toMatchObject({ stay: { until: "", ends: null }, waiting: "Eleven sites wait until you let them through." });
        await extension.press({ type: "anyway", url: "https://www.youtube.com/" });
        expect((await extension.shown()).waiting).toBe("Ten sites wait until you let them through.");
        await extension.press({ type: "stay", minutes: null });
        expect(await extension.shown()).toMatchObject({ stay: null, waiting: "Eleven sites will wait." });
    });

    it("hours are written as Cortex writes them", async () => {
        const extension = await Extension.up();
        await extension.press({ type: "stay", minutes: 35 });
        expect(await extension.shown()).toMatchObject({ stay: { until: "16:05" }, waiting: "Eleven sites wait until 16:05." });
        await extension.says("DAY_VIEW", day("two Macs", 1e6, { hours24: false }));
        expect(await extension.shown()).toMatchObject({ stay: { until: "4:05 pm" }, waiting: "Eleven sites wait until 4:05 pm." });
    });

    it("that stays so without Cortex", async () => {
        const extension = await Extension.up();
        await extension.press({ type: "stay", minutes: 35 });
        await extension.hangsUp();
        expect(await extension.shown()).toMatchObject({ link: "down", stay: { until: "16:05" } });
        await extension.sleeps();
        await extension.wakes();
        expect(await extension.shown()).toMatchObject({ stay: { until: "16:05" } });
    });

    it("there are words for every number of sites", () => {
        expect([waiting(0, null), waiting(1, null), waiting(2, null), waiting(11, null), waiting(0, "16:20"), waiting(1, ""), waiting(13, null), waiting(24, null)]).toEqual([
            "No site will wait.", "One site will wait.", "Two sites will wait.", "Eleven sites will wait.", "No site waits until 16:20.", "One site waits until you let it through.", "Thirteen sites will wait.", "24 sites will wait.",
        ]);
    });

    it.each([[0, 5, "0:05", "12:05 am"], [9, 0, "9:00", "9:00 am"], [12, 0, "12:00", "noon"], [12, 1, "12:01", "12:01 pm"], [0, 0, "0:00", "midnight"], [23, 59, "23:59", "11:59 pm"]])("clock %i:%i", (hour, minute, whole, half) => {
        const at = new Date(2026, 11, 22, hour, minute).getTime();
        expect([clock(at, true), clock(at, false)]).toEqual([whole, half]);
    });
});

describe("the toolbar", () => {
    const WHOLE = "icons/16.png", PARTED = "icons/paused-16.png";

    it.each(["paused", "day ended"])("shows two bars and says why: %s", async (name) => {
        const extension = await Extension.up({ day: day(name, 1) }), { worn } = extension.chrome;
        expect(worn).toMatchObject({ icon: PARTED, title: `Cortex. ${dayNamed(name).quieted?.title}` });
        await extension.says("DAY_VIEW", day("two Macs", 2));
        expect(worn).toMatchObject({ icon: WHOLE, title: "Cortex" });
    });

    it("is told only when something about it changes", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) });
        const { times } = extension.chrome.worn;
        for (let rev = 2; rev <= 6; rev += 1) await extension.says("DAY_VIEW", day("two Macs", rev));
        expect(extension.chrome.worn.times).toBe(times);
    });

    it("shows the bars as well while Cortex is not there, for nothing is measured then either", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) }), { worn } = extension.chrome;
        await extension.hangsUp();
        expect(worn).toMatchObject({ icon: PARTED, title: "Cortex isn’t running on this Mac." });
        await extension.passes(500);
        expect(worn.icon).toBe(PARTED);
        await extension.meets();
        expect(worn).toMatchObject({ icon: WHOLE, title: "Cortex" });
        // A pause that was the last that was heard of it is not what is said then.
        await extension.says("DAY_VIEW", day("paused", 1e6));
        await extension.hangsUp();
        expect(worn.title).toBe("Cortex isn’t running on this Mac.");
    });

    it("shows none when Cortex only keeps to itself, or before anybody knows how it stands", async () => {
        const extension = new Extension(), { worn } = extension.chrome;
        await extension.wakes();
        // Until it is told anything, it shows what stands in the manifest.
        expect(worn.times).toBe(0);
        extension.line.accept();
        await extension.settles();
        expect([(await extension.shown()).link, worn.icon, worn.title]).toEqual(["unknown", WHOLE, "Cortex"]);
        await extension.hangsUp();
        await extension.passes(30_000);
        await extension.meets({ day: day("quiet", 1) });
        expect(worn).toMatchObject({ icon: WHOLE, title: "Cortex" });
    });

    it("has worn what it should after it could not be told once", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) });
        extension.chrome.refuses("action.setIcon");
        await extension.says("DAY_VIEW", day("paused", 2));
        extension.chrome.works();
        await extension.says("DAY_VIEW", day("paused", 3));
        expect(extension.chrome.worn.icon).toBe(PARTED);
    });
});

describe("when somebody else begins to look on", () => {
    it("the suggestion is not for them, and is there again as soon as they are gone", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) });
        await extension.says("SUGGESTION_VIEW", suggestion("proposed", 1));
        await extension.says("DAY_VIEW", day("screen shared", 2));
        expect((await extension.shown()).suggestion).toBeNull();
        // Nor one that comes meanwhile, and not after the worker has slept either.
        await extension.says("SUGGESTION_VIEW", suggestion("proposed", 2));
        expect(JSON.stringify(await extension.chrome.session.get(null))).not.toContain(suggestionNamed("proposed").title);
        await extension.says("DAY_VIEW", day("two Macs", 3));
        expect((await extension.shown()).suggestion).toMatchObject({ rev: 2 });
    });

    it("both the snapshot and the day say so", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) });
        await extension.says("DAY_VIEW", day("screen shared", 2));
        expect([(await extension.shown()).hide_words, (await extension.day())?.hide_words]).toEqual([true, true]);
    });

    it("the words go although the disk is full", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) });
        extension.chrome.diskIsFull();
        await extension.says("DAY_VIEW", day("screen shared", 2));
        expect((await extension.shown()).hide_words).toBe(true);
    });

    it("they go before the day is written, and come back after it", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) });
        const seen: string[] = [];
        extension.chrome.changed.addListener((changes, area) => { seen.push(`${area}: ${Object.keys(changes).join()}`); });
        await extension.says("DAY_VIEW", day("screen shared", 2));
        expect(seen).toEqual(["session: ui", "local: day"]);
    });

    it("nobody forgets that because the worker ends, or because the browser is started while they look on", async () => {
        const extension = await Extension.up({ day: day("screen shared", 1) });
        await extension.sleeps();
        await extension.wakes();
        expect((await extension.shown()).hide_words).toBe(true);
        await extension.restarts();
        expect((await extension.shown()).hide_words).toBe(true);
        await extension.meets({ day: day("screen shared", 1) });
        expect((await extension.shown()).hide_words).toBe(true);
    });
});

describe("what is written", () => {
    it("is written once for every change, and never without one", async () => {
        const extension = await Extension.up(), { session, local } = extension.chrome;
        const count = () => [session.writes.length, local.writes.length];
        const [before = 0, kept = 0] = count();
        await extension.says("DAY_VIEW", day("no goal", 1e6));
        await extension.says("SUGGESTION_VIEW", suggestionNamed("proposed"));
        expect(count()).toEqual([before + 1, kept + 1]);
        for (let minute = 0; minute < 10; minute += 1) {
            await extension.says("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 0, new_tab_page: true });
            await extension.says("DAY_VIEW", day("no goal", 1e6));
            await extension.says("SUGGESTION_VIEW", suggestionNamed("proposed"));
            await extension.passes(60_000);
        }
        expect(count()).toEqual([before + 1, kept + 1]);
    });

    it("is drawn again after it could not be written once", async () => {
        const extension = await Extension.up();
        extension.chrome.refuses("storage.session.set", "Session storage quota bytes exceeded");
        await extension.says("SUGGESTION_VIEW", suggestion("proposed", 1));
        extension.chrome.works();
        await extension.says("SUGGESTION_VIEW", suggestion("proposed", 1));
        expect((await extension.shown()).suggestion).toMatchObject({ rev: 1 });
    });

    it("is written in the order in which it was said, also if one write takes its time", async () => {
        const extension = await Extension.up();
        const links: unknown[] = [];
        let first = true;
        extension.chrome.around = async (call, work, [values]) => {
            if (call !== "storage.session.set" || !(values as object).hasOwnProperty("ui")) return work();
            if (first) await new Promise((resolve) => { setTimeout(resolve, 200); });
            first = false;
            links.push((values as { ui: { link: Link } }).ui.link);
            return work();
        };
        void extension.press({ type: "stop" });
        await extension.settles();
        extension.line.hangUp();
        await extension.passes(60_000);
        expect(links).toEqual(["stopping", "down"]);
    });

    it("leaves out a day that another has overtaken while the disk took its time", async () => {
        const extension = await Extension.up({ day: day("two Macs", 1) });
        const written: unknown[] = [];
        extension.chrome.around = async (call, work, [values]) => {
            const { day: kept } = values as { day?: { rev: number } };
            if (call !== "storage.local.set" || !kept) return work();
            await new Promise((resolve) => { setTimeout(resolve, 400); });
            written.push(kept.rev);
            return work();
        };
        for (let rev = 2; rev <= 40; rev += 1) await extension.says("DAY_VIEW", day("two Macs", rev));
        await extension.passes(1_000);
        expect([written, (await extension.day())?.rev]).toEqual([[2, 40], 40]);
    });

    it("says whether a new tab shows the day", async () => {
        const extension = await Extension.up();
        expect(await extension.chrome.local.get("new_tab")).toEqual({});
        await extension.says("SETTINGS_SYNC", { new_tab_page: false });
        expect(await extension.chrome.local.get("new_tab")).toEqual({ new_tab: false });
        await extension.says("SETTINGS_SYNC", { new_tab_page: true });
        expect(await extension.chrome.local.get("new_tab")).toEqual({ new_tab: true });
    });
});
