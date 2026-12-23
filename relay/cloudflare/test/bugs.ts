/**
 * Mistakes somebody could make while translating the relay, one at a time.
 *
 * `vitest.config.ts` puts one of them into a copy of the port when a test asks
 * for it, and the contract has to notice. If it does not, a story is missing.
 */

export type Bug = {
    /** The module, and the text in it that is right. It must occur exactly once. */
    readonly file: string;
    readonly right: string;
    readonly wrong: string;
};

export const BUGS: { readonly [name: string]: Bug } = {
    // JavaScript is not Python.
    "names are sorted by halves of a character": {
        file: "wire",
        right: "entries.sort(([one], [other]) => compare(one, other));",
        wrong: "entries.sort(([one], [other]) => (one < other ? -1 : 1));",
    },
    "a fraction is taken for a number": {
        file: "wire",
        right: "!Number.isSafeInteger(value)",
        wrong: "!Number.isFinite(value)",
    },
    "a letter may nest as deep as it likes": {
        file: "wire",
        right: "if (depth === MAX_DEPTH) {",
        wrong: "if (depth === 900) {",
    },
    "base64 is read as loosely as Buffer does": {
        file: "envelope",
        right: "if (encode(raw) !== text) {",
        wrong: 'if (typeof text !== "string") {',
    },
    "every property of an object counts as a request": {
        file: "relay",
        right: "OPS.has(said)",
        wrong: "said in Object.fromEntries([...OPS].map((op) => [op, true]))",
    },
    "characters outside the basic plane count twice": {
        file: "relay",
        right: "length(value) > most",
        wrong: "value.length > most",
    },
    // One step too far, or too short.
    "a grant ends one millisecond late": {
        file: "relay",
        right: "holder === null || now >= until",
        wrong: "holder === null || now > until",
    },
    "a full page is one too many": {
        file: "relay",
        right: "chars > PAGE_CHARS",
        wrong: "chars >= PAGE_CHARS",
    },
    "a meeting lasts one millisecond longer": {
        file: "meeting",
        right: "now - this.openedAt >= MEETING_MS",
        wrong: "now - this.openedAt > MEETING_MS",
    },
    // A rule left out.
    "a new start of the host is like any other moment": {
        file: "relay",
        right: "} else if (!this.unwatched) {",
        wrong: "} else {",
    },
    "time runs backwards when the clock does": {
        file: "relay",
        right: "Math.max(0, wall - this.wall)",
        wrong: "wall - this.wall",
    },
    "Macs are told how much time has passed instead of the time of day": {
        file: "relay",
        right: "now: this.wall,",
        wrong: "now,",
    },
    "an old turn may still write the workspace": {
        file: "relay",
        right: "if (this.floor.holder !== mac || token !== this.floor.token) {",
        wrong: "if (this.floor.holder !== mac) {",
    },
    "a day is exactly as long as a day": {
        file: "relay",
        right: "export const MAX_WINDOW_MS = 25 * 3_600_000;",
        wrong: "export const MAX_WINDOW_MS = 24 * 3_600_000;",
    },
    "a share is free the moment it ends": {
        file: "relay",
        right: "now < share.until + share.window",
        wrong: "now < share.until",
    },
    "a question nobody can answer is met with silence": {
        file: "relay",
        right: "if (taken.length === 0 && n === null) {",
        wrong: "if (taken.length === 0) {",
    },
    "nobody waits for a Mac that is away": {
        file: "relay",
        right: "this.wall - (this.seen.get(mac) ?? 0) < this.absentMs",
        wrong: "false",
    },
    "the old connection of a Mac stays": {
        file: "relay",
        right: "this.hangUpOn(mac, out);\n        known.mac = mac;",
        wrong: "known.mac = mac;",
    },
    "the turn of a Mac that was shut out is free at once": {
        file: "relay",
        right: "this.floor = { ...this.floor, holder: UNKNOWN };",
        wrong: "this.floor = { ...NOBODY, token: this.floor.token };",
    },
    "a Mac that was shut out may be let in again": {
        file: "roster",
        right: "if (known.has(card.mac)) {",
        wrong: "if (cards.has(card.mac)) {",
    },
    "an entry may carry what nobody signed": {
        file: "chain",
        right: "Object.keys(value as object).length !== (entry.covers === null ? 9 : 10)",
        wrong: "false",
    },
};
