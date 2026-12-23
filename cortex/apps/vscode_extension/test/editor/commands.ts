/** Commands as the daemon writes them, from the contract, about files in a folder that is there. */
import { writeFileSync } from "node:fs";
import path from "node:path";
import contract from "../../../../../contracts/participant/editor.json";
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { canonicalJson, sha256Hex } from "@shared/wire/manifest";
import { type Frame, movedTo, type Stories } from "../../../../../packages/countermand/ts/test/vector-runner";

/** The window they are for. */
export const WINDOW = contract.instance;
/** When they were given. */
export const WALL = contract.wall;
/** The daemon that gives them. */
export const DAEMON = contract.coordinators.A;
/** What "do" shows, and at which line. */
export const SHOWN = "target.ts";
export const LINE = 4;
/** What "do something else" shows. */
export const OTHER = "other.ts";

/** Write the files, and return the messages by their names in the contract. */
export async function commandsIn(folder: string): Promise<(name: string) => Frame> {
    for (const name of ["prior.ts", SHOWN, OTHER]) writeFileSync(path.join(folder, name), "line\n".repeat(20));
    const { frames } = await movedTo(folder, contract as unknown as Stories);
    return (name) => {
        const frame = frames[name];
        if (!frame) throw new Error(`there is no command called ${name}`);
        return frame;
    };
}

/** The same permission, for this step instead. */
export async function commandFor(step: ManifestAction, { type, payload }: Frame): Promise<Frame> {
    const manifest = payload.manifest as Record<string, unknown>, authorization = payload.authorization as Record<string, unknown>;
    const canonical = canonicalJson({ actions: [step], intervention_id: manifest.intervention_id, schema_version: "1" });
    const digest = await sha256Hex(canonical);
    return {
        type,
        payload: {
            manifest: { ...manifest, canonical_json: canonical, manifest_sha256: digest },
            authorization: { ...authorization, manifest_sha256: digest, authorized_action_ids: [step.action_id] },
            actions: [step],
        },
    };
}

type Payload = Frame["payload"];

/** One of many suggestions: the command to do it, and those to take it back. */
export interface Suggested {
    readonly do: Payload;
    /** `at` is when somebody has asked for it, or something else has wanted it. */
    undo(id: string, asked: boolean, at?: number): Payload;
}

/** Suggest this step, as somebody agrees to it at this moment. */
export async function suggested(number: number, step: ManifestAction, command: (name: string) => Frame): Promise<Suggested> {
    const names = { intervention_id: `iv-${number}`, authorization_id: `grant-${number}` };
    const { type, payload: { manifest, authorization } } = command("do"), { payload: back } = command("undo");
    const frame = { type, payload: { manifest: { ...asOfNow(manifest), intervention_id: names.intervention_id }, authorization: { ...asOfNow(authorization), ...names } } };
    const { payload } = await commandFor(step, frame), { manifest_sha256: digest } = payload.manifest as { manifest_sha256: string };
    const [action] = back.actions as object[];
    return {
        do: payload,
        undo: (id, asked, at = Date.now()) => ({
            ...back, restore_id: id, intervention_id: names.intervention_id, manifest_sha256: digest,
            requested_at_unix_ms: at, reason: asked ? "user_undo" : "timed_out",
            actions: [{ ...action, action_id: step.action_id, original_authorization_id: names.authorization_id }],
        }),
    };
}

/** The contract was written for one moment. */
function asOfNow(part: unknown): Payload {
    const later = Date.now() - WALL;
    const moved = (key: string, value: number): number => value + (key.endsWith("_at_unix_ms") ? later : key.endsWith("_at_mono_ns") ? later * 1_000_000 : 0);
    return Object.fromEntries(Object.entries(part as Payload).map(([key, value]) => [key, typeof value === "number" ? moved(key, value) : value]));
}
