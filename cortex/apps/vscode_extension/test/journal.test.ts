import { execFileSync, spawnSync } from "node:child_process";
import { mkdtempSync, promises as fs, readdirSync, readFileSync, renameSync, rmSync, statSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Change, Entry, Phase } from "@countermand/journal";
import { NOTHING_KEPT } from "@countermand/journal";
import times from "../../../../contracts/participant/times.json";
import { thisProcess } from "../src/participant/process";
import { type Known, WindowJournal } from "../src/participant/window-journal";

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
/** Later nobody asks about anything any more. */
const LONG = times.let_go_after_ms;
const NOW = Date.now();
/** A process that has ended, and one that has not. */
const ENDED = `${spawnSync(process.execPath, ["-e", ""]).pid}-${(await thisProcess()).split("-")[1]}`;
const ALIVE = (await thisProcess()).replace(/^\d+/, String(process.ppid));

let directory: string;
beforeEach(() => { directory = path.join(mkdtempSync(path.join(tmpdir(), "cortex-journal-")), "journals"); });
afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    rmSync(path.dirname(directory), { recursive: true, force: true });
});

const entry = (step: string, phase: Phase = "done"): Entry => ({
    step, grant: "grant", digest: "digest", ends: NOW, phase, inverse: { file: "/a.ts" }, word: null, said: 0, heard: true,
});
const put = (step: string, phase?: Phase): Change => ({ epoch: "epoch", forgotten: 0, put: entry(step, phase), drop: [] });
const take = (known: Partial<Known> = {}, now = NOW) => WindowJournal.take(directory, { before: null, session: "", ...known }, NOTHING_KEPT, now);
/** The same window, as VS Code remembers it. */
const back = ({ name, holder }: WindowJournal, now = NOW) => take({ before: { name, holder } }, now);
const steps = (journal: WindowJournal) => journal.kept.entries.map(({ step }) => step);
const files = () => readdirSync(directory);

/** As if this process had held the journal, and nothing had been written in it for so long. */
function heldBy(holder: string, { name }: WindowJournal, ago = 0): { readonly name: string; readonly holder: string } {
    const since = new Date(NOW - ago);
    for (const file of files().filter((each) => each.startsWith(name))) {
        const other = path.join(directory, file.replace(/\.\d+-\w+\./, `.${holder}.`));
        renameSync(path.join(directory, file), other);
        utimesSync(other, since, since);
    }
    return { name, holder };
}

describe("the file of a window", () => {
    it("holds everything that was written, for the next time", async () => {
        const journal = await take();
        await journal.keep(put("a"));
        await journal.keep(put("b"));
        expect(steps(await back(journal))).toEqual(["a", "b"]);
    });

    it("is nobody else's to read", async () => {
        await (await take()).keep(put("a"));
        const [file = ""] = files();
        expect(statSync(path.join(directory, file)).mode & 0o777).toBe(0o600);
        expect(statSync(directory).mode & 0o777).toBe(0o700);
    });

    it("is on the disk before it takes the place of the last one", async () => {
        const order: string[] = [];
        const journal = await take();
        const open = fs.open.bind(fs), rename = fs.rename.bind(fs);
        vi.spyOn(fs, "open").mockImplementation(async (...args) => {
            const handle = await open(...args);
            const sync = handle.sync.bind(handle), close = handle.close.bind(handle);
            handle.sync = async () => { await sync(); order.push("synced"); };
            handle.close = async () => { await close(); order.push("closed"); };
            return handle;
        });
        vi.spyOn(fs, "rename").mockImplementation(async (from, to) => { await rename(from, to); order.push("in place"); });
        await journal.keep(put("a"));
        expect(order).toEqual(["synced", "closed", "in place"]);
    });

    it("is whole, wherever the process ends, and nothing unfinished stays behind", async () => {
        const journal = await take();
        await journal.keep(put("a"));
        vi.spyOn(fs, "rename").mockRejectedValueOnce(new Error("the process ended"));
        await expect(journal.keep(put("b"))).rejects.toThrow();
        expect(files()).toHaveLength(2);
        expect(steps(await take({ before: heldBy(ENDED, journal) }))).toEqual(["a"]);
        expect(files()).toHaveLength(1);
    });

    it("promises nothing it could not write, and forgets nothing either", async () => {
        const journal = await take();
        await journal.keep(put("a"));
        vi.spyOn(fs, "open").mockRejectedValueOnce(new Error("no space left on device"));
        await expect(journal.keep(put("b"))).rejects.toThrow("no space");
        expect(steps(journal)).toEqual(["a"]);
        await journal.keep(put("c"));
        expect(steps(journal)).toEqual(["a", "c"]);
    });

    it("is never shared: what one window writes, no other one erases", async () => {
        const one = await take();
        const other = await take();
        expect(one.name).not.toBe(other.name);
        await Promise.all([one.keep(put("one")), other.keep(put("other"))]);
        await one.keep(put("one more"));
        expect(steps(await back(one))).toEqual(["one", "one more"]);
        expect(steps(await back(other))).toEqual(["other"]);
    });

    it("may be missing where nothing can be written, and then it says so", async () => {
        const [one, other] = [WindowJournal.unwritten(), WindowJournal.unwritten()];
        await one.keep(put("a"));
        expect([steps(one), one.lasts, (await take()).lasts]).toEqual([["a"], false, true]);
        expect(one.name).not.toBe(other.name);
    });
});

