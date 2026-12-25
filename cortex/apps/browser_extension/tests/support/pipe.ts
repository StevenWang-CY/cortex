/** The browser's own language, over a pipe. Playwright does not know everything a browser can do, and is not there when it starts. */
import type { ChildProcess } from "node:child_process";
import type { Readable, Writable } from "node:stream";

interface Answer { readonly id?: number; readonly result?: Record<string, unknown>; readonly error?: { readonly message: string } }
const PATIENCE_MS = 5_000;

export interface Target { readonly targetId: string; readonly type: string; readonly url: string }

export class Pipe {
    private readonly waiting = new Map<number, (answer: Answer) => void>();
    private readonly to: Writable;
    private last = 0;

    constructor(browser: ChildProcess) {
        const [, , , to, from] = browser.stdio;
        this.to = to as Writable;
        let rest = "";
        (from as Readable).on("data", (data: Buffer) => {
            const parts = (rest + data.toString()).split("\0");
            rest = parts.pop() ?? "";
            for (const part of parts) {
                const answer = JSON.parse(part) as Answer;
                if (answer.id !== undefined) this.waiting.get(answer.id)?.(answer);
            }
        });
    }

    async ask(method: string, params: object = {}, sessionId?: string): Promise<Record<string, unknown>> {
        const id = this.last += 1;
        const { result, error } = await new Promise<Answer>((resolve) => {
            // A page or a worker that ends in the middle of an answer never gives it.
            const patience = setTimeout(resolve, PATIENCE_MS, { error: { message: "no answer" } });
            this.waiting.set(id, (answer) => {
                clearTimeout(patience);
                resolve(answer);
            });
            this.to.write(`${JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) })}\0`);
        });
        this.waiting.delete(id);
        if (error) throw new Error(`${method}: ${error.message}`);
        return result ?? {};
    }

    /** Nothing comes back when the browser is told to go. */
    tell(method: string): void { void this.ask(method).catch(() => undefined); }

    async targets(): Promise<readonly Target[]> { return (await this.ask("Target.getTargets")).targetInfos as Target[]; }

    /** Say something inside a page or a worker, and hear what comes of it. */
    async inside(targetId: string, expression: string): Promise<unknown> {
        const { sessionId } = await this.ask("Target.attachToTarget", { targetId, flatten: true });
        try {
            const said = await this.ask("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true, userGesture: true }, String(sessionId));
            if (said.exceptionDetails) throw new Error(JSON.stringify(said.exceptionDetails).slice(0, 600));
            return (said.result as { readonly value?: unknown }).value;
        } finally {
            this.tellDetach(String(sessionId));
        }
    }

    /** Whether anybody is there. Whoever is answers at once. */
    async answers(targetId: string): Promise<boolean> {
        const said = this.inside(targetId, "true").then(() => true, () => false);
        return Promise.race([said, new Promise<false>((resolve) => { setTimeout(resolve, 500, false); })]);
    }

    private tellDetach(sessionId: string): void { void this.ask("Target.detachFromTarget", { sessionId }).catch(() => undefined); }
}
