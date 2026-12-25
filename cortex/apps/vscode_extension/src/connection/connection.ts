/**
 * The one line to Cortex: a socket on this Mac that is opened again whenever it
 * breaks.
 *
 * Nothing is said before Cortex has let us in and knows our name. It drops what
 * comes from a stranger, and until it has proven that it is Cortex it may be a
 * stranger itself. What cannot be sent is not kept: a press belongs to its moment,
 * and reports about changes have a journal of their own.
 */
import type { Socket } from "node:net";
import { performance } from "node:perf_hooks";
import WebSocket from "ws";
import type { ClientProof, Identify } from "@shared/generated/cortex_schemas";
import { type Frame, opened, type Payload, type Said, sealed } from "@shared/wire/envelope";
import { Greeting, type Unheard, whyClosed } from "@shared/wire/greeting";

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
    /** What to say to somebody who proves to be Cortex. Null before we have asked them to. */
    private prove: ((said: Payload) => Promise<ClientProof | null>) | null = null;
    /** Both sides have proven on this line that they know the key. */
    private proven = false;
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
        // In this order: whoever picks up has to have been there before we called.
        const greeting = new Greeting();
        const socket = new WebSocket(this.address, { perMessageDeflate: false, handshakeTimeout: this.pace.greeting });
        this.socket = socket;
        // A socket that was let go of speaks for nobody, whatever still arrives on it.
        const current = (): boolean => socket === this.socket;
        let at = "";
        socket.on("upgrade", ({ socket: line }) => { at = whereIt(line); });
        socket.on("open", () => { if (current()) this.greet(greeting, at); });
        socket.on("message", (data) => { if (current() && Buffer.isBuffer(data)) this.hear(data.toString()); });
        socket.on("pong", () => { if (current()) this.missed = 0; });
        socket.on("close", (code) => { if (current()) this.lost(code); });
        // What went wrong is of no use to anybody here: `close` follows.
        socket.on("error", () => undefined);
    }

    private greet(greeting: Greeting, at: string): void {
        const key = this.ports.key();
        if (key === null) {
            // Cortex writes its key before it listens. Whoever this is, it is not Cortex.
            this.socket?.terminate();
            return;
        }
        this.late = setTimeout(() => this.socket?.terminate(), this.pace.greeting);
        this.prove = (said) => greeting.answer(said, key, at);
        this.write("AUTH", greeting.asks);
    }

    /** Whether it is Cortex that has picked up. Nobody else gets to hear anything more. */
    private async look(said: Payload): Promise<void> {
        const { socket } = this, ours = await this.prove?.(said).catch(() => null);
        if (socket !== this.socket) return;
        if (ours) this.proven = this.write("AUTH_PROOF", ours);
        else socket?.terminate();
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
        if (!frame) return;
        if (this.link === "up") this.ports.heard(frame);
        else if (frame.type === "AUTH_PROOF") void this.look(frame.payload);
        else if (frame.type === "AUTH_OK" && this.proven) this.introduce(frame.boot);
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
        this.prove = null;
        this.proven = false;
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

/** Where this line has led to, as Cortex calls the place where it listens. A name may lead to more than one. */
function whereIt({ remoteAddress: host = "", remotePort: port = 0 }: Socket): string {
    return `${host.includes(":") ? `[${host}]` : host}:${port}`;
}
