/**
 * Where two Macs meet for the first time: the relay's side of `cortex/link/meeting.py`.
 *
 * Two connections and nothing else. It passes sealed letters on and forgets them.
 */

import { isObject, type Json, length, maybe } from "./wire";

/** A code works for ten minutes, and for one guest. */
export const MEETING_MS = 10 * 60_000;
export const MAX_LETTER_CHARS = 256 * 1024;
export const MAX_LETTERS = 6;

export type Role = "host" | "guest";
export type Hindrance = "over" | "taken" | "nobody there";

export class Meeting {
    constructor(
        readonly openedAt: number,
        private readonly lines = new Map<string, Role>(),
        /** How many letters have been passed on. */
        public letters = 0,
    ) {}

    /** Let a connection in, or say why not. Only the host can open a meeting. */
    join(line: string, role: Role, now: number): Hindrance | null {
        const present = [...this.lines.values()];
        if (now - this.openedAt >= MEETING_MS) {
            return "over";
        }
        if (present.includes(role)) {
            return "taken";
        }
        if (role === "guest" && !present.includes("host")) {
            return "nobody there";
        }
        this.lines.set(line, role);
        return null;
    }

    leave(line: string): void {
        this.lines.delete(line);
    }

    /** Who should get this letter. An empty list refuses it. */
    passOn(line: string, letter: Json): string[] {
        const box = isObject(letter) ? maybe(letter, "box") : null;
        if (!this.lines.has(line) || typeof box !== "string" || length(box) > MAX_LETTER_CHARS) {
            return [];
        }
        if (this.letters >= MAX_LETTERS) {
            return [];
        }
        this.letters += 1;
        return [...this.lines.keys()].filter((other) => other !== line);
    }
}