describe("a file nobody can read", () => {
    it.each(["{ unreadable", "null", "7", "[]", ""])("counts as lost, not as empty, for as long as somebody may ask what was in it: %j", async (text) => {
        const before = await take();
        await before.keep(put("a"));
        const [file = ""] = files();
        writeFileSync(path.join(directory, file), text);
        const journal = await back(before);
        expect(journal.kept.damaged).toBe(true);
        expect(journal.kept.forgotten).toBeGreaterThan(NOW);
        await journal.keep(put("b"));
        for (const [after, lost] of [[2 * DAY, true], [LONG, true], [LONG + 1, false]] as const) {
            const later = await back(journal, NOW + after);
            expect([later.kept.damaged, steps(later)]).toEqual([lost, ["b"]]);
        }
    });

    it("is left alone if it is no journal", async () => {
        const journal = await take(), stranger = path.join(directory, "notes.json"), long = new Date(NOW - 90 * DAY);
        writeFileSync(stranger, "mine");
        utimesSync(stranger, long, long);
        expect((await take()).name).not.toBe(journal.name);
        expect(readFileSync(stranger, "utf8")).toBe("mine");
    });
});

it.runIf(process.platform === "darwin")("a process is named by its number, and by which start of the Mac gave it that number", async () => {
    const start = execFileSync("/usr/sbin/sysctl", ["-n", "kern.bootsessionuuid"], { encoding: "utf8" });
    expect(await thisProcess()).toBe(`${process.pid}-${start.slice(0, 8)}`);
});

