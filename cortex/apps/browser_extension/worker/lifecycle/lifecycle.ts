/**
 * Starts and stops Cortex from the browser.
 *
 * One thing at a time: what is pressed while something else is going on waits
 * for its end, so a start can never overtake a stop. Pressing the same thing
 * twice is pressing it once.
 */
import type { Connection } from "../connection/connection";
import type { Ask } from "../native";
import { API } from "../where";
import { stop, type Ways } from "./stopping";

export type Phase = "idle" | "starting" | "stopping";
/** What somebody asked for and did not get. */
export type Trouble = "start" | "stop" | "open" | null;

/** From a cold start until Cortex listens. */
const UP_MS = 40_000;
/** The native host waits for the process to end, and may have to insist. */
const END_MS = 40_000;

interface Ports {
    readonly connection: Pick<Connection, "ready" | "say" | "leave" | "state">;
    readonly ask: Ask;
    /** The key, for a Cortex that has proven that it knows it. */
    readonly key: () => Promise<string>;
    /** The phase or the trouble is another one now. */
    readonly changed: () => void;
    readonly now: () => number;
    readonly pause: (milliseconds: number) => Promise<void>;
    readonly fetch: typeof fetch;
}

export class Lifecycle {
    private latest: { readonly phase: Phase; readonly over: Promise<void> } | null = null;
    /** Its window is being brought forward. */
    private opening: Promise<void> | null = null;
    private present: Phase = "idle";
    private failed: Trouble = null;

    constructor(private readonly ports: Ports) {}

    get phase(): Phase {
        return this.present;
    }

    /** What did not work out the last time. */
    get trouble(): Trouble {
        return this.failed;
    }

    start(): Promise<void> {
        return this.next("starting", async () => {
            if (await this.ports.connection.ready(1_000)) return true;
            const until = this.ports.now() + UP_MS;
            const started = await this.ports.ask("launch", UP_MS).then(() => true, () => false);
            return this.appears(started ? until : 0);
        });
    }

    stop(): Promise<void> {
        return this.next("stopping", () => {
            this.ports.connection.leave();
            return stop(this.ways());
        });
    }

    /**
     * Bring Cortex's window forward. If it does not run, starting it does that. A
     * Cortex that does not let us in is there all the same.
     */
    open(): Promise<void> {
        this.opening ??= this.raise().finally(() => { this.opening = null; });
        return this.opening;
    }

    /** Cortex is there. What did not work before is over. */
    met(): void {
        if (this.present === "idle" && this.failed) this.become("idle", null);
    }

    // -- one at a time -----------------------------------------------------------

    /** `work` says whether it did what it was asked for, and does not throw. */
    private next(phase: Exclude<Phase, "idle">, work: () => Promise<boolean>): Promise<void> {
        if (this.latest?.phase === phase) return this.latest.over;
        const before = this.latest?.over ?? Promise.resolve();
        const over = before.then(async () => {
            this.become(phase, null);
            const worked = await work();
            if (this.latest?.over === over) this.latest = null;
            this.become("idle", worked ? null : phase === "starting" ? "start" : "stop");
        });
        this.latest = { phase, over };
        return over;
    }

    private become(phase: Phase, trouble: Trouble): void {
        this.present = phase;
        this.failed = trouble;
        this.ports.changed();
    }

    // -- its window --------------------------------------------------------------

    private async raise(): Promise<void> {
        const { connection, ask } = this.ports;
        if (!await connection.ready(1_000) && connection.state === "closed") return this.start();
        const raised = await ask("raise_dashboard").then(() => true, (error: unknown) => {
            console.warn("[cortex] its window could not be brought forward:", String(error));
            return false;
        });
        if (this.present === "idle") this.become("idle", raised ? null : "open");
    }

    // -- starting ----------------------------------------------------------------

    /**
     * Whether Cortex turns up. It is looked for at least once, because whoever was
     * asked to start it may have done so without saying it. One that does not let us
     * in is there as well.
     */
    private async appears(until: number): Promise<boolean> {
        for (;;) {
            if (await this.ports.connection.ready(2_000) || this.ports.connection.state !== "closed") return true;
            if (this.ports.now() >= until) return false;
            await this.ports.pause(500);
        }
    }

    // -- stopping ----------------------------------------------------------------

    private ways(): Ways {
        return {
            ask: async () => {
                const { connection } = this.ports;
                // Nobody but Cortex is at the other end of an open line.
                if (!connection.say("SHUTDOWN", {})) return false;
                // Cortex reads this before anything else. Leave it time to arrive.
                await this.ports.pause(300);
                const key = await this.ports.key().catch(() => null);
                // As long as the line is open Cortex has its other port as well. Later anybody could,
                // and here the key itself is shown.
                if (key !== null && connection.state === "open") await this.ports.fetch(`${API}/shutdown`, {
                    method: "POST", headers: { "X-Cortex-Auth-Token": key }, signal: AbortSignal.timeout(3_000),
                }).catch(() => undefined);
                return true;
            },
            answers: async () => {
                try {
                    await this.ports.fetch(`${API}/health`, { cache: "no-store", signal: AbortSignal.timeout(1_000) });
                    return true;
                } catch (error) {
                    // Whoever is too slow is there. Whoever cannot be reached is not listening.
                    return !(error instanceof TypeError);
                }
            },
            end: async () => { await this.ports.ask("stop", END_MS); },
            now: this.ports.now,
            pause: this.ports.pause,
        };
    }
}
