/** The rules a participant lives by, one at a time. */
import { describe, expect, it } from "vitest";
import {
    after, type Change, CLOSED, COORDINATORS, type Entry, type Go, Journal, JournalError, type Kept, type News, NOTHING_KEPT,
    type Permission, type Phase, type Place, readKept,
} from "@countermand/journal";

const ASKED: Permission = { step: "s", grant: "grant-1", digest: "digest-1", ends: 1_000 };
/** Nobody asks for it back any more after that. */
const UNTIL = 5_000;
const GRANTED: Place = { epoch: "A", at: 5 }, WANTED_BACK: Place = { epoch: "A", at: 9 };
const MADE: News = { to: "grant-1", number: 1, says: "made", body: { n: 1 } };
const UNDONE: News = { to: "undo-1", number: 2, says: "undone", body: { n: 2 } };
/** What an entry keeps of a report. The number is its own. */
const wordOf = ({ number: _, ...word }: News) => word;

/** What a store would hold. A journal can be opened on it again at any time. */
class Disk {
    readonly changes: Change[] = [];
    full = false;

    constructor(public kept: Kept = { ...NOTHING_KEPT, epoch: "A" }) {}

    open(): Journal {
        return new Journal(this.kept, async (change) => {
            if (this.full) throw new Error("disk full");
            this.changes.push(change);
            this.kept = after(this.kept, change);
        });
    }
}

function isGo(answer: Go | Entry | null): answer is Go {
    return answer !== null && "asked" in answer;
}

function admitted(journal: Journal, asked = ASKED, now = 0): Go {
    const go = journal.admit(asked, GRANTED, now);
    if (!isGo(go)) throw new Error(`refused: ${JSON.stringify(go)}`);
    return go;
}

async function begun(disk = new Disk()): Promise<Journal> {
    const journal = disk.open();
    await journal.begin(admitted(journal), { tab: 9 }, UNTIL);
    return journal;
}

async function done(disk = new Disk()): Promise<Journal> {
    const journal = await begun(disk);
    await journal.finish("s", MADE);
    return journal;
}

async function voided(journal: Journal, asked = ASKED, place = WANTED_BACK): Promise<Journal> {
    const unknown = journal.recall(asked, place);
    if (!isGo(unknown)) throw new Error("the step is known");
    await journal.void(unknown, UNDONE);
    return journal;
}

async function closed(phase: Phase, disk = new Disk()): Promise<Journal> {
    if (phase === "void" || phase === "lost") {
        disk.kept = { ...disk.kept, damaged: phase === "lost" };
        return voided(disk.open());
    }
    if (phase === "failed") {
        const journal = disk.open();
        await journal.refuse(admitted(journal), MADE);
        return journal;
    }
    const journal = await done(disk);
    await (phase === "undone" ? journal.undone("s", UNDONE) : journal.leave("s", UNDONE));
    return journal;
}