describe("a window that comes back", () => {
    it("finds its own journal, however long it was away", async () => {
        const mine = await take();
        await mine.keep(put("mine"));
        const again = await take({ before: heldBy(ENDED, mine, 90 * DAY) });
        expect([again.name, steps(again)]).toEqual([mine.name, ["mine"]]);
        expect(files()).toEqual([`${mine.name}.${await thisProcess()}..json`]);
    });

    it("finds it at once after the Mac was started again, whoever has the number of its old process now", async () => {
        const mine = await take();
        await mine.keep(put("mine"));
        const before = heldBy(`${process.ppid}-0ld57a27`, mine);
        const alive = vi.spyOn(process, "kill");
        const again = await take({ before });
        expect([again.name, steps(again), alive.mock.calls]).toEqual([mine.name, ["mine"], []]);
    });

    // VS Code gives the extensions of a window five seconds to say goodbye.
    it.each([["waits for its old process to end", 6_000, true], ["does not wait much longer than an old process can take", 60_000, false]])("%s", async (_what, lasts, isMine) => {
        const mine = await take();
        await mine.keep(put("mine"));
        const before = heldBy(ALIVE, mine), start = Date.now();
        vi.useFakeTimers({ toFake: ["setTimeout", "Date"], now: start });
        vi.spyOn(process, "kill").mockImplementation(() => {
            if (Date.now() < start + lasts) return true;
            throw new Error("no such process");
        });
        const done = { yet: false, after: 0 };
        const again = take({ before }).finally(() => { Object.assign(done, { yet: true, after: Date.now() - start }); });
        while (!done.yet) {
            // Time passes only while somebody waits for it.
            if (vi.getTimerCount() > 0) await vi.advanceTimersByTimeAsync(100);
            await new Promise((resolve) => { setImmediate(resolve); });
        }
        // While the old process is there, both could write.
        expect([(await again).name === mine.name, done.after >= Math.min(lasts, 10_000), done.after <= 10_000]).toEqual([isMine, true, true]);
    });

    it("leaves it to a window that has taken it over meanwhile, without waiting", async () => {
        const mine = await take();
        heldBy(ALIVE, mine);
        const waiting = vi.spyOn(globalThis, "setTimeout");
        const again = await take({ before: { name: mine.name, holder: ENDED } });
        expect(again.name).not.toBe(mine.name);
        expect(again.kept.entries).toEqual([]);
        expect(waiting).not.toHaveBeenCalled();
    });

    it("keeps its name if its journal is not there, and knows whether there ever was one", async () => {
        const never = await take({ before: { name: "vscode_never", holder: "" } });
        const lost = await take({ before: { name: "vscode_lost", holder: ENDED } });
        expect([never.name, never.kept.damaged]).toEqual(["vscode_never", false]);
        expect([lost.name, lost.kept.damaged, lost.kept.forgotten > NOW]).toEqual(["vscode_lost", true, true]);
        expect([(await back(lost)).kept.damaged, (await back(lost, NOW + LONG + 1)).kept.damaged]).toEqual([true, false]);
    });
});

/** VS Code forgets everything about a window that gets a second folder, and starts its extensions anew. */
describe("a window that VS Code has forgotten", () => {
    const session = "5f0c1f9e-2f57-4a42-9d1c-6a3b4f0f7c11";

    it("is known again as long as it is open", async () => {
        const mine = await take({ session });
        await mine.keep(put("mine"));
        heldBy(ENDED, mine);
        const again = await take({ session });
        expect([again.name, steps(again)]).toEqual([mine.name, ["mine"]]);
        expect(files()).toHaveLength(1);
    });

    it("waits for its old process as well", async () => {
        const mine = await take({ session });
        heldBy(ALIVE, mine);
        let alive = 3;
        vi.spyOn(process, "kill").mockImplementation(() => {
            if (alive-- > 0) return true;
            throw new Error("no such process");
        });
        expect((await take({ session })).name).toBe(mine.name);
    });

    it("is never taken for another one", async () => {
        const [mine, nameless] = [await take({ session }), await take()];
        for (const one of [mine, nameless]) heldBy(ENDED, one);
        const names = [mine.name, nameless.name];
        for (const other of ["0b6b8f0a-7a52-4be0-8b5e-0d1c2e3f4a5b", ""]) expect(names).not.toContain((await take({ session: other })).name);
    });
});

