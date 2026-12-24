/**
 * What the first version of the journal left behind.
 *
 * It is read once, so that nothing is done twice because of an update, and an
 * undo of something from before it gets a true answer. A record that cannot be
 * read costs only itself, but counts as damage: whatever it said may have mattered.
 */
import { type Entry, type Kept, NOTHING_KEPT, type Phase } from "@countermand/journal";
import { LONGEST_PERMISSION_MS } from "@shared/wire/manifest";
import { stepOf } from "@shared/wire/receipts";
import type { Opened } from "./opened";
import type { Raised } from "./raised";
import { NO_RUN } from "./run";

export const FIRST_VERSION = "cortex_intervention_transaction_journal_v1";

type Fields = Readonly<Record<string, unknown>>;

const PHASES: Readonly<Record<string, Phase>> = { applying: "begun", applied: "done", failed: "failed", restored: "undone" };

export function fromFirstVersion(raw: unknown, now: number): Kept {
    const { operations, attempt_counters: counters } = fields(raw);
    const listed = Object.values(fields(operations));
    const entries = listed.map((record) => entryOf(fields(record), fields(counters))).filter((entry) => entry !== null);
    const whole = typeof operations === "object" && operations !== null && entries.length === listed.length;
    return whole
        ? { ...NOTHING_KEPT, entries }
        : { ...NOTHING_KEPT, entries, damaged: true, forgotten: now + LONGEST_PERMISSION_MS };
}

function entryOf(record: Fields, counters: Fields): Entry | null {
    const { intervention_id: suggestion, action_id: action, authorization_id: grant, manifest_sha256: digest, updated_at_unix_ms: at } = record;
    const phase = PHASES[String(record.state)];
    if (typeof suggestion !== "string" || typeof action !== "string" || typeof grant !== "string"
        || typeof digest !== "string" || typeof at !== "number" || !phase) return null;
    let old: Fields;
    try {
        old = fields(JSON.parse(String(record.inverse_payload_json)));
    } catch {
        return null;
    }
    // One counter for each command and action. No two reports may share a number.
    const said = Object.entries(counters)
        .filter(([key]) => key.split(":").at(-2) === action)
        .reduce((most, [, count]) => Math.max(most, Number(count) || 0), 0);
    return {
        step: stepOf(suggestion, action), grant, digest, ends: at + LONGEST_PERMISSION_MS, phase,
        inverse: inverseOf(old), word: null, said, heard: true,
    };
}

/** It did not say in which run of the browser a tab had its number, whether anybody had been there, or where its site had sent it. */
function inverseOf(old: Fields): Entry["inverse"] {
    if (typeof old.targetTabId === "number") {
        const raised: Raised = { kind: "raised", tab: old.targetTabId, over: number(old.priorActiveTabId), from: null, since: 0, run: NO_RUN };
        return raised;
    }
    const opened: Opened = {
        kind: "tab", marker: String(old.stagingUrl ?? ""), url: String(old.url ?? ""),
        tab: typeof old.tabId === "number" ? old.tabId : null, seen: null, rests: null, run: NO_RUN,
    };
    return opened;
}

function fields(value: unknown): Fields {
    return typeof value === "object" && value !== null ? value as Fields : {};
}

function number(value: unknown): number {
    return typeof value === "number" ? value : -1;
}