describe("a journal", () => {
    it("writes a step down before it is made, and its outcome together with the report", async () => {
        const disk = new Disk();
        const journal = await done(disk);
        await journal.undone("s", UNDONE);
        const [begun, finished, undone] = disk.changes.map((change) => change.put);
        expect(begun).toMatchObject({ phase: "begun", inverse: { tab: 9 }, word: null, place: GRANTED, until: UNTIL });
        expect(finished).toMatchObject({ phase: "done", word: wordOf(MADE), said: 1, heard: false });
        expect(undone).toMatchObject({ phase: "undone", word: wordOf(UNDONE), said: 2, heard: false });
    });

    it("changes nothing when a write fails", async () => {
        const disk = new Disk(NOTHING_KEPT);
        disk.full = true;
        const journal = disk.open();
        await expect(journal.begin({ asked: ASKED, place: GRANTED }, {}, UNTIL)).rejects.toThrow("full");
        await expect(voided(journal)).rejects.toThrow("full");
        await expect(journal.turn("A")).rejects.toThrow("full");
        expect([journal.all(), journal.epoch]).toEqual([[], null]);
    });

    it("has everything that was written when it is opened again", async () => {
        const disk = new Disk();
        const journal = await done(disk);
        await journal.hear("s", 1);
        await voided(journal, { ...ASKED, step: "t", ends: 0 });
        await journal.sweep(1);
        await journal.turn("B");
        const again = disk.open();
        expect([again.all(), again.epoch, disk.kept.over]).toEqual([journal.all(), "B", [WANTED_BACK]]);
        expect(again.all()).toHaveLength(1);
    });

    it("answers the same command twice, and admits it once", async () => {
        expect((await done()).admit(ASKED, GRANTED, 2)).toMatchObject({ phase: "done", word: wordOf(MADE) });
    });

    it("counts an undo that arrives first", async () => {
        expect((await closed("void")).admit(ASKED, GRANTED, 11)).toMatchObject({ phase: "void" });
    });

    it("lets no other permission touch a step", async () => {
        const journal = await done();
        for (const other of [{ ...ASKED, grant: "grant-2" }, { ...ASKED, digest: "digest-2" }]) {
            expect(journal.admit(other, { epoch: "A", at: 7 }, 1)).toBeNull();
            expect(journal.recall(other, WANTED_BACK)).toBeNull();
        }
    });

    it("lets a step proceed in one order only", async () => {
        const journal = await begun();
        await expect(journal.begin({ asked: ASKED, place: GRANTED }, {}, UNTIL)).rejects.toThrow(JournalError);
        await journal.finish("s", MADE);
        await expect(journal.finish("s", MADE)).rejects.toThrow(JournalError);
        await expect(journal.fail("s", MADE)).rejects.toThrow(JournalError);
        await expect(journal.say("t", MADE)).rejects.toThrow("step t is missing");
        await journal.leave("s", UNDONE);
        await expect(journal.amend("s", {})).rejects.toThrow("step s is left, expected begun or done");
        await expect(journal.undone("s", UNDONE)).rejects.toThrow(JournalError);
    });

    it("believes only the answer to its latest report", async () => {
        const journal = await done();
        await journal.say("s", { to: "undo-1", number: 7, says: "stuck", body: {} });
        await journal.hear("s", 1);
        expect(journal.unheard().map((entry) => entry.said)).toEqual([7]);
        await journal.hear("s", 7);
        expect(journal.unheard()).toEqual([]);
        await journal.undone("s", { to: "undo-1", number: 8, says: "undone", body: {} });
        expect(journal.unheard().map((entry) => entry.said)).toEqual([8]);
    });

    it("can learn more about what stands, and has nothing to say about that", async () => {
        const journal = await done();
        await journal.hear("s", 1);
        await journal.amend("s", { tab: 9, rests: "elsewhere" });
        expect(journal.get("s")).toMatchObject({ phase: "done", inverse: { rests: "elsewhere" }, word: wordOf(MADE), heard: true });
    });

    it("has nothing to report before anything was said", async () => {
        expect((await begun()).unheard()).toEqual([]);
    });

    it("does not write down again what is heard already, or is about a step long forgotten", async () => {
        const disk = new Disk();
        const journal = await done(disk);
        await journal.hear("s", 1);
        const written = disk.changes.length;
        await journal.hear("s", 1);
        await journal.hear("something long forgotten", 1);
        expect(disk.changes).toHaveLength(written);
    });

    it("keeps the last word if somebody closes a step without a new one", async () => {
        const journal = await done();
        await journal.hear("s", 1);
        await journal.undone("s", null);
        expect(journal.get("s")).toMatchObject({ phase: "undone", word: wordOf(MADE), said: 1, heard: true });
    });

    it.each([["begun", begun], ["done", done]] as const)("lets go of a %s step that is kept for good", async (_, open) => {
        const journal = await open();
        await journal.release("s");
        expect(journal.recall(ASKED, WANTED_BACK)).toMatchObject({ phase: "left", inverse: {} });
        expect(journal.unheard()).toEqual([]);
    });

    it.each([["left", 2], ["kept", 1]] as const)("knows what was %s for as long as somebody may ask for it: that there was nothing would not be true", async (how, said) => {
        const disk = new Disk();
        const journal = how === "left" ? await closed("left", disk) : await done(disk);
        if (how === "kept") await journal.release("s");
        await journal.hear("s", said);
        expect([await journal.sweep(999), await journal.sweep(1_000), await journal.sweep(UNTIL - 1), journal.unheard()]).toEqual([[], [], [], []]);
        // Its name is enough. How to undo it, and what was said about it, are gone.
        for (const opened of [journal, disk.open()]) expect(opened.recall(ASKED, WANTED_BACK)).toMatchObject({ phase: "left", inverse: {}, word: null, said });
        expect([await journal.sweep(UNTIL), disk.open().get("s")]).toEqual([["s"], undefined]);
    });

    it("has nothing to let go of when a step is closed", async () => {
        const journal = await closed("undone");
        await journal.release("s");
        await journal.release("something else");
        expect(journal.unheard().map((entry) => entry.phase)).toEqual(["undone"]);
        await expect(journal.letGo("s", 9_999)).rejects.toThrow("step s is undone, expected begun or done");
    });

    it.each([["begun", begun, 0], ["done", done, 1]] as const)("says for a while that a %s step was left, once nobody asks for it any more", async (_, open, said) => {
        const disk = new Disk();
        const journal = await open(disk);
        await journal.letGo("s", 5_000);
        for (const opened of [journal, disk.open()]) {
            // Nothing is left of how to undo it, and nothing has to be said about it.
            expect(opened.recall(ASKED, WANTED_BACK)).toMatchObject({ phase: "left", inverse: {}, word: null, said });
            expect([opened.unheard(), await opened.sweep(4_999)]).toEqual([[], []]);
        }
        // The next answer goes on counting.
        await journal.say("s", { to: "undo-1", number: said + 1, says: "left", body: {} });
        await journal.hear("s", said + 1);
        expect(await journal.sweep(5_000)).toEqual(["s"]);
    });

    it.each([null, "begun", "done", ...CLOSED] as const)("can forget everything, and that is over then (%s)", async (phase) => {
        const disk = new Disk();
        const journal = phase === null ? disk.open()
            : phase === "begun" ? await begun(disk)
            : phase === "done" ? await done(disk) : await closed(phase, disk);
        const before = disk.changes.length;
        await journal.forget();
        expect([journal.all(), disk.changes.length - before]).toEqual([[], phase === null ? 0 : 1]);
        for (const opened of [journal, disk.open()]) {
            // Whoever knows of nothing yet may still be told of it for the first time.
            expect(opened.admit(ASKED, GRANTED, 0) === null).toBe(phase !== null);
            expect(isGo(opened.admit(ASKED, { epoch: "A", at: 10 }, 0))).toBe(true);
        }
    });
});