describe("a window that is closed", () => {
    // Its tabs come back with it, and only it can close them. An undo waits for it, and somebody may ask for it again and again.
    it.each([
        ["for a minute", HOUR / 60], ["for an hour", HOUR], ["for a day", 25 * HOUR], ["for four weeks", 28 * DAY],
    ])("keeps its journal %s, whoever begins one meanwhile", async (_what, ago) => {
        const closed = await take();
        await closed.keep(put("unfinished"));
        const before = heldBy(ENDED, closed, ago);
        expect((await take()).name).not.toBe(closed.name);
        const again = await take({ before });
        expect([again.name, steps(again)]).toEqual([closed.name, ["unfinished"]]);
    });

    it("leaves it to the next new one after that, with its name, and everything in it settled", async () => {
        const gone = await take();
        const word = { to: "grant", says: "made", body: {} };
        await gone.keep(put("shown"));
        await gone.keep({ ...put("begun"), put: { ...entry("begun", "begun"), heard: false } });
        await gone.keep({ ...put("reported"), put: { ...entry("reported"), word, heard: false } });
        await gone.keep({ epoch: "epoch-7", forgotten: 7, put: { ...entry("told", "undone"), word, heard: false }, drop: [] });
        heldBy(ENDED, gone, LONG + DAY);
        const heir = await take();
        expect(heir.kept).toMatchObject({ epoch: "epoch-7", forgotten: 7, damaged: false });
        const phases = ({ kept }: WindowJournal) => kept.entries.map(({ step, phase, heard }) => [step, phase, heard]);
        // Its tabs did not come along. What nobody has heard is still to be said.
        const settled = [["shown", "left", true], ["begun", "left", true], ["reported", "left", false], ["told", "undone", false]];
        expect([heir.name, phases(heir)]).toEqual([gone.name, settled]);
        // How to take back what is left names a file, and nobody needs it any more.
        expect(heir.kept.entries.filter(({ phase }) => phase === "left").map(({ inverse }) => inverse)).toEqual([{}, {}, {}]);
        expect(phases(await back(heir))).toEqual(settled);
        expect(files()).toHaveLength(1);
    });

    it("leaves it also if another process has the number of its own since the Mac was started again", async () => {
        const gone = await take();
        heldBy("1-0ld57a27", gone, LONG + DAY);
        expect((await take()).name).toBe(gone.name);
    });

    it("leaves nothing while it is open after all", async () => {
        const open = await take();
        await open.keep(put("old"));
        const { holder } = heldBy(ALIVE, open, 90 * DAY);
        expect((await take()).name).not.toBe(open.name);
        expect(readFileSync(path.join(directory, `${open.name}.${holder}..json`), "utf8")).toContain("old");
    });

    it("leaves nothing while anybody has the number of its process, also somebody this one may not ask", async () => {
        const gone = await take();
        heldBy(ENDED, gone, LONG + DAY);
        vi.spyOn(process, "kill").mockImplementation(() => { throw Object.assign(new Error("operation not permitted"), { code: "EPERM" }); });
        expect((await take()).name).not.toBe(gone.name);
    });

    it("gives it to one window only, however many reach for it, and the oldest one first", async () => {
        // By their names it would be the other way round.
        const [older, old] = [await take({ before: { name: "vscode_z", holder: "" } }), await take({ before: { name: "vscode_a", holder: "" } })];
        await older.keep(put("older"));
        await old.keep(put("old"));
        heldBy(ENDED, old, LONG + DAY);
        heldBy(ENDED, older, LONG + 2 * DAY);
        expect((await take()).name).toBe(older.name);
        const all = await Promise.all(Array.from({ length: 8 }, () => take()));
        expect(all.filter(({ name }) => name === old.name)).toHaveLength(1);
        expect(new Set(all.map(({ name }) => name)).size).toBe(8);
        expect(all.flatMap(steps)).toEqual(["old"]);
    });
});

