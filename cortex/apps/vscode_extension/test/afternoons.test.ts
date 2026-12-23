/**
 * Random afternoons: Cortex shows files, a person does what people do in an
 * editor, the window reloads, time passes, and undos come whenever they come.
 * Whatever happens, what is the person's stays, what is Cortex's goes when they
 * ask for that, and the answer says what happened.
 *
 *     AFTERNOONS=20000 npx vitest run --project code test/afternoons.test.ts
 */
import { mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterAll, beforeAll, expect, it, vi } from "vitest";
import { after, type Change, type Kept, NOTHING_KEPT } from "@countermand/journal";
import type { ActionReceipt } from "@shared/generated/cortex_schemas";
import { EditorParticipant } from "../src/participant/participant";
import type { WindowJournal } from "../src/participant/window-journal";
import { resume } from "./editor/acts";
import { commandsIn, DAEMON, type Suggested, suggested, WALL, WINDOW } from "./editor/commands";
import { Memento } from "./editor/extension";
import { newWorld } from "./editor/vscode";
import type { EditorWindow } from "./editor/window";

const AFTERNOONS = Number(process.env.AFTERNOONS ?? 400);
const NAMES = ["a.ts", "b.ts", "c.ts"];
const SECOND = 1_000, MINUTE = 60 * SECOND, DAY = 86_400_000;

let folder: string;
let command: Awaited<ReturnType<typeof commandsIn>>;
beforeAll(async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: WALL });
    folder = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-afternoons-")));
    command = await commandsIn(folder);
});
afterAll(() => {
    vi.useRealTimers();
    rmSync(folder, { recursive: true, force: true });
});

interface Shown extends Suggested {
    readonly name: string;
    readonly at: number;
    /** Which of the tabs that this file has had is the one Cortex opened. Null if the person had it open. */
    readonly tab: number | null;
    asked: number;
}

class Afternoon {
    private readonly editor: EditorWindow;
    /** For whoever has to find out what went wrong. */
    private readonly story: string[] = [];
    private readonly receipts: ActionReceipt[] = [];
    private readonly memory = new Memento();
    private readonly shown: Shown[] = [];
    /** How often each file was opened while it had no tab, and which of them the person has opened, or written, since. */
    private readonly tabs = new Map(NAMES.map((name) => [name, 0]));
    private readonly theirs = new Set<string>();
    private kept: Kept = NOTHING_KEPT;
    private participant: EditorParticipant;

    constructor(private readonly random: (below: number) => number) {
        vi.setSystemTime(WALL);
        for (const name of NAMES) writeFileSync(path.join(folder, name), "line\n".repeat(99));
        const world = newWorld();
        world.folders = [folder];
        this.editor = world.window;
        this.participant = this.start();
    }

    async passes(): Promise<void> {
        await this.participant.connected(DAEMON);
        for (let step = this.random(4); step >= 0; step -= 1) this.person();
        for (let step = 4 + this.random(12); step >= 0; step -= 1) {
            const what = this.random(20);
            if (what < 3) await this.cortexShows();
            else if (what < 6) await this.cortexTakesBack();
            else if (what < 8) await this.reloads();
            else if (what < 10) this.waits();
            else this.person();
        }
        await this.cortexTakesBack();
        this.participant.dispose();
    }

    // -- the parts ---------------------------------------------------------------

    /** The journal is only in memory here. Its file has tests of its own. */
    private start(): EditorParticipant {
        const journal = { name: WINDOW, lasts: true, kept: this.kept, keep: (change: Change) => { this.kept = after(this.kept, change); return Promise.resolve(); } };
        return new EditorParticipant({
            journal: journal as unknown as WindowJournal, memory: this.memory as never, boot: "00000000-0000-0000-0000-00000000000e",
            send: (batch) => this.receipts.push(...batch.receipts),
            trouble: (what) => { throw new Error(what); },
        });
    }

    private pick<T>(from: readonly T[]): T {
        return from[this.random(from.length)] as T;
    }

    private tell(what: string): void {
        this.story.push(`${what}: ${this.editor.looks}`);
    }

    private count(name: string): number {
        return this.editor.looks.split(name).length - 1;
    }

    /** Whether one can see that somebody uses it: it is pinned, open twice, or has something in it that is not saved. */
    private isInUse(name: string): boolean {
        type Tab = { readonly label: string; readonly isPinned: boolean; readonly isDirty: boolean };
        const tabs = (this.editor.tabGroups.all as readonly { readonly tabs: readonly Tab[] }[]).flatMap((group) => group.tabs).filter(({ label }) => label === name);
        return tabs.length > 1 || tabs.some(({ isPinned, isDirty }) => isPinned || isDirty);
    }

    /** Whoever opens a file that has no tab has opened a new one. */
    private opening(name: string, whose: "the person's" | "Cortex's"): void {
        if (this.count(name) > 0) return;
        this.tabs.set(name, (this.tabs.get(name) ?? 0) + 1);
        if (whose === "Cortex's") this.theirs.delete(name);
        else this.theirs.add(name);
    }

    // -- what happens --------------------------------------------------------------

