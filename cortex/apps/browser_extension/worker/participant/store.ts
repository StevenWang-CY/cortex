/** Where the browser's journal is kept: one value, written whole. */
import { after, type Change, type Kept, NOTHING_KEPT, readKept } from "@countermand/journal";
import { LONGEST_PERMISSION_MS } from "@shared/wire/manifest";
import { LET_GO_AFTER_MS } from "@shared/wire/receipts";
import { FIRST_VERSION, fromFirstVersion } from "./first-version";

const KEPT = "journal";

export class Store {
    private kept: Kept = NOTHING_KEPT;
    /** When part of the journal was found to be unreadable, if it ever was. */
    private lost: number | null = null;
    /** Every change is made to what the one before it has left. */
    private last: Promise<void> = Promise.resolve();

    async load(): Promise<Kept> {
        const stored = await chrome.storage.local.get([KEPT, FIRST_VERSION]);
        const now = Date.now();
        if (stored[KEPT] === undefined && stored[FIRST_VERSION] !== undefined) {
            this.kept = fromFirstVersion(stored[FIRST_VERSION], now);
            this.lost = this.kept.damaged ? now : null;
            await this.write(this.kept);
            await chrome.storage.local.remove(FIRST_VERSION);
            return this.kept;
        }
        const kept = readKept(stored[KEPT], now, LONGEST_PERMISSION_MS);
        const lost = kept.damaged ? since(stored[KEPT]) ?? now : null;
        // What was lost no longer matters once nobody can ask about it.
        const over = lost !== null && now - lost > LET_GO_AFTER_MS;
        this.kept = over ? { ...kept, damaged: false } : kept;
        this.lost = over ? null : lost;
        return this.kept;
    }

    /** Resolves once the change is written. If it cannot be, nothing has changed. */
    readonly keep = (change: Change): Promise<void> => {
        const mine = this.last.then(async () => {
            const next = after(this.kept, change);
            await this.write(next);
            this.kept = next;
        });
        this.last = mine.catch(() => undefined);
        return mine;
    };

    private write(kept: Kept): Promise<void> {
        return chrome.storage.local.set({ [KEPT]: { ...kept, lost: this.lost } });
    }
}

function since(raw: unknown): number | null {
    const { lost } = (typeof raw === "object" && raw !== null ? raw : {}) as { readonly lost?: unknown };
    return typeof lost === "number" ? lost : null;
}
