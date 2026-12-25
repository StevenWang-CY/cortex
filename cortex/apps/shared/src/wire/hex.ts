/** Bytes as they stand in a message: a digest, a number that somebody has made up, a proof. */

/** Each of them is thirty-two bytes. */
const THIRTY_TWO = /^[0-9a-f]{64}$/;

export function isHex(value: unknown): value is string {
    return typeof value === "string" && THIRTY_TWO.test(value);
}

export function toHex(raw: ArrayBuffer): string {
    return Array.from(new Uint8Array(raw), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function fromHex(text: string): Uint8Array<ArrayBuffer> {
    return Uint8Array.from(text.match(/../g) ?? [], (pair) => Number.parseInt(pair, 16));
}

export function bytesOf(text: string): Uint8Array<ArrayBuffer> {
    return new TextEncoder().encode(text);
}
