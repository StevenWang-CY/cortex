/**
 * What this window does because somebody agreed to it: `countermand`, joined to
 * the connection, to the editor and to a journal on the disk.
 */
import { randomUUID } from "node:crypto";
import { performance } from "node:perf_hooks";
import * as vscode from "vscode";
import { type Entry, type Inverse, Journal } from "@countermand/journal";
import { type Do, type Moment, Participant, type Refused } from "@countermand/participant";
import type { InterventionReceiptBatch, ManifestAction } from "@shared/generated/cortex_schemas";
import type { Payload } from "@shared/wire/envelope";
import { type Span, wasAgreedIn } from "@shared/wire/forget";
import type { Self } from "@shared/wire/manifest";
import { batchOf, confirmed, readDo, readUndo, released, turnedDown, wordReceipt } from "@shared/wire/receipts";
import { Allowed } from "./allowed";
import { editorEffects, isClosed, isPartOf } from "./effects";
import type { WindowJournal } from "./window-journal";

interface Ports {
    readonly journal: WindowJournal;
    /** Where all windows remember what Cortex allows. */
    readonly memory: vscode.Memento;
    /** Names this run of the extension. */
    readonly boot: string;
    /** May get lost. The journal repeats it until it is heard. */
    readonly send: (batch: InterventionReceiptBatch) => void;
    /** For the log. Nothing was promised, and Cortex will ask again. */
    readonly trouble: (what: string) => void;
}

export class EditorParticipant implements vscode.Disposable {
    private readonly self: Self;
    private readonly journal: Journal;
    private readonly allowed: Allowed;
    private readonly participant: Participant<ManifestAction>;
    private readonly listening: readonly vscode.Disposable[];
    /** Names the Cortex process that speaks. */
    private epoch = "";
    /** Checking a command takes a moment. Meanwhile the next one must not overtake it. */
    private queue: Promise<void> = Promise.resolve();

    constructor(private readonly ports: Ports) {
        const trouble = (error: unknown): void => ports.trouble(String(error));
        this.self = { executor: "editor", boot: ports.boot, instance: ports.journal.name };
        this.journal = new Journal(ports.journal.kept, ports.journal.keep);
        this.allowed = new Allowed(ports.memory);
        this.participant = new Participant(this.journal, editorEffects(trouble), {
            clock: now,
            gate: (command) => this.gate(command),
            word: (report) => wordReceipt(report, this.self, now, randomUUID),
            send: (body) => ports.send(batchOf(body)),
            trouble,
        });
        this.listening = [
            vscode.window.tabGroups.onDidChangeTabs(() => void this.lookAround()),
            // Of a group that is closed as a whole, VS Code says no more than that.
            vscode.window.tabGroups.onDidChangeTabGroups(() => void this.lookAround()),
            vscode.workspace.onWillRenameFiles(({ files }) => void this.renamed(files.map(({ oldUri }) => oldUri.fsPath))),
        ];
        // Not every tab comes back with its window.
        void this.lookAround();
    }

    dispose(): void {
        for (const one of this.listening) one.dispose();
    }

    // -- what Cortex says --------------------------------------------------------

    /** Cortex can hear us, and `epoch` names its process. */
    connected(epoch: string): Promise<void> {
        this.epoch = epoch;
        return this.inTurn("greeting", () => this.participant.connected(epoch));
    }

    /** Whether Cortex may change anything here, and since when the consent to it counts. */
    settings(payload: Payload): Promise<void> {
        return this.allowed.say(payload, this.epoch).catch((error: unknown) => this.ports.trouble(`settings: ${String(error)}`));
    }

    do(payload: Payload): Promise<void> {
        return this.inTurn("command to do", async () => this.participant.do(await readDo(payload, this.self)));
    }

    undo(payload: Payload): Promise<void> {
        return this.inTurn("command to undo", () => this.participant.undo(readUndo(payload, this.self)));
    }

    /** What became of a change, as Cortex has it. It confirms our reports, and says what is kept for good. */
    state(payload: Payload): Promise<void> {
        return this.inTurn("state", async () => {
            await this.participant.heard(confirmed(payload, this.journal.all()));
            await this.participant.release(released(payload, this.journal.all()));
        });
    }

    /** Cortex does not take these reports. If it never will, repeating them is of no use. */
    rejected(payload: Payload): Promise<void> {
        return this.inTurn("rejection", () => this.participant.heard(turnedDown(payload, this.journal.all())));
    }

    /** Erase what this window remembers of every change, or of those of some days. Whatever stands stays. It fails if it cannot be erased. */
    forget(days: readonly Span[] | null = null): Promise<void> {
        const which = days === null ? undefined : wasAgreedIn(days, Date.now());
        const erased = this.queue.then(() => this.participant.forget(which));
        this.queue = erased.catch(() => undefined);
        return erased;
    }

    // -- what the person does ----------------------------------------------------

    /**
     * A file the person has closed is gone, and that is written down as it
     * happens. If they open it again later, it is theirs, and no undo is about it.
     */
    private lookAround(): Promise<void> {
        return this.over("closed file", isClosed, (step) => this.journal.undone(step, null));
    }

    /** A file the person gives another name is theirs. VS Code says so before its tab changes. */
    private renamed(places: readonly string[]): Promise<void> {
        return this.over("renamed file", (inverse) => places.some((place) => isPartOf(inverse, place)), (step) => this.journal.leave(step, null));
    }

    /** What stands and is over now. It is decided at once, and written down in turn: what waits before it may have ended some of it as well. */
    private over(what: string, isOver: (inverse: Inverse) => boolean, end: (step: string) => Promise<Entry>): Promise<void> {
        const steps = this.journal.all().filter(({ phase, inverse }) => phase === "done" && isOver(inverse)).map(({ step }) => step);
        return this.inTurn(what, async () => {
            for (const step of steps) if (this.journal.get(step)?.phase === "done") await end(step);
        });
    }

    // -- the parts ---------------------------------------------------------------

    private gate({ revision }: Do<ManifestAction>): Refused | null {
        if (this.ports.journal.lasts) return this.allowed.refusal(revision);
        return { kind: "refused", code: "cannot_remember", detail: "VS Code could not write down how to undo it" };
    }

    /** A message that is not exactly what it should be, or not for this window, gets no answer. */
    private inTurn(what: string, work: () => Promise<void>): Promise<void> {
        this.queue = this.queue.then(work).catch((error: unknown) => this.ports.trouble(`${what}: ${String(error)}`));
        return this.queue;
    }
}

function now(): Moment {
    return { wall: Date.now(), mono: Math.round(performance.now() * 1_000_000) };
}
