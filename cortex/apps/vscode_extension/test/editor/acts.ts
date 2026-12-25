import type { ManifestAction } from "@shared/generated/cortex_schemas";

/** A step as the daemon writes it. */
export function step(capability: string, suggestion: object): ManifestAction {
    const suggested = { action_id: "step-1", action_type: capability, label: "Show it", ...suggestion };
    return {
        action_id: "step-1", ordinal: 0, executor: "editor", capability, reverse_capability: "restore_active_file",
        workspace_mutation: true, required_consent_level: 3, source: "suggested_action",
        parameters_json: JSON.stringify({ suggested_action: suggested }),
    };
}

/** "Show this file at this line", by its path on this Mac. */
export const resume = (file: string, line: number): ManifestAction => step("resume_last_active_file", { target: `${file}:${line}` });

/** The same by repository, as another Mac would say it. */
export const carryOn = (repository: unknown, path: unknown, line: unknown): ManifestAction =>
    step("open_workspace_file", { metadata: { repository, path, line } });
