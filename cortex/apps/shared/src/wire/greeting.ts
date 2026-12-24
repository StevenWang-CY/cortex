/**
 * How somebody is let in. Both sides have to know the key of this Mac, and neither says it.
 *
 * Whoever listens where Cortex does may be a program of another account that has taken its
 * place. So we only send a number that we have made up: `AUTH`. Cortex proves that it knows
 * the key, with a number of its own: `AUTH_PROOF`. If that is right we prove the same, and
 * then we are in: `AUTH_OK`. We say who we are: `IDENTIFY`, with an `Identify`. Nothing else
 * is heard before that, and then Cortex tells how everything stands. Whoever is not let in
 * learns why from the code with which the connection is closed.
 *
 * What a proof is made over, and what stops somebody who hands every word on to the real
 * Cortex, is told in `cortex/libs/auth/greeting.py`. `contracts/greeting.json` has examples
 * that both work out alike.
 */
import type { Auth, ClientProof } from "../generated/cortex_schemas";
import { type Payload, PROTOCOL } from "./envelope";

/** What both sides know once Cortex has answered. */
export interface Agreed {
    readonly version: string;
    readonly client_nonce: string;
    readonly cortex_nonce: string;
    /** Where Cortex listens, as we have reached it: `127.0.0.1:9473`. */
    readonly at: string;
    /** For how long it had listened there when it answered. */
    readonly listening_ms: number;
}

type Side = "cortex" | "client";

/** 32 bytes: a number that somebody has made up, or a proof. */
const HEX = /^[0-9a-f]{64}$/;
const HMAC = { name: "HMAC", hash: "SHA-256" } as const;
const bytes = (text: string) => new TextEncoder().encode(text);

/** What a proof is made over. */
export function textOf(side: Side, { version, client_nonce, cortex_nonce, at, listening_ms }: Agreed): string {
    return ["cortex greeting", side, version, client_nonce, cortex_nonce, at, listening_ms].join("\n");
}

/** One greeting, from our side. It begins before we call: whoever picks up has to have been there by then. */
export class Greeting {
    private readonly nonce = toHex(crypto.getRandomValues(new Uint8Array(32)));
    private readonly began = performance.now();

    /** Our first word, for `AUTH`. */
    get asks(): Auth {
        return { nonce: this.nonce, supported_protocol_versions: [PROTOCOL] };
    }

    /**
     * Look at what came as `AUTH_PROOF`, from where we have called. What we say to it by the
     * same name, or null if it does not come from a Cortex that has this key: then nobody
     * there gets to hear anything more.
     */
    async answer({ selected_protocol_version: version, nonce, listening_ms: listening, proof }: Payload, key: string, at: string): Promise<ClientProof | null> {
        const called = performance.now() - this.began;
        if (version !== PROTOCOL || !isHex(nonce) || !isHex(proof) || typeof listening !== "number" || listening < called) return null;
        const agreed: Agreed = { version, client_nonce: this.nonce, cortex_nonce: nonce, at, listening_ms: listening };
        const secret = await crypto.subtle.importKey("raw", bytes(key), HMAC, false, ["sign", "verify"]);
        // This takes the same time however much of it is right.
        if (!await crypto.subtle.verify(HMAC, secret, fromHex(proof), bytes(textOf("cortex", agreed)))) return null;
        return { proof: toHex(new Uint8Array(await crypto.subtle.sign(HMAC, secret, bytes(textOf("client", agreed))))) };
    }
}

function isHex(value: unknown): value is string {
    return typeof value === "string" && HEX.test(value);
}

function toHex(raw: Uint8Array): string {
    return Array.from(raw, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function fromHex(text: string): Uint8Array<ArrayBuffer> {
    return Uint8Array.from(text.match(/../g) ?? [], (pair) => Number.parseInt(pair, 16));
}

/** Why nobody was let in. */
export type Unheard =
    | "down" // nobody is there, or somebody who is not Cortex
    | "refused" // Cortex is there, and does not let us in
    | "outdated"; // Cortex is there, and speaks another version

const NO_COMMON_VERSION = 1002;
/** The greeting took too long, or our proof was not right. */
const NOT_THE_KEY: ReadonlySet<number> = new Set([1008, 1011]);

/**
 * Only for a connection that was closed before `AUTH_OK`. Once somebody is in, every code
 * means the same: Cortex has ended, or begins anew.
 */
export function whyClosed(code: number): Unheard {
    if (code === NO_COMMON_VERSION) return "outdated";
    return NOT_THE_KEY.has(code) ? "refused" : "down";
}
