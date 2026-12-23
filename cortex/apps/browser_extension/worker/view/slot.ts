/**
 * One value in Chrome's storage, with one writer. It is written only when it has
 * changed. What could not be written does not count as written, so the next one
 * who has the same to say tries again.
 */
export class Slot<Value> {
    private written: string | null = null;

    constructor(private readonly area: "session" | "local", private readonly name: string) {}

    /** What is there now. Throws if it cannot be read. */
    async read(): Promise<unknown> {
        const { [this.name]: value } = await chrome.storage[this.area].get(this.name);
        this.written = value === undefined ? null : JSON.stringify(value);
        return value;
    }

    async clear(): Promise<void> {
        await chrome.storage[this.area].remove(this.name);
        this.written = null;
    }

    async write(value: Value): Promise<void> {
        const text = JSON.stringify(value);
        if (text === this.written) return;
        await chrome.storage[this.area].set({ [this.name]: value });
        this.written = text;
    }
}