    private person(): void {
        const name = this.pick(NAMES), line = 1 + this.random(99), file = path.join(folder, name);
        const front = NAMES.find((one) => this.editor.looks.includes(`[${one}`));
        const moves: readonly (readonly [what: string, does: () => void])[] = [
            ...Array.from({ length: 4 }, () => [`opens ${name}`, () => { this.opening(name, "the person's"); this.editor.opens(file, line); }] as const),
            [`opens ${name} beside`, () => { this.opening(name, "the person's"); this.editor.opens(file, line, { beside: true }); }],
            ["moves on", () => { this.editor.movesTo(line); }],
            ["types", () => { this.editor.types("x"); }],
            ["types and saves", () => { this.editor.types("x"); this.editor.saves(); if (front) this.theirs.add(front); }],
            ["pins", () => { this.editor.pins(); }],
            ["drags the tab aside", () => { this.editor.drags(); }],
            ["closes the group", () => { this.editor.closesGroup(); }],
            [`closes ${name}`, () => { this.editor.closes(name); }],
        ];
        const [what, does] = this.pick(moves);
        does();
        this.tell(`the person ${what}`);
    }

    private waits(): void {
        const milliseconds = this.pick([SECOND, 20 * SECOND, 3_600 * SECOND, DAY]);
        vi.setSystemTime(Date.now() + milliseconds);
        this.tell(`${milliseconds / SECOND} seconds pass`);
    }

    private async reloads(): Promise<void> {
        // The old process has seconds to finish what it is doing.
        await this.participant.state({});
        this.participant.dispose();
        // Not every tab comes back.
        if (this.random(3) === 0) this.editor.closes(this.pick(NAMES));
        this.participant = this.start();
        this.tell("the window is back");
        if (this.random(2) === 0) this.person();
        await this.participant.connected(DAEMON);
    }

    private async cortexShows(): Promise<void> {
        const name = this.pick(NAMES), isNew = this.count(name) === 0;
        const suggestion = await suggested(this.shown.length, resume(path.join(folder, name), 1 + this.random(99)), command);
        this.opening(name, "Cortex's");
        await this.participant.do(suggestion.do);
        this.shown.push({ ...suggestion, name, at: Date.now(), tab: isNew ? this.tabs.get(name) ?? 0 : null, asked: 0 });
        this.tell(`Cortex shows ${name}, number ${this.shown.length - 1}`);
        expect(this.count(name), this.story.join("\n")).toBeGreaterThan(0);
    }

    private async cortexTakesBack(): Promise<void> {
        // After a week it no longer asks.
        const open = this.shown.filter(({ at }) => Date.now() - at < 7 * DAY);
        if (open.length === 0) return;
        const one = this.pick(open), { name, tab } = one, asked = this.random(4) > 0;
        // It may have taken long until it arrived.
        const at = Math.max(one.at, Date.now() - this.pick([0, 0, 9 * MINUTE, 11 * MINUTE]));
        const isHeeded = asked && Date.now() - at < 10 * MINUTE;
        const isInSight = [`[${name}`, `(${name}`].some((front) => this.editor.looks.includes(front));
        const isNews = Date.now() - one.at < 10 * SECOND;
        const before = this.editor.looks, counts = NAMES.map((each) => this.count(each));
        const isCortexs = tab !== null && tab === this.tabs.get(name) && this.count(name) > 0 && !this.theirs.has(name) && !this.isInUse(name);
        const isFirst = one.asked === 0;
        one.asked += 1;
        await this.participant.undo(one.undo(`undo-${this.shown.indexOf(one)}-${one.asked}`, asked, at));
        const answer = this.receipts.at(-1)?.disposition;
        this.tell(`undo${asked ? "" : ", unasked,"}${isHeeded || !asked ? "" : ", long ago,"} of number ${this.shown.indexOf(one)} is answered with '${String(answer)}'`);
        const said = this.story.join("\n");
        if (answer === "undone" && tab !== null) {
            expect([isCortexs, this.count(name)], said).toEqual([true, 0]);
            counts[NAMES.indexOf(name)] = 0;
        } else {
            expect(["undone", "gone", "left", "nothing"], said).toContain(answer);
            if (answer !== "undone") expect(this.editor.looks, said).toBe(before);
        }
        // No other tab was touched, and nothing that somebody has written.
        expect(NAMES.map((each) => this.count(each)), said).toEqual(counts);
        // Whoever has just asked is heeded. Otherwise only what nobody can see goes, or what has only just come.
        if (isHeeded || !isInSight) {
            if (isFirst && isCortexs) expect(answer, said).toBe("undone");
        } else if (!isNews) {
            expect(answer, said).not.toBe("undone");
        }
    }
}

/** The same numbers for the same seed, on every Mac. */
function numbersFrom(seed: number): (below: number) => number {
    let state = seed;
    return (below) => {
        state = (state + 0x6d2b79f5) | 0;
        let mixed = Math.imul(state ^ (state >>> 15), 1 | state);
        mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
        return ((mixed ^ (mixed >>> 14)) >>> 0) % below;
    };
}

it(`what is the person's stays, and what Cortex says is true, in ${AFTERNOONS} random afternoons`, async () => {
    for (let seed = 1; seed <= AFTERNOONS; seed += 1) await new Afternoon(numbersFrom(seed)).passes();
}, 600_000);
