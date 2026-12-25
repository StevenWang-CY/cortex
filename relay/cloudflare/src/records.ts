/** The records of one link, as text, in the SQLite storage of its own Durable Object. */

import { cutPage, entryKey, type Page } from "./relay";
import { type Json, pack } from "./wire";

export class Records {
    constructor(private readonly storage: DurableObjectStorage) {}

    /** Whether there is a link at all. It begins with its founder and ends with its last Mac. */
    get founded(): boolean {
        return this.storage.kv.get("roster/0001") !== undefined;
    }

    /** Everything except the log entries, which a relay never needs to decide anything. */
    load(): ReadonlyMap<string, Json> {
        const { kv } = this.storage;
        const rows = [...kv.list<string>({ end: "entry/" }), ...kv.list<string>({ start: "entry0" })];
        return new Map(rows.map(([key, text]) => [key, JSON.parse(text) as Json]));
    }

    /** Write and remove records: all of it or none. */
    keep(records: ReadonlyMap<string, Json>): void {
        this.storage.transactionSync(() => {
            for (const [key, value] of records) {
                if (value === null) {
                    this.storage.kv.delete(key);
                } else {
                    this.storage.kv.put(key, pack(value));
                }
            }
        });
    }

    /** The letter with the entries that somebody waits for, if there are any. */
    page(page: Page): string | null {
        return cutPage(this.entries(page), page.n);
    }

    /** Entries log by log, read only as far as somebody asks for them. */
    private *entries({ after, only }: Page): Iterable<string> {
        const { kv } = this.storage;
        for (const [tip] of [...kv.list({ prefix: "tip/" })]) {
            const mac = tip.slice("tip/".length);
            if (only === null || only === mac) {
                const startAfter = entryKey(mac, after.get(mac) ?? 0);
                for (const [, entry] of kv.list<string>({ prefix: `entry/${mac}/`, startAfter })) {
                    yield entry;
                }
            }
        }
    }
}
