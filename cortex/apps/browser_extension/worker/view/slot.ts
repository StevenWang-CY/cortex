/**
 * One value in the memory of the browser, with one writer. It is written only when it
 * has changed. What could not be written does not count as written, so the next one who
 * has the same to say tries again.
 */
export class Slot<Value> {
    private written: string | null = null;

    constructor(private readonly name: string) {}

    /** What is there now. Throws if it cannot be read. */
    async read(): Promise<unknown> {
        const { [this.name]: value } = await chrome.storage.session.get(this.name);
        this.written = value === undefined ? null : JSON.stringify(value);
        return value;
    }

    async write(value: Value): Promise<void> {
        const text = JSON.stringify(value);
        if (text === this.written) return;
        await chrome.storage.session.set({ [this.name]: value });
        this.written = text;
    }
}