describe("forgetting", () => {
    it.each([...CLOSED].filter((phase) => phase !== "left"))("waits until the permission of a %s step has ended", async (phase) => {
        const journal = await closed(phase);
        expect(await journal.sweep(999)).toEqual([]);
        expect(journal.admit(ASKED, GRANTED, 999)).toMatchObject({ phase });
        // After that it may go, even if nobody heard of it: nothing is there either way.
        expect(await journal.sweep(1_000)).toEqual(["s"]);
        expect(journal.admit(ASKED, GRANTED, 1_000)).toBeNull();
    });

    it("waits until it is understood that something still stands", async () => {
        expect(await (await begun()).sweep(9_999)).toEqual([]);
        expect(await (await done()).sweep(9_999)).toEqual([]);
        const heard = await done();
        await heard.hear("s", 1);
        expect(await heard.sweep(9_999)).toEqual([]);
        const left = await closed("left");
        expect([await left.sweep(9_999), left.unheard().map(({ word }) => word)]).toEqual([[], [wordOf(UNDONE)]]);
        await left.hear("s", 2);
        expect(await left.sweep(9_999)).toEqual(["s"]);
    });

    it("spares what was said a moment ago", async () => {
        const journal = await closed("undone");
        expect(await journal.sweep(9_999, ["s"])).toEqual([]);
        expect(await journal.sweep(9_999, ["t"])).toEqual(["s"]);
    });

    it.each(["failed", "undone", "void"] as const)("is not undone by setting the clock back (%s)", async (phase) => {
        const disk = new Disk();
        const journal = await closed(phase, disk);
        await journal.sweep(1_005);
        await journal.turn("A");
        for (const opened of [journal, disk.open()]) expect(opened.admit(ASKED, GRANTED, 0)).toBeNull();
    });

    it("begins before anything was done, if a permission comes after its end", async () => {
        const disk = new Disk();
        const journal = disk.open();
        expect(journal.admit(ASKED, GRANTED, 1_000)).toBeNull();
        await journal.miss(ASKED, GRANTED, 1_000);
        for (const opened of [journal, disk.open()]) {
            expect([opened.admit(ASKED, GRANTED, 0), opened.all()]).toEqual([null, []]);
            expect(isGo(opened.admit(ASKED, { epoch: "A", at: 6 }, 0))).toBe(true);
        }
        await journal.miss(ASKED, GRANTED, 1_000);
        expect(disk.changes).toHaveLength(1);
    });

    it("leaves alone what was turned away for another reason", async () => {
        const disk = new Disk();
        const journal = await done(disk);
        const written = disk.changes.length;
        await journal.miss({ ...ASKED, step: "t" }, GRANTED, 999);
        await journal.miss({ ...ASKED, step: "t" }, { epoch: "B", at: 5 }, 1_000);
        await journal.miss(ASKED, GRANTED, 1_000);
        expect([disk.changes.length - written, disk.kept.over]).toEqual([0, []]);
    });

    it("shuts nobody out for a clock that ran ahead", async () => {
        const disk = new Disk();
        const journal = disk.open();
        const ahead = { ...ASKED, ends: 1e15 };
        await voided(journal, ahead);
        await journal.sweep(1e15);
        // The clock is right again. What is granted now ends long before what was forgotten.
        const fresh = { step: "t", grant: "grant-2", digest: "digest-2", ends: 1_500 };
        for (const opened of [journal, disk.open()]) {
            expect(isGo(opened.admit(fresh, { epoch: "A", at: 10 }, 1_100))).toBe(true);
            expect(opened.admit(ahead, GRANTED, 1_100)).toBeNull();
        }
    });

    it.each([[3, 9], [9, 3]])("remembers the latest place, whatever is forgotten after it (%i, then %i)", async (one, other) => {
        const journal = await voided(new Disk().open(), ASKED, { epoch: "A", at: one });
        await voided(journal, { ...ASKED, step: "t", ends: 5_000 }, { epoch: "A", at: other });
        expect([await journal.sweep(1_000), await journal.sweep(5_000)]).toEqual([["s"], ["t"]]);
        expect(journal.admit(ASKED, { epoch: "A", at: 9 }, 0)).toBeNull();
        expect(isGo(journal.admit(ASKED, { epoch: "A", at: 10 }, 0))).toBe(true);
    });
});

