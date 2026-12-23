/**
 * Plays the stories in `contracts/participant` against one surface.
 *
 * The surface provides a `Subject`: its own participant, effects and store, with
 * the connection, the clock, the person and the moment of death in the hands of
 * the story. This module knows the moves and what to compare; it uses no test
 * framework, so every surface can run it with its own.
 */
import { sha256Hex } from "@shared/wire/manifest";

export interface Frame {
    readonly type: string;
    readonly payload: { readonly [name: string]: unknown };
}

/** The parts of a receipt that a story looks at. */
export interface Receipt {
    readonly receipt_id: string;
    readonly idempotency_key: string;
    readonly intervention_id: string;
    readonly authorization_id: string;
    readonly manifest_sha256: string;
    readonly action_id: string;
    readonly phase: string;
    readonly status: string;
    readonly inverse_payload_json: string;
    readonly verification_detail: string;
}

/**
 * Where a process can die: at the write before the change, at the change itself,
 * at the write of its outcome, at taking it back, and at the write of that.
 */
export type Point = "begin" | "make" | "finish" | "undo" | "close";
export type Death = { readonly before?: Point; readonly after?: Point };
export type Deed = "reads it" | "makes it their own" | "closes it";

/** One surface under test. */
export interface Subject {
    /** This coordinator says hello. */
    connect(coordinator: string): Promise<void>;
    /** The process starts again from what survived, and this coordinator says hello. */
    restart(coordinator: string): Promise<void>;
    /** A message arrives. Resolves once it is dealt with, or the process has died over it. */
    deliver(frame: Frame): Promise<void>;
    /** Let the process die at this point of what comes next. */
    die(at: Death): void;
    /** Move the wall clock, forward or back. */
    wait(milliseconds: number): void;
    allow(yes: boolean): void | Promise<void>;
    /** The oldest consent whose permissions still count. */
    consent(revision: number): void | Promise<void>;
    /** Let the next undos fail. */
    obstacles(count: number): void;
    /** Make what is stored unreadable. */
    damage(): void | Promise<void>;
    /** The person does this to everything Cortex put there. */
    person(does: Deed): void | Promise<void>;
    /** Everything that was ever sent, oldest first. */
    receipts(): readonly Receipt[];
    /** How many changes a person would find right now. */
    standing(): number;
    /** How many changes were ever made. */
    made(): number;
    /** Whether what was there before Cortex came is still there. */
    untouched(): boolean;
    /** The phase of every step in the journal. */
    journal(): Readonly<Record<string, string>>;
}

type Line = { readonly [field: string]: unknown };

interface Expected {
    readonly says: readonly Line[];
    readonly standing: number;
    readonly made: number;
    readonly journal?: Readonly<Record<string, string>>;
    readonly entries?: number;
    readonly untouched?: boolean;
}

interface Move {
    readonly deliver?: string;
    readonly connect?: string;
    readonly restart?: string;
    readonly die?: Death;
    readonly wait?: number;
    readonly allow?: boolean;
    readonly consent?: number;
    readonly obstacles?: number;
    readonly damage?: boolean;
    readonly person?: Deed;
    readonly confirm?: "latest" | "earlier" | "somebody else's";
    readonly expect?: Expected;
}

export interface Story {
    readonly name: string;
    readonly why: string;
    readonly moves: readonly Move[];
}

export interface Stories {
    readonly surface: "browser" | "editor";
    /** The name under which the surface has to answer. */
    readonly instance: string;
    /** Every file in the stories is in this folder. See `movedTo`. */
    readonly workspace: string;
    /** What the wall clock says when a story begins. */
    readonly wall: number;
    readonly coordinators: Readonly<Record<string, string>>;
    readonly frames: Readonly<Record<string, Frame>>;
    /** A manifest with one step of every kind the daemon can ask for. */
    readonly everything: unknown;
    /** What a report says, and what of it stands in the receipt. */
    readonly texts: readonly { readonly said: string; readonly written: string }[];
    /** What can be searched for, and what cannot. */
    readonly searches: readonly { readonly words: string; readonly good: boolean }[];
    readonly stories: readonly Story[];
}

