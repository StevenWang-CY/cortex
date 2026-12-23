/**
 * A script outlives its extension: when that is switched off or loaded anew, the
 * script goes on in every page that is open, and nobody hears it any more.
 */
export function isAlone(): boolean {
    return chrome.runtime?.id === undefined;
}

/**
 * Rings now and then while the page is in front, and knows how long it was there.
 * While the page is hidden there is no timer at all, and none is left when the
 * extension is gone.
 */
export class Clock {
    private timer: ReturnType<typeof setInterval> | undefined;
    private listening: AbortController | undefined;
    /** Seconds in front before the page was last hidden. */
    private before = 0;
    private shownAt = 0;

    /** `leaving` is called when the page is about to be hidden. */
    constructor(private readonly every: number, private readonly ring: () => void, private readonly leaving: () => void = () => undefined) {}

    /** Begin to count, or begin anew. */
    start(): void {
        this.stop();
        this.before = 0;
        const { signal } = this.listening = new AbortController();
        document.addEventListener("visibilitychange", () => { this.turn(); }, { signal });
        addEventListener("pagehide", () => { this.rest(); }, { signal });
        addEventListener("pageshow", () => { this.turn(); }, { signal });
        this.turn();
    }

    stop(): void {
        this.listening?.abort();
        clearInterval(this.timer);
        this.timer = undefined;
    }

    get seconds(): number {
        return this.before + (this.timer === undefined ? 0 : (performance.now() - this.shownAt) / 1_000);
    }

    private turn(): void {
        if (document.hidden) return this.rest();
        if (this.timer !== undefined) return;
        this.shownAt = performance.now();
        this.timer = setInterval(() => {
            if (isAlone()) this.stop();
            else this.ring();
        }, this.every);
    }

    private rest(): void {
        if (this.timer === undefined) return;
        this.leaving();
        this.before = this.seconds;
        clearInterval(this.timer);
        this.timer = undefined;
    }
}
