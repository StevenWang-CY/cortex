/**
 * Letters between a Mac and the relay: one JSON object per frame, one way to write it.
 *
 * This is `cortex/link/wire.py` in TypeScript. A frame counts only if writing it
 * again gives exactly the same characters, so both languages accept the same ones.
 * Two habits of JavaScript need care: it compares text by UTF-16 unit where Python
 * goes by code point, and it reads fractions and huge numbers without a word.
 */

export const MAX_FRAME_CHARS = 1024 * 1024;

/** No letter nests deeper than half of this. */
export const MAX_DEPTH = 16;

/** Anything JSON can say. Maps are written as objects; nothing that is read becomes one. */
export type Json =
    | null
    | boolean
    | number
    | string
    | readonly Json[]
    | { readonly [key: string]: Json }
    | ReadonlyMap<string, Json>;

export type Letter = { readonly [key: string]: Json };

/** Not a letter anyone here would have written. */
export class Malformed extends Error {}

/** A letter that breaks a rule. Its sender is told `why`, and what `more` helps. */
export class Refused extends Error {
    constructor(
        readonly why: string,
        readonly more: Letter = {},
    ) {
        super(why);
    }
}

export function pack(value: Json): string {
    return write(value, plainText, 0);
}

export function unpack(text: string): Letter {
    if (text.length > MAX_FRAME_CHARS || !/^[\0-\x7f]*$/.test(text)) {
        throw new Malformed("too long, or not plain");
    }
    let letter: Json;
    try {
        letter = JSON.parse(text) as Json;
    } catch {
        throw new Malformed("not JSON");
    }
    if (!isObject(letter) || pack(letter) !== text) {
        throw new Malformed("not in the one agreed form");
    }
    return letter;
}

/**
 * Write a value with sorted keys and without spaces, each text as `quote` puts it.
 *
 * Refuses what the other language could read differently: fractions, numbers
 * beyond 2^53 and anything nested deeper than {@link MAX_DEPTH}.
 */
export function write(value: Json, quote: (text: string) => string, depth: number): string {
    if (typeof value === "string") {
        return quote(value);
    }
    if (typeof value === "number") {
        if (!Number.isSafeInteger(value)) {
            throw new Malformed("only whole numbers, and none too large to agree on");
        }
        return String(value);
    }
    if (value === null || typeof value === "boolean") {
        return String(value);
    }
    if (depth === MAX_DEPTH) {
        throw new Malformed("too deeply nested");
    }
    if (isList(value)) {
        return `[${value.map((item) => write(item, quote, depth + 1)).join(",")}]`;
    }
    const entries = value instanceof Map ? [...value.entries()] : Object.entries(value);
    entries.sort(([one], [other]) => compare(one, other));
    return `{${entries.map(([key, item]) => `${quote(key)}:${write(item, quote, depth + 1)}`).join(",")}}`;
}

/** Quote a text so that only printable ASCII is left. */
function plainText(text: string): string {
    return JSON.stringify(text).replace(
        /[\x7f-\uffff]/g,
        (unit) => `\\u${unit.charCodeAt(0).toString(16).padStart(4, "0")}`,
    );
}

/** The order of two texts by code point, as Python sees it. */
export function compare(one: string, other: string): number {
    for (let at = 0; ; ) {
        const a = one.codePointAt(at) ?? -1;
        const b = other.codePointAt(at) ?? -1;
        if (a !== b || a === -1) {
            return a - b;
        }
        at += a > 0xffff ? 2 : 1;
    }
}

export function isObject(value: Json | undefined): value is Letter {
    return typeof value === "object" && value !== null && !isList(value) && !(value instanceof Map);
}

export function isList(value: Json | undefined): value is readonly Json[] {
    return Array.isArray(value);
}

/** A whole number from zero up to `most`, which by default is all that a letter can hold. */
export function isWhole(
    value: Json | undefined,
    most: number = Number.MAX_SAFE_INTEGER,
): value is number {
    return typeof value === "number" && value >= 0 && value <= most;
}

/** How many characters a text has, counted by code point as Python does. */
export function length(text: string): number {
    let characters = 0;
    for (const _character of text) {
        characters += 1;
    }
    return characters;
}

/** Names of links, Macs and mailboxes: 128 random bits as 32 hex digits. */
export function isId(value: Json | undefined): value is string {
    return typeof value === "string" && /^[0-9a-f]{32}$/.test(value);
}

/** A SHA-256 fingerprint as 64 hex digits. */
export function isDigest(value: Json | undefined): value is string {
    return typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
}

/** What a letter holds under a name. It must be there. */
export function field(letter: Json, name: string): Json {
    if (!isObject(letter) || !Object.hasOwn(letter, name)) {
        throw new Malformed(`no ${name}`);
    }
    return letter[name] as Json;
}

/** What a letter holds under a name, or `null`. */
export function maybe(letter: Json, name: string): Json {
    if (!isObject(letter)) {
        throw new Malformed("expected an object");
    }
    return Object.hasOwn(letter, name) ? (letter[name] as Json) : null;
}
