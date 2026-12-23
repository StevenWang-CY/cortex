/** Commands to do and to undo, as the daemon would send them. */
import { canonicalJson, sha256Hex } from "@shared/wire/manifest";

export interface Wanted {
    readonly id: string;
    readonly action?: string;
    readonly capability?: "open_url" | "search_error" | "highlight_tab";
    readonly target?: string;
    readonly metadata?: Readonly<Record<string, unknown>>;
    readonly epoch: string;
    readonly now?: number;
    readonly consent?: number;
}

/** The other clock of the daemon, in nanoseconds since its Mac was started. It moves with this one here. */
const STARTED = Date.UTC(2026, 0, 1);
const mono = (now: number): number => (now - STARTED) * 1_000_000;

const REVERSES = { open_url: "close_created_tab", search_error: "close_created_tab", highlight_tab: "restore_active_tab" } as const;

export async function toDo({ id, action = "step-1", capability = "open_url", target = "", metadata = {}, epoch, now = Date.now(), consent = 0 }: Wanted) {
    const step = {
        action_id: action, ordinal: 0, executor: "browser", capability,
        parameters_json: canonicalJson({
            suggested_action: {
                action_id: action, action_type: capability, tab_index: null, target, label: "", reason: "",
                category: "recommended", reversible: true, group_id: null, metadata, catalog_id: null,
            },
        }),
        reverse_capability: REVERSES[capability], workspace_mutation: true, required_consent_level: 3, source: "suggested_action",
    };
    const canonical = canonicalJson({ schema_version: "1", intervention_id: id, actions: [step] });
    const digest = await sha256Hex(canonical);
    return {
        manifest: {
            schema_version: "1", intervention_id: id, canonical_json: canonical, manifest_sha256: digest, action_count: 1,
            created_at_unix_ms: now - 1_000, created_at_mono_ns: mono(now - 1_000), expires_at_unix_ms: now + 299_000, ttl_ms: 300_000, boot_id: epoch,
        },
        authorization: {
            authorization_id: `grant-${id}`, authorization_request_id: `request-${id}`, intervention_id: id, manifest_sha256: digest,
            authorized_action_ids: [action], consent_revision: consent, authorization_kind: "user_confirmed",
            source_surface: "desktop", source_client_id: "desktop", requester_boot_id: epoch,
            issued_at_unix_ms: now, issued_at_mono_ns: mono(now), expires_at_unix_ms: now + 30_000, ttl_ms: 30_000,
            boot_id: epoch, nonce: "n".repeat(32),
        },
        actions: [step],
    };
}

export function toUndo(done: Awaited<ReturnType<typeof toDo>>, instance: string, { id = "undo-1", reason = "user_undo", now = Date.now() } = {}) {
    return {
        restore_id: id, intervention_id: done.manifest.intervention_id, manifest_sha256: done.manifest.manifest_sha256, reason,
        requested_at_unix_ms: now, requested_at_mono_ns: mono(now) + 1, boot_id: done.manifest.boot_id,
        actions: done.actions.map((step) => ({
            action_id: step.action_id, executor: "browser", reverse_capability: step.reverse_capability, inverse_payload_json: "{}",
            original_authorization_id: done.authorization.authorization_id, inverse_receipt_id: null, owner_client_instance_id: instance,
        })),
    };
}
