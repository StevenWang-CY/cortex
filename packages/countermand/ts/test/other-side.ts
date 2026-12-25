/** The side of Cortex in a greeting, for tests of ours. It is done here once more, with nothing of ours but the text of a proof. */
import { PROTOCOL } from "@shared/wire/envelope";
import { type Agreed, textOf } from "@shared/wire/greeting";

type Said = Readonly<Record<string, unknown>>;

/** Everything a proof is made of. What a test does not name is as it should be. */
export interface Made extends Partial<Agreed> {
    readonly key?: string;
    readonly side?: "cortex" | "client";
}

export interface Answer {
    /** `AUTH_PROOF`, from Cortex. */
    readonly says: Said;
    /** The proof that it wants to hear after that. */
    readonly wants: string;
}

const DAY = 86_400_000;

/** What a Cortex that listens `at` this place answers to `AUTH`, if it has this `key`. */
export async function answerTo(asks: Said, { key = "", side = "cortex", ...other }: Made): Promise<Answer> {
    const agreed: Agreed = { version: PROTOCOL, client_nonce: String(asks.nonce), cortex_nonce: another(), at: "", listening_ms: DAY, ...other };
    return {
        says: {
            selected_protocol_version: agreed.version, nonce: agreed.cortex_nonce, listening_ms: agreed.listening_ms,
            proof: await hmac(key, textOf(side, agreed)),
        },
        wants: await hmac(key, textOf("client", agreed)),
    };
}

export async function hmac(key: string, text: string): Promise<string> {
    const bytes = (one: string) => new TextEncoder().encode(one);
    const secret = await crypto.subtle.importKey("raw", bytes(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
    return hex(new Uint8Array(await crypto.subtle.sign("HMAC", secret, bytes(text))));
}

const another = () => hex(crypto.getRandomValues(new Uint8Array(32)));
const hex = (raw: Uint8Array) => Array.from(raw, (byte) => byte.toString(16).padStart(2, "0")).join("");
