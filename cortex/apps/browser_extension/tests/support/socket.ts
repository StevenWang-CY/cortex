/** A line to a Cortex that says exactly what a test wants it to say. */
import { vi } from "vitest";

export interface Said { readonly type: string; readonly payload: Readonly<Record<string, unknown>>; readonly sequence: number; readonly correlation_id: string | null }

export const EPOCH = "00000000-0000-4000-8000-00000000000a";

export class Socket {
    static readonly OPEN = 1;
    /** Every line that was ever opened. */
    static all: Socket[] = [];
    readyState = 0;
    readonly sent: Said[] = [];
    onopen: (() => void) | null = null;
    onmessage: ((event: { data: string }) => void) | null = null;
    onclose: ((event: { code: number }) => void) | null = null;

    constructor(readonly url: string) { Socket.all.push(this); }

    static install(): void {
        Socket.all = [];
        vi.stubGlobal("WebSocket", Socket);
    }

    static get latest(): Socket {
        const last = Socket.all.at(-1);
        if (!last) throw new Error("nobody has opened a line");
        return last;
    }

    /** Whoever held the lines is gone. */
    static cut(): void {
        for (const line of Socket.all) Object.assign(line, { readyState: 3, onopen: null, onmessage: null, onclose: null });
    }

    send(text: string): void { this.sent.push(JSON.parse(text) as Said); }
    /** The worker hangs up. */
    close(): void { this.readyState = 3; }

    get types(): string[] { return this.sent.map(({ type }) => type); }

    // -- what Cortex does ------------------------------------------------------------

    accept(): void { this.readyState = Socket.OPEN; this.onopen?.(); }
    say(type: string, payload: object = {}, more: object = {}): void { this.onmessage?.({ data: JSON.stringify({ type, payload, boot_id: EPOCH, ...more }) }); }
    hangUp(code = 1006): void { this.readyState = 3; this.onclose?.({ code }); }
}
