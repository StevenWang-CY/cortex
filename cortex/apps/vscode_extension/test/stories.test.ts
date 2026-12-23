/** The stories in `contracts/participant/editor.json`, with everything real but the editor window. */
import { mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it, vi } from "vitest";
import type { Change } from "@countermand/journal";
import { NOTHING_KEPT } from "@countermand/journal";
import contract from "../../../../contracts/participant/editor.json";
import { type Death, type Deed, type Frame, movedTo, play, type Point, type Receipt, type Stories, type Subject } from "../../../../packages/countermand/ts/test/vector-runner";
import { EditorParticipant } from "../src/participant/participant";
import { WindowJournal } from "../src/participant/window-journal";
import { Memento } from "./editor/extension";
import { newWorld } from "./editor/vscode";
import type { EditorWindow } from "./editor/window";

const FIRST = "prior.ts";
const TARGETS = ["target.ts", "other.ts"];

let folder: string;
beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: contract.wall });
    folder = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-stories-")));
    for (const name of [FIRST, ...TARGETS]) writeFileSync(path.join(folder, name), "line\n".repeat(20));
});
afterEach(() => {
    vi.useRealTimers();
    rmSync(folder, { recursive: true, force: true });
});

/** A window that can close at any point, and is opened again with the tabs it had. */
class EditorUnderTest implements Subject {
    private readonly editor: EditorWindow;
    private readonly journals: string;
    private readonly memory = new Memento();
    private readonly sent: Receipt[] = [];
    private participant: EditorParticipant | null = null;
    /** What VS Code remembers of the window. */
    private before: { readonly name: string; readonly holder: string };
    private dying: Death | null = null;
    private died = signal();

    constructor(stories: Stories, workspace: string) {
        const world = newWorld();
        world.folders = [workspace];
        this.editor = world.window;
        this.editor.opens(path.join(workspace, FIRST), 1);
        this.editor.afterwards = (what) => this.point("after", what === "close" ? "undo" : this.isTarget ? "make" : null);
        this.journals = path.join(workspace, "journals");
        this.before = { name: stories.instance, holder: "" };
    }

    /** The last thing that was shown is what Cortex was asked to show, and not the way back. */
    private get isTarget(): boolean {
        return TARGETS.some((name) => this.editor.log.at(-1)?.startsWith(`show ${name}`));
    }

    private async start(): Promise<EditorParticipant> {
        const journal = await WindowJournal.take(this.journals, { before: this.before, session: "" }, NOTHING_KEPT, Date.now());
        this.before = { name: journal.name, holder: journal.holder };
        const keep = journal.keep;
        journal.keep = (change) => this.keep(change, keep);
        return new EditorParticipant({
            journal,
            memory: this.memory,
            boot: "00000000-0000-0000-0000-00000000000e",
            send: (batch) => this.sent.push(...JSON.parse(JSON.stringify(batch.receipts)) as Receipt[]),
            trouble: () => undefined,
        });
    }

    async connect(coordinator: string): Promise<void> {
        this.participant ??= await this.start();
        await this.survive(this.participant.connected(coordinator));
    }

    async restart(coordinator: string): Promise<void> {
        this.died = signal();
        this.participant?.dispose();
        this.participant = null;
        await this.connect(coordinator);
    }

    async deliver({ type, payload }: Frame): Promise<void> {
        const { participant } = this;
        if (type === "INTERVENTION_APPLY") await this.survive(participant?.do(payload));
        else if (type === "INTERVENTION_RESTORE") await this.survive(participant?.undo(payload));
        else if (type === "FORGET_EVERYTHING") await this.survive(participant?.forget());
        else await this.survive(participant?.state(payload));
    }

    die(at: Death): void { this.dying = at; }
    wait(milliseconds: number): void { vi.setSystemTime(Date.now() + milliseconds); }
    async allow(yes: boolean): Promise<void> { await this.participant?.settings({ execution_mode: yes ? "authorized" : "suggest_only" }); }
    async consent(revision: number): Promise<void> { await this.participant?.settings({ minimum_consent_revision: revision }); }
    obstacles(count: number): void { this.editor.failures = count; }
    damage(): void { writeFileSync(this.file, "{ unreadable"); }

    person(does: Deed): void {
        if (does === "makes it their own") this.editor.types(" and more");
        if (does === "closes it") for (const name of TARGETS) this.editor.closes(name);
        if (does !== "reads it") return;
        this.editor.movesTo(12);
        this.editor.scrollsTo(9);
    }

    receipts(): readonly Receipt[] { return this.sent; }
    standing(): number { return TARGETS.filter((name) => this.editor.looks.includes(name)).length; }
    made(): number { return this.editor.log.filter((line) => TARGETS.some((name) => line.startsWith(`show ${name}`))).length; }
    untouched(): boolean { return this.editor.looks.includes(FIRST); }
    journal(): Record<string, string> {
        const { entries } = JSON.parse(readFileSync(this.file, "utf8")) as { entries: { step: string; phase: string }[] };
        return Object.fromEntries(entries.map(({ step, phase }) => [step, phase]));
    }

    private get file(): string {
        const [name = ""] = readdirSync(this.journals).filter((each) => each.endsWith(".json"));
        return path.join(this.journals, name);
    }

    /** Wait for the work, or for the death in the middle of it. */
    private async survive(work: Promise<void> | undefined): Promise<void> {
        await Promise.race([work, this.died.promise]);
    }

    private async point(when: keyof Death, point: Point | null): Promise<void> {
        if (point === null || this.dying?.[when] !== point) return;
        this.dying = null;
        // A dead process hears nothing either.
        this.participant?.dispose();
        this.died.give();
        await new Promise(() => undefined);
    }

    private async keep(change: Change, write: (change: Change) => Promise<void>): Promise<void> {
        const phase = change.put?.phase;
        const point = phase === "begun" ? "begin" : phase === "done" ? "finish" : phase ? "close" : null;
        await this.point("before", point);
        await write(change);
        await this.point("after", point);
    }
}

function signal(): { readonly promise: Promise<void>; readonly give: () => void } {
    let give = (): void => undefined;
    const promise = new Promise<void>((resolve) => { give = resolve; });
    return { promise, give };
}

describe("the stories every participant has to tell", () => {
    it.each(contract.stories.map(({ name }) => name))("%s", async (name) => {
        const stories = await movedTo(folder, contract as unknown as Stories);
        const story = stories.stories.find((one) => one.name === name);
        if (!story) throw new Error("there is no such story");
        await play(stories, story, new EditorUnderTest(stories, folder));
    });
});
