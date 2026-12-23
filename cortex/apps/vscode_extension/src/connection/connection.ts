/**
 * The one line to Cortex: a socket on this Mac that is opened again whenever it
 * breaks.
 *
 * Nothing is said before Cortex has let us in and knows our name, because it
 * drops what comes from a stranger. What cannot be sent is not kept: a press
 * belongs to its moment, and reports about changes have a journal of their own.
 */
import { performance } from "node:perf_hooks";
import WebSocket from "ws";
import type { Identify } from "@shared/generated/cortex_schemas";
import { type Frame, opened, type Said, sealed } from "@shared/wire/envelope";
import { showing, type Unheard, whyClosed } from "@shared/wire/greeting";

export type Link =
    | "looking" // it was not tried yet
    | "up"
    | Unheard;

interface Ports {
    /** Who this window is. Its name is for good: only the window that made a change can take it back. */
    readonly self: Identify;
    /** Names this run of the extension. */
    readonly boot: string;
    readonly key: () => string | null;
    readonly turned: (link: Link) => void;
    /** Cortex can hear us now. `epoch` names its process: a new one has forgotten the last. */
    readonly met: (epoch: string) => void;
    readonly heard: (frame: Frame) => void;
}

/** How patient the line is, in milliseconds. */
export interface Pace {
    /** Between two tries: at first, and at most. It doubles in between. */
    readonly first: number;
    readonly longest: number;
    /** For how long it is tried often after somebody has started Cortex. */
    readonly hurry: number;
    /** From opening the socket until Cortex has let us in. */
    readonly greeting: number;
    /** Between two signs of life. After two without an answer the line counts as dead. */
    readonly beat: number;
}

export const USUAL_PACE: Pace = { first: 1_000, longest: 8_000, hurry: 60_000, greeting: 10_000, beat: 30_000 };

/** In bytes. Cortex hangs up on whoever sends more at once. */
export const LARGEST = 2 ** 20;

export class Connection {
    private socket: WebSocket | null = null;
    private address: string | null = null;
    private link: Link = "looking";
    private sequence = 0;
    private pause = 0;
    private hurried = 0;
    private next: NodeJS.Timeout | undefined;
    private late: NodeJS.Timeout | undefined;
    private beat: NodeJS.Timeout | undefined;
    private missed = 0;

    constructor(private readonly ports: Ports, private readonly pace: Pace = USUAL_PACE) {}

    /** Reach Cortex at this address from now on, for as long as it takes. */
    open(address: string): void {
        this.hangUp();
        this.address = address;
        this.pause = this.pace.first;
        this.dial();
    }

    /** Somebody has just started Cortex, so look often for a while. */
    hurry(): void {
        this.hurried = performance.now() + this.pace.hurry;
        this.pause = this.pace.first;
        if (!this.socket) this.dial();
    }

    close(): void {
        this.address = null;
        this.hangUp();
    }

    /** Send one message. False if Cortex cannot hear it, or would not take it; then nothing was sent. */
    say(type: Said, payload: object, answers: string | null = null): boolean {
        return this.link === "up" && this.write(type, payload, answers);
    }

    /** Say once more who we are. Cortex then tells anew how everything stands. */
    again(): void {
        this.say("IDENTIFY", this.ports.self);
    }

    // -- opening ---------------------------------------------------------------

    private dial(): void {
        clearTimeout(this.next);
        if (this.address === null) return;
        const socket = new WebSocket(this.address, { perMessageDeflate: false, handshakeTimeout: this.pace.greeting });
        this.socket = socket;
        // A socket that was let go of speaks for nobody, whatever still arrives on it.
        const current = (): boolean => socket === this.socket;
        socket.on("open", () => { if (current()) this.greet(); });
        socket.on("message", (data) => { if (current() && Buffer.isBuffer(data)) this.hear(data.toString()); });
        socket.on("pong", () => { if (current()) this.missed = 0; });
        socket.on("close", (code) => { if (current()) this.lost(code); });
        // What went wrong is of no use to anybody here: `close` follows.
        socket.on("error", () => undefined);
    }

    private greet(): void {
        const key = this.ports.key();
        if (key === null) {
            // Cortex writes its key before it listens. Whoever this is, it is not Cortex.
            this.socket?.close();
            return;
        }
        this.late = setTimeout(() => this.socket?.terminate(), this.pace.greeting);
        this.write("AUTH", showing(key));
    }

    private introduce(epoch: string): void {
        clearTimeout(this.late);
        this.pause = this.pace.first;
        this.missed = 0;
        this.beat = setInterval(() => this.listenForLife(), this.pace.beat);
        this.write("IDENTIFY", this.ports.self);
        this.turn("up");
        this.ports.met(epoch);
    }

    // -- while it lasts --------------------------------------------------------

    private hear(text: string): void {
        const frame = opened(text);
        if (frame?.type === "AUTH_OK") {
            if (this.link !== "up") this.introduce(frame.boot);
        } else if (frame && this.link === "up") {
            this.ports.heard(frame);
        }
    }

    private listenForLife(): void {
        if (this.missed >= 2) {
            this.socket?.terminate();
            return;
        }
        this.missed += 1;
        this.socket?.ping();
    }

    private write(type: Said, payload: object, answers: string | null = null): boolean {
        if (this.socket?.readyState !== WebSocket.OPEN) return false;
        const text = sealed(type, payload, { boot: this.ports.boot, sequence: this.sequence + 1, answers });
        if (Buffer.byteLength(text) > LARGEST) return false;
        this.sequence += 1;
        this.socket.send(text);
        return true;
    }

    // -- the end ---------------------------------------------------------------

    private hangUp(): void {
        this.letGo()?.close();
        if (this.link === "up") this.turn("down");
    }

    private letGo(): WebSocket | null {
        const socket = this.socket;
        this.socket = null;
        clearTimeout(this.late);
        clearInterval(this.beat);
        return socket;
    }

    private lost(code: number): void {
        const wasUp = this.link === "up";
        this.letGo();
        const pause = performance.now() < this.hurried ? this.pace.first : this.pause;
        this.pause = Math.min(this.pause * 2, this.pace.longest);
        this.next = setTimeout(() => this.dial(), pause);
        this.turn(wasUp ? "down" : whyClosed(code));
    }

    private turn(link: Link): void {
        if (link === this.link) return;
        this.link = link;
        this.ports.turned(link);
    }
}
