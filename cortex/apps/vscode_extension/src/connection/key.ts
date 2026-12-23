import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";

const SHORTEST = 32;

/**
 * The key that opens the connection. Cortex writes it, at its first start, to a
 * file that only this person can read. `null` if there is none.
 */
export function readKey(home: string = homedir()): string | null {
    try {
        const key = readFileSync(path.join(home, "Library", "Application Support", "Cortex", "auth.token"), "utf8").trim();
        return key.length >= SHORTEST ? key : null;
    } catch {
        return null;
    }
}
