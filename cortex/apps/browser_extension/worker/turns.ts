/**
 * Work that is done one after the other, in the order in which it came. If some of
 * it goes wrong, nothing that comes later has to suffer for it.
 */
export class Turns {
    private last: Promise<void> = Promise.resolve();

    /** `trouble` begins the line in the log. */
    constructor(private readonly trouble: string) {}

    /** Resolves when this is through, whether or not it went well. What goes wrong is said in the log. */
    next(work: () => Promise<void>): Promise<void> {
        return this.surely(work).catch((error: unknown) => { console.warn(`[cortex] ${this.trouble}:`, String(error)); });
    }

    /** The same for whoever has to know: it throws if it goes wrong. */
    surely(work: () => Promise<void>): Promise<void> {
        const mine = this.last.then(work);
        this.last = mine.catch(() => undefined);
        return mine;
    }
}