/** Tell one story. Throws at the first thing that is not as it should be. */
export async function play(stories: Stories, story: Story, subject: Subject): Promise<void> {
    const book = new Book();
    const coordinator = (name: string): string => need(stories.coordinators[name], `coordinator ${name}`);
    await subject.connect(coordinator("A"));
    for (const [index, move] of story.moves.entries()) {
        try {
            if (move.deliver !== undefined) await subject.deliver(need(stories.frames[move.deliver], move.deliver));
            if (move.connect !== undefined) await subject.connect(coordinator(move.connect));
            if (move.restart !== undefined) await subject.restart(coordinator(move.restart));
            if (move.die !== undefined) subject.die(move.die);
            if (move.wait !== undefined) subject.wait(move.wait);
            if (move.allow !== undefined) await subject.allow(move.allow);
            if (move.consent !== undefined) await subject.consent(move.consent);
            if (move.obstacles !== undefined) subject.obstacles(move.obstacles);
            if (move.damage !== undefined) await subject.damage();
            if (move.person !== undefined) await subject.person(move.person);
            if (move.confirm !== undefined) await subject.deliver(answer(subject.receipts(), move.confirm));
            if (move.expect !== undefined) book.compare(subject, move.expect);
        } catch (error) {
            const what = error instanceof Error ? error.message : String(error);
            throw new Error(`move ${index + 1}, ${JSON.stringify(move)}: ${what}`, { cause: error });
        }
    }
}

/** What was said so far, and in which words. */
class Book {
    private readonly words = new Map<string, string>();
    private seen = 0;

    compare(subject: Subject, expected: Expected): void {
        const receipts = subject.receipts();
        const fresh = receipts.slice(this.seen);
        this.seen = receipts.length;
        same(fresh.map((receipt) => this.brief(receipt)).length, expected.says.length, "number of reports");
        fresh.forEach((receipt, index) => { this.read(receipt, need(expected.says[index], "report")); });
        same(subject.standing(), expected.standing, "changes that stand");
        same(subject.made(), expected.made, "changes that were made");
        const journal = subject.journal();
        for (const [step, phase] of Object.entries(expected.journal ?? {})) same(journal[step], phase, step);
        if (expected.entries !== undefined) same(Object.keys(journal).length, expected.entries, "entries in the journal");
        if (expected.untouched !== undefined) same(subject.untouched(), expected.untouched, "untouched");
    }

    private brief({ phase, status }: Receipt): string {
        return `${phase} ${status}`;
    }

    private read(receipt: Receipt, line: Line): void {
        const words = JSON.stringify(receipt);
        const before = this.words.get(receipt.idempotency_key);
        if (before !== undefined) same(words, before, "one number has one content");
        same(before !== undefined, line.again === true, "said before");
        if (before !== undefined) return;
        this.words.set(receipt.idempotency_key, words);

        const inverse = JSON.parse(receipt.inverse_payload_json) as Line;
        const told = Object.keys(inverse).filter((key) => key !== "noEffect" && key !== "cortexEffectMayExist");
        same(told, [], "how to undo it stays with the participant");
        const said: Line = { ...receipt, inverse };
        for (const [field, value] of Object.entries(line)) same(said[field], value, field);
    }
}

/** The message with which the daemon confirms a report, or one that has nothing to do with it. */
function answer(receipts: readonly Receipt[], which: "latest" | "earlier" | "somebody else's"): Frame {
    const told = [...new Map(receipts.map((receipt) => [receipt.receipt_id, receipt])).values()];
    const latest = need(told.at(-1), "report to confirm");
    const receipt = which === "earlier" ? need(told.at(-2), "earlier report")
        : which === "latest" ? latest : { ...latest, receipt_id: "rcpt_other", authorization_id: "grant-other", action_id: "other" };
    return {
        type: "INTERVENTION_TRANSACTION_STATE",
        payload: {
            intervention_id: receipt.intervention_id,
            authorization_id: receipt.authorization_id,
            manifest_sha256: receipt.manifest_sha256,
            state: receipt.status === "failed" ? "restore_failed" : receipt.phase === "apply" ? "applied" : "restored",
            receipt_results: [{
                receipt_id: receipt.receipt_id, action_id: receipt.action_id, status: receipt.status, detail: receipt.verification_detail,
            }],
        },
    };
}

/**
 * The same stories with their files in another folder, for a surface that looks
 * at real ones. The digests are made anew, except where a story wants them wrong.
 */
export async function movedTo(folder: string, stories: Stories): Promise<Stories> {
    let text = JSON.stringify(stories).replaceAll(stories.workspace, folder);
    for (const { payload } of Object.values(stories.frames)) {
        const manifest = payload.manifest as { canonical_json: string; manifest_sha256: string } | undefined;
        if (!manifest || await sha256Hex(manifest.canonical_json) !== manifest.manifest_sha256) continue;
        const moved = await sha256Hex(manifest.canonical_json.replaceAll(stories.workspace, folder));
        text = text.replaceAll(manifest.manifest_sha256, moved);
    }
    return JSON.parse(text) as Stories;
}

function same(have: unknown, want: unknown, what: string): void {
    const [left, right] = [JSON.stringify(have), JSON.stringify(want)];
    if (left !== right) throw new Error(`${what}: ${left} instead of ${right}`);
}

function need<T>(value: T | undefined, what: string): T {
    if (value === undefined) throw new Error(`there is no ${what}`);
    return value;
}
