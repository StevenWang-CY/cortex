/**
 * The key that opens the connection. The app keeps it in a file only this
 * person can read, and the native host reads it for us. It is kept until the
 * browser closes and never written to disk from here.
 */
import { type Ask, Unanswered } from "../native";

const KEPT = "key";
/** Right after the Mac was started, the app may need a while for the first answer. */
const PATIENCE_MS = 30_000;
const SLOW_MS = 1_000;

export class Key {
    private asking: Promise<string> | null = null;

    constructor(private readonly ask: Ask) {}

    /** Throws `Unanswered` if the native host cannot give it. */
    async get(): Promise<string> {
        const kept: unknown = (await chrome.storage.session.get(KEPT))[KEPT];
        if (typeof kept === "string") return kept;
        this.asking ??= this.fetch().finally(() => { this.asking = null; });
        return this.asking;
    }

    /**
     * Say whether the app has introduced itself to this browser. Until then
     * nothing here can reach it. The browser usually says at once if there is no
     * native host, so one that takes its time seems to be there. If that turns
     * out wrong, it is said again.
     */
    known(tell: (known: boolean) => void): void {
        const slow = setTimeout(tell, SLOW_MS, true);
        void this.get().then(() => true, (error: unknown) => !(error instanceof Unanswered && error.why === "missing")).then((known) => {
            clearTimeout(slow);
            tell(known);
        });
    }

    /** Cortex did not take it. It may have a new one. */
    async forget(): Promise<void> {
        await chrome.storage.session.remove(KEPT);
    }

    private async fetch(): Promise<string> {
        const key = await this.ask("get_auth_token", PATIENCE_MS);
        await chrome.storage.session.set({ [KEPT]: key });
        return key;
    }
}
