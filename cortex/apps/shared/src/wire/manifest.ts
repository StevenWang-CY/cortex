/**
 * What a command from the daemon must be before anybody acts on it.
 *
 * What is on the screen is not a permission. Only a command that passes these
 * checks reaches an effect: the manifest says exactly what its digest stands
 * for, a person has agreed to this manifest and these actions, for no longer than
 * is allowed, and every action is one that a client knows how to do and how to take
 * back. On which surface they agreed makes no difference: an approval counts for
 * the suggestion, and the daemon chooses who carries it out.
 *
 * Whether that has ended by now is nobody's question here. `countermand` asks it, and
 * remembers what came too late.
 *
 * The daemon builds these messages with `cortex/libs/schemas/intervention_transaction.py`
 * and holds itself to the same rules.
 */
import type {
    ActionAuthorization,
    ActionManifest,
    InterventionApplyCommand,
    InterventionRestoreCommand,
    ManifestAction,
    RestoreAction,
    SuggestedAction,
} from "../generated/cortex_schemas";
import { isObject, type Payload } from "./envelope";

/** Who is asked to act. */
export interface Self {
    readonly executor: "browser" | "editor";
    /** Names the clock behind this process's monotonic times. */
    readonly boot: string;
    /** Names this browser profile or editor window, also after a restart. */
    readonly instance: string;
}

