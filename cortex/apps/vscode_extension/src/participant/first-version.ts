/**
 * The journal of the first version: one row in VS Code's own store, for all
 * windows together. It does not say which window made which change, so each
 * window takes a copy when it begins a journal. Commands are addressed to one
 * window, so a copy in the wrong place is never asked for, and in any place it
 * still refuses a command that comes again.
 */
import { type Entry, type Inverse, type Kept, type Phase, readKept } from "@countermand/journal";
import { fieldsOf, isObject, type Payload } from "@shared/wire/envelope";
import { isIn, type Span } from "@shared/wire/forget";
import { LONGEST_PERMISSION_MS } from "@shared/wire/manifest";
import { LET_GO_AFTER_MS, stepOf } from "@shared/wire/receipts";

/** Where the row was kept. */
export const FIRST_ROW = "cortex.interventionTransactionJournal.v1";
/** Where the first version kept a window's name. */
export const FIRST_NAME = "cortex.clientInstanceId.v1";

const PHASES: Readonly<Record<string, Phase>> = { applying: "begun", applied: "done", failed: "failed", restored: "undone" };

const TEXTS = ["intervention_id", "action_id", "authorization_id", "manifest_sha256", "state", "inverse_payload_json"] as const;
type Operation = Readonly<Record<(typeof TEXTS)[number], string>> & { readonly updated_at_unix_ms: number };

interface OldInverse {
    readonly targetPath: string;
    readonly targetLine: number;
    readonly priorPath: string | null;
    readonly priorSelection: Readonly<Record<"anchorLine" | "anchorCharacter" | "activeLine" | "activeCharacter", number>> | null;
    readonly noEffect?: boolean;
}

/** Whether anybody could still ask about what is in the row. If not, it can go. */
export function isOver(row: unknown, now: number): boolean {
    const latest = Math.max(0, ...operationsIn(row).map((one) => (isOperation(one) ? one.updated_at_unix_ms : 0)));
    return now - latest > LET_GO_AFTER_MS;
}

/** What a window that begins its journal takes over from the row. What cannot be read counts as lost: it may have been a change. */
export function inherited(row: unknown, now: number): Kept {
    const counters = partOf(row, "attempt_counters");
    const entries = operationsIn(row).map((one) => (isOperation(one) ? entryOf(one, counters) : null));
    return readKept({ entries, forgotten: 0 }, now, LONGEST_PERMISSION_MS);
}

/** The row without what was done on one of these days. What nobody reads in it goes in any case: it names the same files once more. */
export function without(row: unknown, days: readonly Span[]): unknown {
    const left = Object.entries(partOf(row, "operations")).filter(([, one]) => isOperation(one) && !isIn(days, one.updated_at_unix_ms));
    return { operations: Object.fromEntries(left), attempt_counters: partOf(row, "attempt_counters") };
}

function operationsIn(row: unknown): unknown[] {
    return Object.values(partOf(row, "operations"));
}

function partOf(row: unknown, name: string): Payload {
    return fieldsOf(fieldsOf(row)[name]);
}

function isOperation(value: unknown): value is Operation {
    return isObject(value) && TEXTS.every((name) => typeof value[name] === "string") && typeof value.updated_at_unix_ms === "number";
}

function entryOf(operation: Operation, counters: Payload): Entry | null {
    const old = read(operation.inverse_payload_json);
    const phase = PHASES[operation.state];
    if (!old || !phase) return null;
    // "permission:action:phase", and the action may have colons of its own.
    const said = Object.entries(counters)
        .filter(([key]) => key.slice(0, key.lastIndexOf(":")).endsWith(`:${operation.action_id}`))
        .map(([, count]) => Number(count) || 0);
    return {
        step: stepOf(operation.intervention_id, operation.action_id),
        grant: operation.authorization_id,
        digest: operation.manifest_sha256,
        // The row does not say when the permission ended. It is remembered for as long as somebody may ask.
        ends: operation.updated_at_unix_ms + LET_GO_AFTER_MS,
        // If the file was in front before, nothing was changed.
        phase: old.noEffect === true && phase === "done" ? "failed" : phase,
        inverse: inverseOf(old, operation.updated_at_unix_ms),
        word: null,
        said: Math.max(0, ...said),
        heard: true,
    };
}

function inverseOf(old: OldInverse, since: number): Inverse {
    const { priorPath: file, priorSelection: at } = old;
    return {
        file: old.targetPath,
        line: old.targetLine - 1,
        since,
        // It was not written down, so the tab counts as the person's own and stays.
        opened: false,
        written: null,
        back: file && at
            ? { file, from: [at.anchorLine, at.anchorCharacter], to: [at.activeLine, at.activeCharacter] }
            : null,
    };
}

function read(json: string): OldInverse | null {
    try {
        const old = JSON.parse(json) as OldInverse;
        return typeof old.targetPath === "string" && typeof old.targetLine === "number" ? old : null;
    } catch {
        return null;
    }
}
