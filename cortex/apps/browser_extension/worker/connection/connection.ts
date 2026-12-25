/**
 * The one line to Cortex.
 *
 * There is one socket, and `say` numbers everything that goes out over it.
 * Nothing is said before Cortex has let us in and knows our name. It drops what
 * comes from a stranger, and until it has proven that it is Cortex it may be a
 * stranger itself. What is not sent is not kept either: a press belongs to its
 * moment, and receipts have a journal of their own.
 *
 * Chrome ends a worker after half a minute in which nothing happens, and the
 * socket with it. Cortex speaks when it has something to say, which can take
 * longer, so while the line is open a call to the browser every twenty seconds
 * keeps the worker there. While it is closed, an alarm calls `open` again.
 *
 * If whoever is there has another key than ours, or does not take our proof, Cortex
 * may have a new one, so the old one is forgotten. Every new one starts a program on
 * this Mac, so between the attempts there are pauses. They grow, but not for somebody
 * who is looking on.
 */
import type { ClientProof } from "@shared/generated/cortex_schemas";
import { type Frame, opened, type Payload, type Said, sealed } from "@shared/wire/envelope";
import { Greeting, whyClosed } from "@shared/wire/greeting";
import { Unanswered } from "../native";
import type { Key } from "./key";
import type { Self } from "./self";

export type State =
    | "closed" // nobody there, or somebody who is not Cortex
    | "opening"
    | "open" // it is Cortex, and it knows us
    | "unlinked" // somebody is there, and the app has never given us a key
    | "refused" // somebody is there and does not let us in, or we could not get the key
    | "outdated"; // somebody is there and speaks another version

interface Ports {
    readonly url: string;
    readonly key: Pick<Key, "get" | "forget">;
    readonly self: () => Promise<Self>;
    /** This is the state now. */
    readonly turned: (state: State) => void;
    /** Cortex can hear us now. `epoch` names its process: a new one has forgotten the last. */
    readonly met: (epoch: string) => void;
    readonly heard: (frame: Frame) => void;
}

/** After an open line was lost, for example because Cortex starts anew. */
const AGAIN_MS = [500, 1_000, 2_000, 4_000, 8_000] as const;
const AWAKE_MS = 20_000;
/** From opening the line until Cortex has let us in. The key alone may take half a minute. */
const GREETING_MS = 40_000;
/** After a new key did not fit either. */
const REFUSED_MS = 5_000;
const LONGEST_MS = 300_000;
const NO_ANSWER = 1006;
const NEVER = { times: 0, at: 0 } as const;

export class Connection {
    private socket: WebSocket | null = null;
    /** What to say to somebody who proves to be Cortex. Null before we have asked them to. */
    private prove: ((said: Payload) => Promise<ClientProof | null>) | null = null;
    /** Both sides have proven on this line that they know the key. */
    private proven = false;
    /** Null until the first attempt has had an outcome. */
    private current: State | null = null;
    private sequence = 0;
    private readonly boot = crypto.randomUUID();
    /** How often it was tried since the line was lost. A worker that has just begun tries once. */
    private tries: number = AGAIN_MS.length;
    private pause: ReturnType<typeof setTimeout> | undefined;
    private awake: ReturnType<typeof setInterval> | undefined;
    private late: ReturnType<typeof setTimeout> | undefined;
    /** How often in a row we did not get in, and when that was. */
    private refused: { readonly times: number; readonly at: number } = NEVER;
    private self: Self | null = null;
    private readonly waiting = new Set<(open: boolean) => void>();

    constructor(private readonly ports: Ports) {}

    get state(): State {
        return this.current ?? "opening";
    }

    /** Try to reach Cortex, unless that is being done, or was in vain a moment ago. `somebody` is looking on. */
    open(somebody = false): void {
        if (this.socket || this.rests(somebody)) return;
        clearTimeout(this.pause);
        // In this order: whoever picks up has to have been there before we called.
        const greeting = new Greeting(), socket = new WebSocket(this.ports.url);
        this.socket = socket;
        this.prove = null;
        this.proven = false;
        // Whatever still arrives on a line that was let go of counts for nothing.
        const current = (): boolean => socket === this.socket;
        socket.onopen = () => { if (current()) void this.greet(socket, greeting); };
        socket.onmessage = ({ data }) => { if (current()) this.hear(String(data)); };
        socket.onclose = ({ code }) => { if (current()) this.lost(code); };
        this.late = setTimeout(() => { this.lost(NO_ANSWER); }, GREETING_MS);
    }

    /** Send one message. False if Cortex cannot hear it; then nothing was sent. */
    say(type: Said, payload: object, answers: string | null = null): boolean {
        if (this.current !== "open") return false;
        return this.write(type, payload, answers);
    }

