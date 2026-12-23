/**
 * Between the daemon's messages and `countermand`: commands in, receipts out.
 *
 * A browser or an editor reads what arrives with `readDo` and `readUndo`, gives
 * it to its participant, and words every report with `wordReceipt`. What the
 * daemon says afterwards tells the participant which reports were heard
 * (`confirmed`), which it will never take (`turnedDown`), and which changes are
 * kept for good (`released`).
 */
import type { Do, Moment, Outcome, Report, Undo } from "@countermand/participant";
import type { Entry, Json } from "@countermand/journal";
import type { ActionReceipt, InterventionReceiptBatch, InterventionRestoreCommand, ManifestAction } from "../generated/cortex_schemas";
import times from "../../../../../contracts/participant/times.json";
import { isObject, type Payload } from "./envelope";
import { canonicalJson, LONGEST_PERMISSION_MS, type Self, sha256Hex, verifyApplyCommand, verifyRestoreCommand } from "./manifest";

/** So long after a permission has ended Cortex may still ask for its change, and never later. The daemon has the same number. */
export const LET_GO_AFTER_MS = times.let_go_after_ms;

/** The reasons to undo that are the person's own. Closing a card or a restart is not one. */
const ASKED_FOR: ReadonlySet<InterventionRestoreCommand["reason"]> = new Set(["user_undo", "emergency_restore"] as const);
const NO_BOOT = "00000000-0000-0000-0000-000000000000";
const LONGEST_DETAIL = 500;

/** A step's name. The first colon ends the intervention, which has none itself: see `verifyActionManifest`. */
export function stepOf(interventionId: string, actionId: string): string {
    return `${interventionId}:${actionId}`;
}

// -- commands in -----------------------------------------------------------------------

/** Throws when this is not exactly what the person approved, or not for this client. */
export async function readDo(payload: unknown, self: Self, now: number): Promise<Do<ManifestAction>> {
    const { command: { authorization }, ownActions } = await verifyApplyCommand(payload, self, now);
    const grant = String(authorization.authorization_id);
    return {
        place: { epoch: authorization.boot_id, at: authorization.issued_at_mono_ns },
        revision: authorization.consent_revision,
        letGoAfter: LET_GO_AFTER_MS,
        steps: ownActions.map((act) => ({
            step: stepOf(authorization.intervention_id, act.action_id),
            grant,
            digest: authorization.manifest_sha256,
            ends: authorization.expires_at_unix_ms,
            act,
        })),
    };
}

/** Throws when nothing in it is for this client. The command only names the steps; the journal knows how to undo them. */
export function readUndo(payload: unknown, self: Self): Undo {
    const { command, ownActions } = verifyRestoreCommand(payload, self);
    return {
        id: command.restore_id,
        why: command.reason,
        asked: ASKED_FOR.has(command.reason),
        since: command.requested_at_unix_ms,
        place: { epoch: command.boot_id, at: command.requested_at_mono_ns },
        steps: ownActions.map((action) => ({
            step: stepOf(command.intervention_id, action.action_id),
            grant: action.original_authorization_id,
            digest: command.manifest_sha256,
            // It was given before this was asked, so it ends within this time.
            ends: command.requested_at_unix_ms + LONGEST_PERMISSION_MS,
        })),
    };
}

// -- receipts out ----------------------------------------------------------------------

/**
 * Word one report as a receipt.
 *
 * How to undo a change stays here. The daemon learns only whether something is
 * there to be undone (`{}`), nothing is, or that nobody can tell.
 */
