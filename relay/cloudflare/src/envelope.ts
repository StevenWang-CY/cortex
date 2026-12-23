/**
 * Hashing and checking signatures: the part of `cortex/link/envelope.py` a relay needs.
 *
 * Nothing in here can open a seal. The relay checks who wrote something and
 * passes it on; the keys that open it never leave the person's Macs.
 */

import { createHash, createPublicKey, verify } from "node:crypto";
import { isId, isObject, type Json, Malformed, write } from "./wire";

const LABEL = "cortex-link/v1/";

/** The largest seal a Mac makes: a nonce, 512 KiB and a tag. */
export const MAX_SEALED_BYTES = 12 + 512 * 1024 + 16;

/** The one byte form of a JSON value, for hashing and signing. */
export function canonical(value: Json): Buffer {
    return Buffer.from(write(value, wellFormed, 0));
}

function wellFormed(text: string): string {
    if (!text.isWellFormed()) {
        throw new Malformed("half a surrogate pair has no byte form");
    }
    return JSON.stringify(text);
}

export function sha256(...parts: (string | Uint8Array)[]): Buffer {
    const hash = createHash("sha256");
    for (const part of parts) {
        hash.update(part);
    }
    return hash.digest();
}

export function encode(raw: Buffer): string {
    return raw.toString("base64url");
}

/** Read what {@link encode} wrote, and nothing else. `Buffer` would skip what it cannot read. */
export function decode(text: Json): Buffer {
    const raw = Buffer.from(typeof text === "string" ? text : "", "base64url");
    if (encode(raw) !== text) {
        throw new Malformed("not base64");
    }
    return raw;
}

/** Whether this stands for exactly so many bytes. */
export function isBytes(value: Json | undefined, size: number): value is string {
    return typeof value === "string" && decode(value).length === size;
}

function isKey(value: Json | undefined): value is string {
    return isBytes(value, 32);
}

/** The public half of a Mac's identity: how the relay recognises it. */
export class Card {
    private constructor(
        readonly mac: string,
        private readonly signing: string,
    ) {}

    /** Read a card that is exactly a card: nothing more in it, nothing odd. */
    static fromJson(value: Json | undefined): Card {
        const { mac, signing, agreeing, ...more } = isObject(value) ? value : {};
        if (!isId(mac) || !isKey(signing) || !isKey(agreeing) || Object.keys(more).length > 0) {
            throw new Malformed("malformed card");
        }
        return new Card(mac, signing);
    }

    /** Whether this Mac signed `content`, for this purpose and no other. */
    signed(purpose: string, content: Buffer, signature: Buffer): boolean {
        const key = createPublicKey({
            key: { kty: "OKP", crv: "Ed25519", x: this.signing },
            format: "jwk",
        });
        const signedPart = Buffer.concat([
            Buffer.from(`${LABEL}sign/${purpose}\0`),
            sha256(content),
        ]);
        return verify(null, signedPart, key, signature);
    }
}