/** The longest life the daemon may give an authorization. */
export const LONGEST_PERMISSION_MS = 300_000;
const LONGEST_MANIFEST_MS = 3_600_000;
const MOST_ACTIONS = 32;
const LONGEST_PARAMETERS = 32_768;
/** In letters. The daemon has the same number. */
const LONGEST_SEARCH = 200;
/** Wherever Python says that a line ends. */
const LINE_END = /[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;
/** Whatever is no space to Python. `trim` takes off others. */
const NO_SPACE = /[^\t-\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/;

/** Everything a client can do, who does it, and what takes it back. The daemon has the same table. */
const CAPABILITIES: { readonly [capability: string]: { readonly executor: string; readonly reverse: string } } = {
    open_url: { executor: "browser", reverse: "close_created_tab" },
    search_error: { executor: "browser", reverse: "close_created_tab" },
    highlight_tab: { executor: "browser", reverse: "restore_active_tab" },
    resume_last_active_file: { executor: "editor", reverse: "restore_active_file" },
    open_workspace_file: { executor: "editor", reverse: "restore_active_file" },
};

// Written as objects, these do not compile unless they name exactly what the schema names.
/** Where a person can agree to something. What the daemon would grant itself is not among them. */
const PRESSED_ON: Readonly<Record<Exclude<ActionAuthorization["source_surface"], "daemon">, true>> = {
    browser: true, vscode: true, desktop: true, http: true,
};
const REASONS: Readonly<Record<InterventionRestoreCommand["reason"], true>> = {
    user_undo: true, dismissed: true, snoozed: true, timed_out: true, natural_recovery: true,
    system_cancelled: true, partial_compensation: true, startup_recovery: true, emergency_restore: true,
};

export interface VerifiedManifest {
    readonly manifest: ActionManifest;
    readonly actions: ReadonlyMap<string, ManifestAction>;
}

export interface VerifiedApplyCommand {
    readonly command: InterventionApplyCommand;
    readonly ownActions: readonly ManifestAction[];
}

export interface VerifiedRestoreCommand {
    readonly command: InterventionRestoreCommand & { readonly restore_id: string };
    readonly ownActions: readonly RestoreAction[];
}

// -- canonical form ----------------------------------------------------------------

/** Match Python's `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`. */
export function canonicalJson(value: unknown): string {
    if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
    if (isObject(value)) {
        return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(",")}}`;
    }
    const plain = value === null || typeof value === "string" || typeof value === "boolean"
        || (typeof value === "number" && Number.isFinite(value));
    must(plain, "value is not JSON serializable");
    return JSON.stringify(value);
}

export async function sha256Hex(text: string): Promise<string> {
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

// -- commands ------------------------------------------------------------------------

export async function verifyActionManifest(value: unknown): Promise<VerifiedManifest> {
    const manifest = record(value, "action manifest");
    const canonical = manifest.canonical_json;
    must(typeof canonical === "string" && isDigest(manifest.manifest_sha256), "manifest digest is missing");
    must(await sha256Hex(canonical) === manifest.manifest_sha256, "manifest digest mismatch");

    const body = record(JSON.parse(canonical), "manifest body");
    must(manifest.schema_version === "1" && body.schema_version === "1", "manifest schema version is unsupported");
    must(isIntervention(manifest.intervention_id) && isUuid(manifest.boot_id), "manifest identity is invalid");
    must(body.intervention_id === manifest.intervention_id, "manifest intervention mismatch");

    const listed = Array.isArray(body.actions) ? body.actions.map(verifyAction) : [];
    must(listed.length === manifest.action_count && listed.length <= MOST_ACTIONS, "manifest action count mismatch");
    must(listed.every((action, place) => action.ordinal === place), "manifest ordinals must be contiguous from zero");
    const actions = new Map(listed.map((action) => [action.action_id, action]));
    must(actions.size === listed.length, "duplicate manifest action");

    must(lifetimeOf(manifest, "created", LONGEST_MANIFEST_MS) !== null, "manifest has an invalid lifetime");
    return { manifest: manifest as unknown as ActionManifest, actions };
}

/** Check a command to do something. It throws unless this is exactly what was approved, and something for a client of this kind. */
export async function verifyApplyCommand(value: unknown, self: Self): Promise<VerifiedApplyCommand> {
    const command = record(value, "apply command");
    const grant = record(command.authorization, "authorization");
    const { manifest, actions } = await verifyActionManifest(command.manifest);

    must(isName(grant.authorization_id) && isName(grant.authorization_request_id)
        && isName(grant.nonce, 32, 64) && isWhole(grant.consent_revision), "authorization identity is invalid");
    must(grant.authorization_kind === "user_confirmed" && isOneOf(PRESSED_ON, grant.source_surface),
        "no person has agreed to this");
    must(grant.intervention_id === manifest.intervention_id && grant.manifest_sha256 === manifest.manifest_sha256
        && grant.boot_id === manifest.boot_id, "authorization does not match manifest");

    const lasts = lifetimeOf(grant, "issued", LONGEST_PERMISSION_MS);
    must(lasts !== null && lasts.ends <= manifest.expires_at_unix_ms && lasts.mono >= manifest.created_at_mono_ns,
        "authorization has an invalid lifetime");

    const approved: unknown = grant.authorized_action_ids;
    must(Array.isArray(approved) && canonicalJson(approved) === canonicalJson([...new Set(approved)].sort()),
        "authorization action ids are not canonical");
    const wanted = Array.isArray(command.actions) ? command.actions.map(verifyAction) : [];
    must(canonicalJson(wanted.map((action) => action.action_id).sort()) === canonicalJson(approved),
        "apply action set differs from authorization");
    must(wanted.every((action) => {
        const immutable = actions.get(action.action_id);
        return immutable !== undefined && canonicalJson(immutable) === canonicalJson(action);
    }), "apply action differs from immutable manifest");

    const ownActions = wanted.filter((action) => action.executor === self.executor);
    must(ownActions.length > 0, `apply command has no ${self.executor} capability`);
    return { command: command as unknown as InterventionApplyCommand, ownActions };
}

/**
 * Check a command to take something back.
 *
 * It only names what is to go. How that is done is written in the client's own
 * journal, so whatever the command says about it is not even read.
 */
export function verifyRestoreCommand(value: unknown, self: Self): VerifiedRestoreCommand {
    const command = record(value, "restore command");
    must(isName(command.restore_id) && isIntervention(command.intervention_id) && isDigest(command.manifest_sha256)
        && isWhole(command.requested_at_unix_ms) && isSteady(command.requested_at_mono_ns) && isUuid(command.boot_id),
    "restore identity or timestamp is invalid");
    must(isOneOf(REASONS, command.reason), "restore reason is invalid");

    const listed = Array.isArray(command.actions) ? command.actions.map((action) => record(action, "restore action")) : [];
    must(listed.length > 0 && listed.length <= MOST_ACTIONS, "restore actions are missing or oversized");
    must(listed.every((action) => isName(action.action_id) && isName(action.original_authorization_id)),
        "restore action identity is invalid");
    must(new Set(listed.map((action) => action.action_id)).size === listed.length, "duplicate restore action");

    const ownActions = listed.filter((action) =>
        action.executor === self.executor && action.owner_client_instance_id === self.instance);
    must(ownActions.length > 0, `restore command has no ${self.executor} capability for this client instance`);
    return {
        command: command as unknown as VerifiedRestoreCommand["command"],
        ownActions: ownActions as unknown as RestoreAction[],
    };
}

/** The suggestion an action stands for, as the person saw it. */
export function suggestionOf(action: ManifestAction): SuggestedAction {
    const { suggested_action: suggestion } = record(JSON.parse(action.parameters_json ?? "null"), "action parameters");
    const { action_id, action_type, target } = record(suggestion, "suggested action");
    must(action_id === action.action_id && action_type === action.capability, "the action is not the one that was suggested");
    must(action_type !== "search_error" || isSearch(target), "what to search for is not one line of words");
    return suggestion as SuggestedAction;
}

/** A search leaves this Mac. So its words are a line that somebody has read on a card, and nothing longer. */
function isSearch(words: unknown): boolean {
    return typeof words === "string" && NO_SPACE.test(words) && [...words].length <= LONGEST_SEARCH && !LINE_END.test(words);
}

// -- the parts -------------------------------------------------------------------------

function verifyAction(value: unknown): ManifestAction {
    const action = record(value, "manifest action");
    const known = isOneOf(CAPABILITIES, action.capability) ? CAPABILITIES[String(action.capability)] : undefined;
    must(isName(action.action_id), "manifest action id is invalid");
    must(known !== undefined && known.executor === action.executor, "manifest capability is not locally supported");
    must(known.reverse === action.reverse_capability && action.workspace_mutation === true
        && action.source === "suggested_action", "manifest capability semantics are invalid");
    must(isWhole(action.required_consent_level, 0, 4), "manifest consent level is invalid");
    // The parameters are covered by the digest as they stand. Writing them again
    // here would not do: the two languages write some fractions differently.
    must(typeof action.parameters_json === "string" && action.parameters_json.length <= LONGEST_PARAMETERS,
        "manifest parameters are missing or too long");
    record(JSON.parse(action.parameters_json), "manifest parameters");
    return action as unknown as ManifestAction;
}

function lifetimeOf(of: Payload, began: "created" | "issued", longest: number): { mono: number; ends: number } | null {
    const { expires_at_unix_ms: ends, ttl_ms: lasts } = of;
    const from = of[`${began}_at_unix_ms`], mono = of[`${began}_at_mono_ns`];
    const sound = isWhole(from) && isSteady(mono) && isWhole(lasts, 1, longest) && ends === from + lasts;
    return sound ? { mono, ends: from + lasts } : null;
}

function must(condition: boolean, problem: string): asserts condition {
    if (!condition) throw new Error(problem);
}

function record(value: unknown, what: string): Payload {
    must(isObject(value), `${what} is malformed`);
    return value;
}

function isName(value: unknown, shortest = 1, longest = 128): value is string {
    return typeof value === "string" && value.length >= shortest && value.length <= longest;
}

/** Steps are called "intervention:action", and the first colon divides them. */
function isIntervention(value: unknown): value is string {
    return isName(value) && !value.includes(":");
}

/**
 * A reading of a clock in nanoseconds since the Mac was started. After 104 days a
 * number here cannot tell one from the next any more. Readings are only compared,
 * so that does no harm.
 */
function isSteady(value: unknown): value is number {
    return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function isWhole(value: unknown, least = 0, most = Number.MAX_SAFE_INTEGER): value is number {
    return typeof value === "number" && Number.isSafeInteger(value) && value >= least && value <= most;
}

function isOneOf(names: object, value: unknown): boolean {
    return typeof value === "string" && Object.hasOwn(names, value);
}

function isDigest(value: unknown): value is string {
    return typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
}

function isUuid(value: unknown): value is string {
    return typeof value === "string" && /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(value);
}