describe("everything that closed windows have done", () => {
    const erase = (mine = "") => WindowJournal.emptyClosed(directory, mine, NOW);
    const everything = () => files().map((file) => readFileSync(path.join(directory, file), "utf8")).join("\n");
    const place = { epoch: "epoch", at: 5 };

    it("can be erased. Each of them still finds its journal, and knows how far Cortex had come", async () => {
        const [mine, closed] = [await take(), await take()];
        await mine.keep(put("mine"));
        await closed.keep({ ...put("theirs"), put: { ...entry("theirs"), place } });
        const before = heldBy(ENDED, closed);
        await erase(mine.name);
        expect(everything()).not.toContain("theirs");
        expect(files()).toContain(`${closed.name}.${ENDED}..json`);
        const again = await take({ before });
        expect([again.name, again.kept]).toEqual([closed.name, { entries: [], forgotten: 0, epoch: "epoch", damaged: false, over: [place] }]);
        // This one is open, and looks after itself.
        expect(steps(await back(mine))).toEqual(["mine"]);
    });

    it("can be erased in part. The rest can still be undone, and is remembered no longer than before", async () => {
        const [mixed, untouched] = [await take(), await take()];
        await mixed.keep({ ...put("private"), put: { ...entry("private"), place } });
        await mixed.keep(put("ordinary"));
        await untouched.keep(put("ordinary, too"));
        const before = [heldBy(ENDED, mixed, DAY), heldBy(ENDED, untouched, DAY)];
        const written = () => files().map((file) => Math.round(statSync(path.join(directory, file)).mtimeMs));
        const then = written();
        await WindowJournal.emptyClosed(directory, "", NOW, ({ step }) => step === "private");
        expect([everything().includes("private"), written()]).toEqual([false, then]);
        for (const [index, left] of ["ordinary", "ordinary, too"].entries()) expect(steps(await take({ before: before[index] ?? null }))).toEqual([left]);
    });

    it("can be erased although nobody can read it, and nothing unfinished stays behind", async () => {
        const closed = await take();
        await closed.keep(put("theirs"));
        const before = heldBy(ENDED, closed), file = path.join(directory, `${closed.name}.${ENDED}..json`);
        writeFileSync(`${file}.new`, readFileSync(file));
        writeFileSync(file, `{ "theirs": unreadable`);
        await erase();
        expect([files(), everything().includes("theirs")]).toEqual([[path.basename(file)], false]);
        expect((await take({ before })).kept.damaged).toBe(false);
    });

    it("is erased once, however many windows do it at the same time", async () => {
        const closed = await take();
        await closed.keep(put("theirs"));
        heldBy(ENDED, closed);
        await Promise.all([erase(), erase(), erase()]);
        expect([files(), everything().includes("theirs")]).toEqual([[`${closed.name}.${ENDED}..json`], false]);
    });

    it("does not touch what a window that is open has written", async () => {
        const open = await take();
        await open.keep(put("theirs"));
        heldBy(ALIVE, open);
        await erase();
        expect(everything()).toContain("theirs");
    });

    it("is not said to be erased if it is not", async () => {
        const closed = await take();
        await closed.keep(put("theirs"));
        heldBy(ENDED, closed);
        vi.spyOn(fs, "open").mockRejectedValueOnce(new Error("no space left on device"));
        await expect(erase()).rejects.toThrow("no space");
    });

    it.each([0, 1, 2])("is erased as far as that is possible, and the rest the next time: write %d of three fails", async (which) => {
        const mine = await take(), before: Known["before"][] = [];
        for (let at = 0; at < 3; at += 1) {
            const closed = await take();
            await closed.keep(put("theirs"));
            before.push(heldBy(ENDED, closed));
        }
        const named = files(), open = fs.open.bind(fs);
        let writes = 0;
        vi.spyOn(fs, "open").mockImplementation((...args) => (writes++ === which ? Promise.reject(new Error("no space left on device")) : open(...args)));
        await expect(erase(mine.name)).rejects.toThrow("no space");
        expect([files(), everything().match(/theirs/g)]).toEqual([named, ["theirs"]]);
        await erase(mine.name);
        expect([files(), everything()]).toEqual([named, expect.not.stringContaining("theirs")]);
        for (const window of before) expect((await take({ before: window })).name).toBe(window?.name);
    });

    it("is erased also where an erasing was broken off, and nobody could give a journal back", async () => {
        const [mine, closed] = [await take(), await take()];
        await mine.keep(put("mine"));
        await closed.keep(put("theirs"));
        // Both carry the name of this process. Only one of them is a window's that is open.
        await erase(mine.name);
        expect([everything().includes("theirs"), steps(await back(mine))]).toEqual([false, ["mine"]]);
    });
});