describe("a coordinator", () => {
    it("can grant something only while it speaks", async () => {
        const journal = new Disk().open();
        for (const stranger of ["B", ""]) expect(journal.admit(ASKED, { epoch: stranger, at: 5 }, 0)).toBeNull();
        await journal.turn("B");
        expect(isGo(journal.admit(ASKED, { epoch: "B", at: 1 }, 0))).toBe(true);
        expect(journal.admit(ASKED, GRANTED, 0)).toBeNull();
    });

    it("counts for itself", async () => {
        const journal = await closed("void");
        await journal.sweep(1_000);
        await journal.turn("B");
        // Another one starts with a clean slate, however early its clock is.
        expect(isGo(journal.admit(ASKED, { epoch: "B", at: 1 }, 0))).toBe(true);
        // And an old greeting that arrives late brings nothing back.
        await journal.turn("A");
        expect(journal.admit(ASKED, GRANTED, 0)).toBeNull();
    });

    it("can take something back before it is met", async () => {
        const journal = await voided(new Disk().open(), ASKED, { epoch: "B", at: 9 });
        await journal.sweep(1_000);
        await journal.turn("B");
        expect(journal.admit(ASKED, { epoch: "B", at: 5 }, 0)).toBeNull();
        expect(isGo(journal.admit(ASKED, { epoch: "B", at: 10 }, 0))).toBe(true);
    });

    it("is one of a few that are remembered", async () => {
        const disk = new Disk();
        const journal = disk.open();
        for (let number = 0; number < 3 * COORDINATORS; number += 1) {
            await journal.turn(`desk-${number}`);
            for (const at of [2, 1]) {
                await voided(journal, ASKED, { epoch: `desk-${number}`, at });
                await journal.sweep(1_000);
            }
        }
        const latest = Array.from({ length: COORDINATORS }, (_, index) => ({ epoch: `desk-${2 * COORDINATORS + index}`, at: 2 }));
        expect(disk.kept.over).toEqual(latest);
    });

    it("is not forgotten over the others while it speaks", async () => {
        const disk = new Disk();
        const journal = await voided(disk.open());
        await journal.sweep(1_000);
        for (let number = 0; number < 2 * COORDINATORS; number += 1) {
            await voided(journal, ASKED, { epoch: `desk-${number}`, at: 1 });
            await journal.sweep(1_000);
        }
        expect([disk.kept.over?.length, disk.kept.over?.at(-1)]).toEqual([COORDINATORS, WANTED_BACK]);
        expect(journal.admit(ASKED, GRANTED, 0)).toBeNull();
    });
});

