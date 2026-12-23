/**
 * How somebody is let in.
 *
 * They show the key of this Mac: `AUTH`, with what `showing` makes of it. Cortex says that
 * it was the right one: `AUTH_OK`. They say who they are: `IDENTIFY`, with an `Identify`.
 * Nothing else is heard before that, and then Cortex tells how everything stands. Whoever
 * is not let in learns why from the code with which the connection is closed.
 */
import { PROTOCOL } from "./envelope";

interface Auth {
    readonly auth_token: string;
    readonly protocol_version: string;
    readonly supported_protocol_versions: readonly string[];
}

export function showing(key: string): Auth {
    return { auth_token: key, protocol_version: PROTOCOL, supported_protocol_versions: [PROTOCOL] };
}

/** Why nobody was let in. */
export type Unheard =
    | "down" // nobody is there
    | "refused" // somebody is there, and does not take our key
    | "outdated"; // somebody is there, and speaks another version

const NO_COMMON_VERSION = 1002;
/** The key was not shown in time, or was not the right one. */
const NOT_THE_KEY: ReadonlySet<number> = new Set([1008, 1011]);

/**
 * Only for a connection that was closed before `AUTH_OK`. Once somebody is in, every code
 * means the same: Cortex has ended, or begins anew.
 */
export function whyClosed(code: number): Unheard {
    if (code === NO_COMMON_VERSION) return "outdated";
    return NOT_THE_KEY.has(code) ? "refused" : "down";
}