    /** Say once more who we are. Cortex then tells anew how everything stands. */
    again(): void {
        if (this.self) this.say("IDENTIFY", this.self);
    }

    /** Whether the line is open. If it is not, try once and wait for what comes of it. */
    ready(within: number): Promise<boolean> {
        if (this.current === "open") return Promise.resolve(true);
        this.open(true);
        if (!this.socket) return Promise.resolve(false);
        return new Promise((resolve) => {
            const done = (open: boolean): void => {
                clearTimeout(late);
                this.waiting.delete(done);
                resolve(open);
            };
            const late = setTimeout(done, within, false);
            this.waiting.add(done);
        });
    }

    /** Cortex is about to end. Do not look for it when the line is lost. */
    leave(): void {
        this.tries = AGAIN_MS.length;
    }

    // -- the greeting ----------------------------------------------------------

    /** Our name is ready before the door opens, so nothing Cortex says on opening it is missed. */
    private async greet(socket: WebSocket, greeting: Greeting): Promise<void> {
        this.turn("opening");
        let found: readonly [key: string, self: Self] | null = null, missing = false;
        try {
            found = await Promise.all([this.ports.key.get(), this.ports.self()]);
        } catch (error) {
            missing = error instanceof Unanswered && error.why === "missing";
        }
        // That may have taken a while, and the line may be another one by now.
        if (socket !== this.socket) return;
        if (!found) {
            if (missing) this.drop("unlinked");
            else this.turnedAway();
            return;
        }
        const [key, self] = found;
        this.self = self;
        this.prove = (said) => greeting.answer(said, key, new URL(this.ports.url).host);
        this.write("AUTH", greeting.asks);
    }

    /** Whether it is Cortex that has picked up. Nobody else gets to hear anything more. */
    private async look(said: Payload): Promise<void> {
        const { socket } = this, ours = await this.prove?.(said).catch(() => null);
        if (socket !== this.socket) return;
        if (ours) this.proven = this.write("AUTH_PROOF", ours);
        else this.anotherKey("closed");
    }

    private introduce(epoch: string): void {
        if (!this.self) return;
        this.write("IDENTIFY", this.self);
        clearTimeout(this.late);
        this.tries = 0;
        this.awake = setInterval(() => { void chrome.runtime.getPlatformInfo(); }, AWAKE_MS);
        this.turn("open");
        this.ports.met(epoch);
        this.settle(true);
    }

    // -- while it lasts --------------------------------------------------------

    private hear(text: string): void {
        const frame = opened(text);
        if (!frame) {
            console.warn("[cortex] a message nobody can read was ignored");
        } else if (this.current === "open") {
            this.ports.heard(frame);
        } else if (frame.type === "AUTH_PROOF") {
            void this.look(frame.payload);
        } else if (frame.type === "AUTH_OK" && this.proven) {
            this.introduce(frame.boot);
        }
    }

    private write(type: Said, payload: object, answers: string | null = null): boolean {
        if (this.socket?.readyState !== WebSocket.OPEN) return false;
        this.sequence += 1;
        this.socket.send(sealed(type, payload, { boot: this.boot, sequence: this.sequence, answers }));
        return true;
    }

    // -- the end ---------------------------------------------------------------

    private drop(state: State): void {
        const socket = this.socket;
        this.socket = null;
        clearInterval(this.awake);
        clearTimeout(this.late);
        socket?.close();
        this.turn(state);
        if (state !== "opening") this.settle(false);
    }

    private lost(code: number): void {
        const why = this.current === "open" ? "down" : whyClosed(code);
        if (why === "refused") {
            this.anotherKey("refused");
            return;
        }
        this.refused = NEVER;
        this.drop(why === "down" ? "closed" : why);
        const pause = AGAIN_MS[this.tries];
        if (why !== "down" || pause === undefined) return;
        this.tries += 1;
        this.pause = setTimeout(() => { this.open(); }, pause);
    }

    /** The key we kept may be an old one. A new one is tried at once. If that does not help either, this is how it stands. */
    private anotherKey(otherwise: State): void {
        const again = this.refused.times === 0;
        this.turnedAway(again ? "opening" : otherwise);
        void this.ports.key.forget().then(() => { if (again) this.open(); });
    }

    private turnedAway(state: State = "refused"): void {
        this.refused = { times: this.refused.times + 1, at: performance.now() };
        this.drop(state);
    }

    private rests(somebody: boolean): boolean {
        const { times, at } = this.refused;
        if (times === 0 || this.current === "opening") return false;
        const pause = somebody ? REFUSED_MS : Math.min(REFUSED_MS * 2 ** (times - 1), LONGEST_MS);
        return performance.now() - at < pause;
    }

    private settle(open: boolean): void {
        for (const done of [...this.waiting]) done(open);
    }

    private turn(state: State): void {
        this.current = state;
        this.ports.turned(state);
    }
}