describe("damage", () => {
    it("shuts out what may have been known, until another coordinator speaks", async () => {
        const disk = new Disk({ ...NOTHING_KEPT, forgotten: 1_000, damaged: true });
        const journal = disk.open();
        // Whoever is met first may have granted what was lost.
        await journal.turn("A");
        for (const opened of [journal, disk.open()]) {
            expect(opened.damaged).toBe(true);
            expect(opened.admit(ASKED, GRANTED, 0)).toBeNull();
            expect(isGo(opened.admit({ ...ASKED, ends: 1_001 }, GRANTED, 0))).toBe(true);
        }
        await journal.turn("B");
        expect(isGo(journal.admit(ASKED, { epoch: "B", at: 1 }, 0))).toBe(true);
    });

    it("makes an undo of something lost another thing than an undo of nothing", async () => {
        expect((await closed("lost")).recall(ASKED, WANTED_BACK)).toMatchObject({ phase: "lost" });
        // What was known before the damage is known as well as ever.
        const disk = new Disk();
        await closed("void", disk);
        const later = new Journal({ ...disk.kept, damaged: true }, async () => undefined);
        expect(later.recall(ASKED, WANTED_BACK)).toMatchObject({ phase: "void" });
    });
});

describe("reading what survived", () => {
    const LONGEST = 300_000;
    type Stored = { entries: unknown[]; over: unknown[]; [name: string]: unknown };

    async function stored(): Promise<Stored> {
        const disk = new Disk();
        const journal = await done(disk);
        await voided(journal, { ...ASKED, step: "u" });
        await journal.sweep(1_000);
        await voided(journal, { ...ASKED, step: "t" });
        return JSON.parse(JSON.stringify(disk.kept)) as Stored;
    }

    it("gives back what was written", async () => {
        const kept = await stored();
        expect([kept.entries.length, kept.over]).toEqual([2, [WANTED_BACK]]);
        expect(readKept(kept, 5, LONGEST)).toEqual(kept);
        expect(readKept(undefined, 5, LONGEST)).toEqual(NOTHING_KEPT);
        expect(readKept(null, 5, LONGEST)).toEqual(NOTHING_KEPT);
    });

    it("knows every phase", async () => {
        const kept = await stored();
        const all = ["begun", "done", ...CLOSED].map((phase) => ({ ...(kept.entries[0] as Entry), step: phase, phase }));
        expect(readKept({ ...kept, entries: all }, 5, LONGEST)).toMatchObject({ entries: all, damaged: false });
    });

    it("takes a journal that does not say where its entries began", async () => {
        const { over: _, entries, ...kept } = await stored();
        const old = entries.map((entry) => ({ ...(entry as Entry), place: undefined, until: undefined, word: null, said: 3 }));
        const read = readKept({ ...kept, entries: old }, 5, LONGEST);
        expect([read.damaged, read.entries.length, read.over]).toEqual([false, 2, []]);
        const disk = new Disk(read);
        await disk.open().undone("s", null);
        expect(await disk.open().sweep(1_000)).toEqual(["s", "t"]);
        expect(disk.kept.over).toEqual([]);
    });

    const first = (kept: Stored, change: object): Stored => ({ ...kept, entries: [{ ...(kept.entries[0] as Entry), step: "u", ...change }, ...kept.entries] });
    it.each<[string, (kept: Stored) => unknown]>([
        ["is not a journal", () => "?"],
        ["has no entries", () => ({ forgotten: 0, epoch: "A" })],
        ["does not say what was forgotten", (kept) => ({ ...kept, forgotten: "?" })],
        ["has a place nobody can read", (kept) => ({ ...kept, over: [...kept.over, { epoch: "A" }] })],
        ["has no list of places", (kept) => ({ ...kept, over: "?" })],
        ["has an entry that is not one", (kept) => ({ ...kept, entries: [null, ...kept.entries] })],
        ["has an entry without a step", (kept) => first(kept, { step: 1 })],
        ["has an entry without a grant", (kept) => first(kept, { grant: 1 })],
        ["has an entry without a digest", (kept) => first(kept, { digest: 1 })],
        ["has an entry without an end", (kept) => first(kept, { ends: "soon" })],
        ["has an entry without a number", (kept) => first(kept, { said: 1.5 })],
        ["has an entry that may have been heard", (kept) => first(kept, { heard: "?" })],
        ["has an entry with an unknown phase", (kept) => first(kept, { phase: "?" })],
        ["has an entry with no way back", (kept) => first(kept, { inverse: [] })],
        ["has an entry whose way back is one word", (kept) => first(kept, { inverse: "back" })],
        ["has an entry whose report is one word", (kept) => first(kept, { word: "made" })],
        ["has an entry whose report is missing", (kept) => first(kept, { word: undefined })],
        ["has an entry whose report answers nothing", (kept) => first(kept, { word: { says: "made", body: 1 } })],
        ["has an entry whose report says nothing", (kept) => first(kept, { word: { to: "g", body: 1 } })],
        ["has an entry whose report has no body", (kept) => first(kept, { word: { to: "g", says: "made" } })],
        ["has an entry in no place", (kept) => first(kept, { place: { epoch: "A", at: "?" } })],
        ["has an entry in nobody's place", (kept) => first(kept, { place: { epoch: 1, at: 1 } })],
        ["has an entry whose place is one word", (kept) => first(kept, { place: "here" })],
        ["has an entry whose place is empty", (kept) => first(kept, { place: null })],
        ["has an entry that somebody may ask for until some time", (kept) => first(kept, { until: "some time" })],
    ])("counts it as damage when it %s", async (_, spoil) => {
        const read = readKept(spoil(await stored()), 5, LONGEST);
        expect([read.damaged, read.forgotten]).toEqual([true, 5 + LONGEST]);
        // Whatever could still be good is refused, and what can be read still counts.
        const journal = new Journal({ ...read, epoch: "A" }, async () => undefined);
        expect(journal.admit({ ...ASKED, step: "new", ends: 5 + LONGEST }, { epoch: "A", at: 99 }, 5)).toBeNull();
        expect(read.entries.every((entry) => ["s", "t"].includes(entry.step))).toBe(true);
    });

    it("does not forget that there was damage", async () => {
        const once = readKept("?", 5, LONGEST);
        const written = JSON.parse(JSON.stringify(after(once, { epoch: "A", forgotten: once.forgotten, put: null, drop: [] }))) as unknown;
        expect(readKept(written, 9_999, LONGEST)).toEqual({ ...once, epoch: "A" });
    });
});
