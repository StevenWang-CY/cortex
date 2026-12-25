/**
 * Where an editor window keeps its journal: a file of its own.
 *
 * VS Code has one store for all windows, and every window writes all of it back,
 * so two windows erase each other's records. A file has one writer, and it
 * survives a crash of the whole application.
 *
 * Whoever holds a journal answers for what is in it, under the journal's name.
 * The file is called after both, the name and its holder. So a journal changes
 * hands by one renaming, and of two windows that reach for the same one, the
 * file system lets one succeed.
 *
 * A closed window has its tabs back when it is opened again, and only that window
 * can close them. So its journal waits for it, for as long as somebody may ask. If
 * everything is to be forgotten, a window that is open empties those as well.
 */
import { randomUUID } from "node:crypto";
import { promises as fs } from "node:fs";
import path from "node:path";
import { after, type Change, CLOSED, type Entry, type Kept, NOTHING_KEPT, readKept } from "@countermand/journal";
import { LONGEST_PERMISSION_MS } from "@shared/wire/manifest";
import { LET_GO_AFTER_MS } from "@shared/wire/receipts";
import { isAlive, thisProcess } from "./process";

/** So long an old process may take to end after a new one has begun. VS Code gives it five seconds to say goodbye. */
const LEAVING_MS = 10_000;

/** "name.process.session.json" */
const FORM = /^(.+)\.(\d+-\w+)\.([\w-]*)\.json$/;

/** What a window knows about itself when it starts. */
export interface Known {
    /**
     * The name it had the last time, and the process that kept its journal, or
     * none if it had no file yet. Null if VS Code remembers nothing of this window.
     */
    readonly before: { readonly name: string; readonly holder: string } | null;
    /** Names the window for as long as it is open, whatever VS Code forgets. Empty if there is no such name. */
    readonly session: string;
}

/** Which entries are meant. Null is all of them. */
type Which = ((entry: Entry) => boolean) | null;

interface Found {
    readonly name: string;
    /** The process that has it, and in which window that was. */
    readonly holder: string;
    readonly session: string;
    readonly file: string;
    /** When something was last written in it. Everything in it is at least as old. */
    readonly since: number;
}

export class WindowJournal {
    private constructor(
        readonly name: string,
        readonly holder: string,
        /** Null for a window that cannot write anything down. */
        private readonly file: string | null,
        public kept: Kept,
        /** When part of the journal was found to be unreadable, if it ever was. */
        private readonly lost: number | null,
    ) {}

    /**
     * Take the journal this window is to keep: the one it kept before, or one
     * that nobody will come back for, or a new one.
     *
     * `first` is what a window begins with that has a name, but no file yet.
     */
    static async take(directory: string, { before, session }: Known, first: Kept, now: number): Promise<WindowJournal> {
        await fs.mkdir(directory, { recursive: true, mode: 0o700 });
        const all = await found(directory);
        // VS Code forgets a window that gets a second folder. It is the same one, with the same tabs.
        const own = all.find((one) => (before ? one.name === before.name : session !== "" && one.session === session));
        if (own) {
            // Our last process may still be ending. If anybody else has it, it was handed on.
            const ours = !before || own.holder === before.holder;
            const free = ours ? await hasLeft(own.holder) : !await isAlive(own.holder);
            const taken = free ? await WindowJournal.claim(own, session, now) : null;
            if (taken) return taken;
        } else if (before) {
            // A journal that should be here and is not has lost everything, like one that nobody can read.
            return WindowJournal.begin(directory, before.name, session, before.holder ? readKept({}, now, LONGEST_PERMISSION_MS) : first, now);
        }
        for (const other of all) {
            if (now - other.since <= LET_GO_AFTER_MS || await isAlive(other.holder)) continue;
            const taken = await WindowJournal.claim(other, session, now);
            if (!taken) continue;
            await taken.leaveAll();
            return taken;
        }
        return WindowJournal.begin(directory, newName(), session, first, now);
    }

    /**
     * Empty the journals of all windows that are closed, or take out of them those entries of
     * `which` this is true. If one of them cannot be written, the others are emptied all the same,
     * and this fails. `mine` is the name of the window that asks.
     */
    static async emptyClosed(directory: string, mine: string, now: number, which: Which = null): Promise<void> {
        const holder = await thisProcess(), failed: unknown[] = [];
        for (const one of await found(directory)) {
            // Another one that this process has is left over from an emptying that failed.
            const isOpen = one.holder === holder ? one.name === mine : await isAlive(one.holder);
            if (!isOpen) await WindowJournal.empty(one, now, which).catch((error: unknown) => { failed.push(error); });
        }
        if (failed.length > 0) throw failed[0];
    }

    /** For a window that cannot write anything down, for example because the disk is full. */
    static unwritten(): WindowJournal {
        return new WindowJournal(newName(), "", null, NOTHING_KEPT, null);
    }