export async function wordReceipt(report: Report, self: Self, clock: () => Moment, newId: () => string): Promise<Json> {
    const { outcome, since } = report;
    const colon = report.step.step.indexOf(":");
    const actionId = report.step.step.slice(colon + 1);
    const phase = report.why === null ? "apply" : report.why === "partial_compensation" ? "compensate" : "restore";
    const key = `${report.to}:${actionId}:${phase}:${report.number}`;
    const failed = "code" in outcome;
    // The daemon repeats this to say which report it has, so there has to be something.
    const detail = short(outcome.detail) || (failed ? outcome.code : outcome.kind);
    const start = since ?? { wall: 0, mono: 0 };
    // The wall clock may have been set back since.
    const end = since ? later(start, clock()) : start;
    const receipt: Required<ActionReceipt> = {
        // A report that nobody will remember has to read the same the next time.
        receipt_id: since ? `rcpt_${newId()}` : `rcpt_${(await sha256Hex(key)).slice(0, 32)}`,
        boot_id: since ? self.boot : NO_BOOT,
        intervention_id: report.step.step.slice(0, colon),
        authorization_id: report.to,
        manifest_sha256: report.step.digest,
        action_id: actionId,
        phase,
        attempt: report.number,
        idempotency_key: key,
        status: statusOf(outcome),
        started_at_unix_ms: start.wall,
        ended_at_unix_ms: end.wall,
        started_at_mono_ns: start.mono,
        ended_at_mono_ns: end.mono,
        duration_ms: Math.floor((end.mono - start.mono) / 1_000_000),
        inverse_payload_json: canonicalJson(whatIsThere(outcome)),
        verification: failed ? "failed" : "verified",
        verification_detail: detail,
        after_fingerprint: failed ? null : await sha256Hex(canonicalJson(outcome.seen)),
        error_code: failed ? outcome.code : null,
        error_message: failed ? detail : null,
        retryable: outcome.kind === "stuck" || outcome.kind === "unsure",
        disposition: dispositionOf(outcome),
        source_client_type: null,
        source_client_id: null,
    };
    return receipt as unknown as Json;
}

function statusOf(outcome: Outcome): ActionReceipt["status"] {
    if ("code" in outcome) return "failed";
    return outcome.kind === "made" || outcome.kind === "undone" ? "succeeded" : "already_complete";
}

/** How taking it back ended, if this is about that and it worked. */
function dispositionOf({ kind }: Outcome): "undone" | "gone" | "nothing" | "left" | null {
    return kind === "undone" || kind === "gone" || kind === "nothing" || kind === "left" ? kind : null;
}

function whatIsThere(outcome: Outcome): Json {
    if (outcome.kind === "unsure") return { cortexEffectMayExist: true };
    return outcome.kind === "made" || outcome.kind === "stuck" ? {} : { noEffect: true };
}

/** The daemon takes no longer text than this, and none with half a character in it. */
function short(text: string): string {
    return [...text].slice(0, LONGEST_DETAIL).join("").replace(/\p{Surrogate}/gu, "\ufffd");
}

function later(start: Moment, now: Moment): Moment {
    return { wall: Math.max(start.wall, now.wall), mono: Math.max(start.mono, now.mono) };
}

/** The message that carries one receipt. */
export function batchOf(body: Json): InterventionReceiptBatch {
    const receipt = body as unknown as ActionReceipt;
    return {
        intervention_id: receipt.intervention_id,
        manifest_sha256: receipt.manifest_sha256,
        authorization_id: receipt.authorization_id,
        receipts: [receipt],
    };
}

// -- answers in ------------------------------------------------------------------------

/** A report in the journal: which step it is about, and which of its reports it is. */
interface Spoken {
    readonly step: string;
    readonly said: number;
}

/** Which reports a state message confirms: those it lists. They are written down then. */
export function confirmed(payload: Payload, entries: Iterable<Entry>): Spoken[] {
    const lines: readonly unknown[] = Array.isArray(payload.receipt_results) ? payload.receipt_results : [];
    return spokenIn(lines.map((line) => (isObject(line) ? line.receipt_id : null)), entries);
}

/** Which reports need not be repeated, because Cortex has no use for them and never will. */
export function turnedDown({ receipt_ids: ids, final }: Payload, entries: Iterable<Entry>): Spoken[] {
    return final === true && Array.isArray(ids) ? spokenIn(ids, entries) : [];
}

/**
 * The reports that were worded in these receipts, as far as nobody has answered them.
 * To compare the command would not do: an answer to its first attempt must not silence
 * the second.
 */
function spokenIn(receipts: readonly unknown[], entries: Iterable<Entry>): Spoken[] {
    const answered: ReadonlySet<unknown> = new Set(receipts.filter((id) => typeof id === "string"));
    return [...entries]
        .filter(({ word, heard }) => word !== null && !heard && answered.has((word.body as unknown as ActionReceipt).receipt_id))
        .map(({ step, said }) => ({ step, said }));
}

/** Which steps are kept for good, once a state message says `kept`: all that belong to it. */
export function released(payload: Payload, entries: Iterable<Entry>): string[] {
    if (payload.state !== "kept" || typeof payload.intervention_id !== "string") return [];
    const theirs = stepOf(payload.intervention_id, "");
    return [...entries]
        .filter((entry) => entry.step.startsWith(theirs) && entry.digest === payload.manifest_sha256)
        .map((entry) => entry.step);
}