    /** Whether it is still there after a restart. If not, nothing may be done here that would have to be undone. */
    get lasts(): boolean {
        return this.file !== null;
    }

    /** Write down one change. If this fails, nothing was changed. */
    keep = (change: Change): Promise<void> => this.write(after(this.kept, change));

    private static async begin(directory: string, name: string, session: string, first: Kept, now: number): Promise<WindowJournal> {
        const holder = await thisProcess();
        const journal = new WindowJournal(name, holder, fileOf(directory, name, holder, session), first, first.damaged ? now : null);
        await journal.write(first);
        return journal;
    }

    /** Null if another window was faster. */
    private static async claim({ name, file }: Found, session: string, now: number): Promise<WindowJournal | null> {
        const holder = await thisProcess(), mine = fileOf(path.dirname(file), name, holder, session);
        try {
            await fs.rename(file, mine);
        } catch {
            return null;
        }
        await fs.rm(unfinished(file), { force: true });
        const raw = parsed(await fs.readFile(mine, "utf8"));
        const kept = readKept(raw, now, LONGEST_PERMISSION_MS);
        const lost = kept.damaged ? Number(raw.lost ?? now) : null;
        // What was lost no longer matters once nobody can ask about it.
        const over = lost !== null && now - lost > LET_GO_AFTER_MS;
        return new WindowJournal(name, holder, mine, over ? { ...kept, damaged: false } : kept, over ? null : lost);
    }

    /**
     * The file stays: a window that comes back and finds none takes itself for one that has
     * lost its memory. And it still says how far Cortex had come, so nothing that was asked for
     * before is done after this.
     */
    private static async empty(one: Found, now: number, which: Which): Promise<void> {
        const journal = await WindowJournal.claim(one, one.session, now);
        // If another window was faster, it does the same.
        if (!journal?.file) return;
        try {
            const { epoch, forgotten, entries } = journal.kept;
            const steps = entries.filter(which ?? (() => true)).map(({ step }) => step);
            const left = after(journal.kept, { epoch, forgotten, put: null, drop: steps });
            await journal.write(which === null ? { ...left, damaged: false } : left);
            // What is left is no younger than it was.
            if (which !== null) await fs.utimes(journal.file, one.since / 1_000, one.since / 1_000);
        } finally {
            // Its window looks for it under the name of the process that had it.
            await fs.rename(journal.file, one.file);
        }
    }

    /** The tabs of another window did not come along, so whatever that window has left open stays, and nobody has to know how to take it back. */
    private leaveAll(): Promise<void> {
        const entries = this.kept.entries.map((entry): Entry =>
            (CLOSED.has(entry.phase) ? entry : { ...entry, phase: "left", inverse: {}, heard: entry.heard || entry.word === null }));
        return this.write({ ...this.kept, entries });
    }

    private async write(kept: Kept): Promise<void> {
        if (this.file !== null) {
            const fresh = unfinished(this.file);
            const handle = await fs.open(fresh, "w", 0o600);
            try {
                await handle.writeFile(JSON.stringify({ ...kept, lost: this.lost }));
                await handle.sync();
            } finally {
                await handle.close();
            }
            await fs.rename(fresh, this.file);
        }
        this.kept = kept;
    }
}

function newName(): string {
    return `vscode_${randomUUID()}`;
}

function fileOf(directory: string, name: string, holder: string, session: string): string {
    return path.join(directory, `${name}.${holder}.${session}.json`);
}

function unfinished(file: string): string {
    return `${file}.new`;
}

/** All journals there are, the one that was left alone for longest first. */
async function found(directory: string): Promise<Found[]> {
    const all = [];
    for (const entry of await fs.readdir(directory)) {
        const [, name, holder, session] = FORM.exec(entry) ?? [];
        if (name === undefined || holder === undefined || session === undefined) continue;
        const file = path.join(directory, entry);
        all.push({ name, holder, session, file, since: await writtenAt(file) });
    }
    return all.sort((one, other) => one.since - other.since);
}

async function writtenAt(file: string): Promise<number> {
    try {
        return (await fs.stat(file)).mtimeMs;
    } catch {
        // It has just been taken by somebody else.
        return Number.POSITIVE_INFINITY;
    }
}

/** A file that nobody can read is a journal that lost everything, not a new one. */
function parsed(text: string): { readonly lost?: unknown } {
    try {
        return (JSON.parse(text) ?? {}) as { readonly lost?: unknown };
    } catch {
        return {};
    }
}

async function hasLeft(holder: string): Promise<boolean> {
    if (holder === await thisProcess()) return true;
    for (let waited = 0; waited < LEAVING_MS; waited += 100) {
        if (!await isAlive(holder)) return true;
        await new Promise((resolve) => { setTimeout(resolve, 100); });
    }
    return false;
}
